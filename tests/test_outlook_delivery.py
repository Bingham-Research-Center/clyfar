"""Exercise the real sync and shell stages without a provider, key or transport."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[1]
INIT = "2026122206"
STAMP = "20261222_0600Z"


def write_script(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
    path.chmod(0o755)


@pytest.fixture
def outlook(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("run_llm_stage.sh", "run_llm_outlook.sh", "sync_case_from_local.py"):
        shutil.copy2(REPO / "scripts" / name, scripts)
    shutil.copy2(REPO / "LLM-GENERATE.sh", tmp_path)
    exports = tmp_path / "exports"
    exports.mkdir()
    members = {f"clyfar{i:03d}": 0 for i in range(31)}
    iso = "2026-12-22T06:00:00Z"
    for member in members:
        for kind in ("possibility_heatmap", "percentile_scenarios", "gefs_weather"):
            (exports / f"forecast_{kind}_{member}_{STAMP}.json").write_text(
                json.dumps({"metadata": {"init_datetime": iso, "member": member}}))
    for kind in ("exceedance_probabilities", "gefs_weather_percentiles"):
        (exports / f"forecast_{kind}_{STAMP}.json").write_text(
            json.dumps({"metadata": {"init_datetime": iso}}))
    (exports / f"forecast_clustering_summary_{STAMP}.json").write_text(
        json.dumps({"init": STAMP, "member_assignment": members}))
    text = tmp_path / "cases" / f"CASE_{STAMP}" / "llm_text"
    text.mkdir(parents=True)
    (text / f"forecast_prompt_{STAMP}.md").write_text("fixture")
    (text / f"LLM-OUTLOOK-{STAMP}.md").write_text("previous")
    (text / f"LLM-OUTLOOK-{STAMP}.pdf").write_text("previous PDF")
    (scripts / "validate_llm_outlook.py").write_text("pass\n")
    write_script(tmp_path / ".local/bin/claude", """
echo called >> "$HOME/events"
echo "---"
echo "AlertLevel: Low"
echo "Confidence: High"
echo "## Days 1-5"
seq 1 50
exit "$CLI_EXIT"
""")
    write_script(scripts / "outlook_to_pdf.sh", """
echo 'new PDF' > "$2"
exit "$PDF_EXIT"
""")
    # PYTHON is used for validation and the generator's two transport calls.
    write_script(tmp_path / "stub-python", """
if [[ "$1" == "-c" ]]; then
    echo "sent $3" >> "$HOME/events"
    [[ "$3" != *."$FAIL_UPLOAD" ]]
else
    exec python3 "$@"
