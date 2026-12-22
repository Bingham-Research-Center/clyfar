"""Run the actual batch wrapper with local stand-ins for Slurm and the stages."""

import subprocess
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[1]
INIT = "2026122206"


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
    path.chmod(0o755)


@pytest.fixture
def submit(tmp_path):
    home = tmp_path
    (home / ".bashrc_basinwx").touch()
    executable(home / "software/pkg/miniforge3/etc/profile.d/conda.sh", "conda() { :; }")
    bin_dir = home / "bin"
    executable(bin_dir / "scontrol", 'echo "JobId=8 SubmitTime=$CONTROL"; exit "$CONTROL_EXIT"')
    executable(bin_dir / "sacct", 'echo "9|2026-12-23T00:00:00"; echo "8|$ACCOUNTING"')
    executable(bin_dir / "sbatch", """
echo "retry $RETRY_COUNT $CLYFAR_OZONE_MEMORY $CLYFAR_OZONE_SNAPSHOT $CLYFAR_INITIALISE_SNOW $*" >> "$HOME/events"
echo 12345
""")
    executable(bin_dir / "python3", """
echo "$*" >> "$HOME/events"
case "$1" in
    run_gefs_clyfar.py) exit "$MODEL_EXIT" ;;
    scripts/push_clyfar_products.py) exit "$FAKE_EXPORT_EXIT" ;;
    *) exit 99 ;;
esac
""")
    executable(home / "scripts/run_llm_stage.sh", """
echo "outlook $1 skip=$LLM_SKIP_UPLOAD" >> "$HOME/events"
exit "$STAGE_EXIT"
""")

    def run(*args, **options):
        env = dict(HOME=str(home), CLYFAR_DIR=str(home), PATH=f"{bin_dir}:/usr/bin:/bin",
                   TZ="America/Denver", SLURM_JOB_ID="8", SLURM_NODELIST="node",
                   SLURM_CPUS_PER_TASK="2", SLURM_MEM_PER_NODE="1024",
                   CLYFAR_ENABLE_UPLOAD="0", CONTROL="2026-12-22T09:15:02",
                   CONTROL_EXIT="0", ACCOUNTING="Unknown", MODEL_EXIT="0",
                   FAKE_EXPORT_EXIT="0", STAGE_EXIT="0")
        result = subprocess.run(["bash", REPO / "scripts/submit_clyfar.sh", *args],
                                env={**env, **options}, text=True, capture_output=True, timeout=15)
        events = home / "events"
        return result, events.read_text() if events.exists() else ""

    return run


@pytest.mark.parametrize("submit_time,expected", [
    ("2026-12-21T21:15:03", "2026122118"),
    ("2026-07-22T04:15:00", "2026072200"),
    ("2026-12-22T09:29:59", INIT),
    ("2026-12-22T09:30:00", "2026122212"),
])
def test_submit_time_anchors_same_cycle_retries(submit, submit_time, expected):
    result, events = submit(CONTROL=submit_time, MODEL_EXIT="75")
    assert result.returncode == 0, result.stderr
    assert f"run_gefs_clyfar.py -i {expected} " in events
    assert "retry 1 3 auto 1 --parsable --begin=now+30minutes --export=ALL " in events
    assert events.endswith(f"/scripts/submit_clyfar.sh {expected}\n")
    assert "push_clyfar" not in events and "\noutlook " not in events


def test_delayed_job_recovers_submit_time_from_accounting(submit):
    result, events = submit(CONTROL_EXIT="1", ACCOUNTING="2026-12-22T09:15:02")
    assert result.returncode == 0, result.stderr
    assert f"run_gefs_clyfar.py -i {INIT} " in events
    assert "--no-upload" in events and f"outlook {INIT} skip=1" in events


def test_unknown_submit_time_cannot_advance_cycle(submit):
    result, events = submit(CONTROL="Unknown")
    assert result.returncode == 1 and not events
    assert "ALERT_INIT_ANCHOR_FAILED" in result.stderr


def test_repeated_delay_keeps_explicit_init_and_increments_count(submit):
    result, events = submit(INIT, RETRY_COUNT="3", MODEL_EXIT="78", CLYFAR_INITIALISE_SNOW="1",
                            CLYFAR_OZONE_MEMORY="3", CLYFAR_OZONE_SNAPSHOT="/retained/anchor")
    assert result.returncode == 0, result.stderr
    assert "retry 4 3 /retained/anchor 1 " in events
    assert events.endswith(f"/scripts/submit_clyfar.sh {INIT}\n")
    assert "--allow-incomplete" not in events


@pytest.mark.parametrize("args,overrides,allow", [
    ([], {"RETRY_COUNT": "5"}, True),
    ([], {"RETRY_COUNT": "5", "CLYFAR_ALLOW_INCOMPLETE_ON_FINAL_RETRY": "0"}, False),
    (["--no-retry"], {}, False),
])
def test_only_final_internal_retry_can_use_partial_data(submit, args, overrides, allow):
    result, events = submit(INIT, *args, MODEL_EXIT="75", **overrides)
    assert result.returncode == 75
    assert ("--allow-incomplete" in events) == allow
    assert "retry " not in events and "\noutlook " not in events


def test_export_shortfall_stops_before_outlook(submit):
    result, events = submit(FAKE_EXPORT_EXIT="1")
    assert result.returncode == 20
    assert f"STATUS_FORECAST_EXPORT=FAILED init={INIT}" in result.stdout
    assert f"STATUS_LLM_STAGE=SKIPPED init={INIT}" in result.stdout
    assert "\noutlook " not in events and "retry " not in events


def test_outlook_failure_does_not_retry_the_forecast(submit):
    result, events = submit(STAGE_EXIT="3")
    assert result.returncode == 21
    assert f"STATUS_FORECAST_EXPORT=SUCCESS init={INIT}" in result.stdout
    assert "retry " not in events and events.count("\noutlook ") == 1