fi
""")

    def run(*args, retained=False, **overrides):
        import sys
        env = dict(PATH=f"{Path(sys.executable).parent}:/usr/bin:/bin", HOME=str(tmp_path),
                   CLYFAR_DIR=str(tmp_path), CLYFAR_JSON_TESTS_ROOT=str(tmp_path / "cases"),
                   EXPORT_DIR=str(exports), PYTHON=str(tmp_path / "stub-python"),
                   LLM_SKIP_BASHRC="1", LLM_RENDER_PROMPT="0", LLM_MAX_RETRIES="1",
                   LLM_SKIP_UPLOAD="1", CLI_EXIT="0", PDF_EXIT="0", FAIL_UPLOAD="none",
                   MPLCONFIGDIR=str(tmp_path / "mpl"))
        runner = "run_llm_outlook.sh" if retained else "run_llm_stage.sh"
        return subprocess.run(["bash", scripts / runner, INIT, *args], timeout=20,
                              env={**env, **overrides}, capture_output=True, text=True)

    return exports, text, run


@pytest.mark.parametrize("damage", ["missing", "wrong_init", "wrong_member", "corrupt"])
def test_bad_current_export_never_invokes_generator(outlook, tmp_path, damage):
    exports, text, run = outlook
    path = exports / f"forecast_gefs_weather_clyfar004_{STAMP}.json"
    if damage == "missing":
        path.unlink()
    elif damage == "corrupt":
        path.write_text("{")
    else:
        path.write_text(path.read_text().replace("06:00", "12:00") if damage == "wrong_init"
                        else path.read_text().replace("clyfar004", "clyfar014"))
    result = run()
    assert result.returncode == 1 and "reason=case_sync_failed" in result.stdout
    assert not (tmp_path / "events").exists()
    assert (text / f"LLM-OUTLOOK-{STAMP}.md").read_text() == "previous"


def test_no_history_is_ok_and_uploads_are_independently_skipped(outlook, tmp_path):
    _, text, run = outlook
    result = run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STATUS_LLM_STAGE=SUCCESS" in result.stdout
    for kind in ("PDF", "MARKDOWN"):
        assert f"STATUS_LLM_UPLOAD_{kind}=SKIPPED init={STAMP} reason=LLM_SKIP_UPLOAD" in result.stdout
    assert (tmp_path / "events").read_text().splitlines() == ["called"]
    assert (text / f"LLM-OUTLOOK-{STAMP}.pdf").read_text().strip() == "new PDF"


def test_pdf_failure_preserves_prior_pair_and_cannot_claim_success(outlook, tmp_path):
    _, text, run = outlook
    result = run(PDF_EXIT="1", LLM_SKIP_UPLOAD="0", DATA_UPLOAD_API_KEY="fixture")
    assert "STATUS_LLM_PDF_GENERATION=FAILED" in result.stderr
    assert result.returncode == 3 and "STATUS_LLM_STAGE=FAILED" in result.stdout
    assert (tmp_path / "events").read_text().splitlines() == ["called"]
    assert (text / f"LLM-OUTLOOK-{STAMP}.md").read_text() == "previous"
    assert (text / f"LLM-OUTLOOK-{STAMP}.pdf").read_text() == "previous PDF"


@pytest.mark.parametrize("extension", ["pdf", "md"])
def test_either_primary_failure_fails_stage(outlook, tmp_path, extension):
    _, _, run = outlook
    result = run(FAIL_UPLOAD=extension, LLM_SKIP_UPLOAD="0", DATA_UPLOAD_API_KEY="fixture")
    assert result.returncode == 3 and "STATUS_LLM_STAGE=FAILED" in result.stdout
    assert (tmp_path / "events").read_text().count("sent ") == 2


def test_retained_outlook_cannot_mask_a_failed_regeneration(outlook):
    _, _, run = outlook
    result = run("--force", "--retries", "1", retained=True, CLI_EXIT="1")
    assert result.returncode == 1 and "ok=0 fail=1" in result.stdout
    assert "reason=cli_error" in result.stderr


def test_missing_primary_key_is_not_an_intentional_skip(outlook, tmp_path):
    _, _, run = outlook
    result = run(LLM_SKIP_UPLOAD="0")
    assert result.returncode == 3 and "STATUS_LLM_STAGE=FAILED" in result.stdout
    assert "reason=missing_api_key" in result.stdout
    assert (tmp_path / "events").read_text().splitlines() == ["called"]


def test_both_primary_uploads_succeed(outlook, tmp_path):
    _, _, run = outlook
    result = run(LLM_SKIP_UPLOAD="0", DATA_UPLOAD_API_KEY="fixture")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STATUS_LLM_STAGE=SUCCESS" in result.stdout
    for kind in ("PDF", "MARKDOWN"):
        assert f"STATUS_LLM_UPLOAD_{kind}=SUCCESS init={STAMP}" in result.stdout
    assert (tmp_path / "events").read_text().count("sent ") == 2


@pytest.mark.parametrize("overrides, expected", [
    ({}, "--model opus --effort xhigh"),
    ({"LLM_MODEL": "claude-opus-5-6", "LLM_EFFORT": "high"}, "--model claude-opus-5-6 --effort high"),
])
def test_generator_names_its_model_and_effort(outlook, tmp_path, overrides, expected):
    _, _, run = outlook
    write_script(tmp_path / ".local/bin/claude", """
echo "$*" >> "$HOME/args"
echo "---"
echo "AlertLevel: Low"
echo "Confidence: High"
echo "## Days 1-5"
seq 1 50
""")
    result = run(**overrides)
    assert result.returncode == 0, result.stdout + result.stderr
    args = (tmp_path / "args").read_text()
    assert args.startswith(f"-p {expected} --allowedTools Read,Glob,Grep ")
    assert f"Running claude -p {expected} " in result.stdout
