import json
import os
from pathlib import Path
import subprocess

import pytest


REPO = Path(__file__).resolve().parents[1]
INIT = "20260101_0000Z"
SCRIPTS = REPO / "scripts"


@pytest.fixture
def case_env(tmp_path):
    export = tmp_path / "export"
    export.mkdir()
    for prefix in ("possibility_heatmap", "percentile_scenarios", "gefs_weather"):
        for member in ("clyfar000", "clyfar001"):
            (export / f"forecast_{prefix}_{member}_{INIT}.json").write_text("{}")
    for stem in ("exceedance_probabilities", "gefs_weather_percentiles"):
        (export / f"forecast_{stem}_{INIT}.json").write_text(json.dumps({"metadata": {"num_members": 2}}))
    # A generator invocation is a test failure. Use the real sync and wrappers.
    (tmp_path / "scripts").symlink_to(SCRIPTS)
    generator = tmp_path / "LLM-GENERATE.sh"
    generator.write_text('#!/bin/sh\ntouch "$CLYFAR_DIR/invoked"\nexit 1\n')
    generator.chmod(0o755)
    return os.environ | {
        "CLYFAR_DIR": str(tmp_path),
        "EXPORT_DIR": str(export),
        "CLYFAR_JSON_TESTS_ROOT": str(tmp_path / "cases"),
        "JSON_TESTS_ROOT": str(tmp_path / "cases"),
        "FFION_CHECKOUT": str(tmp_path / "ffion"),
        "MPLCONFIGDIR": str(tmp_path / "mpl"),
        "LLM_SKIP_UPLOAD": "1",
    }


def run(name, env, *args):
    return subprocess.run([SCRIPTS / name, "2026010100", *args], text=True,
                          capture_output=True, env=env, check=False)


def test_check_accepts_two_member_export_without_optional_history_or_clustering(case_env):
    result = run("run_llm_outlook.sh", case_env, "--check")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", ["run_llm_outlook.sh", "run_llm_stage.sh"])
@pytest.mark.parametrize("failure", ["group", "member", "truncated", "source"])
def test_sync_failure_stops_before_generator_with_previous_case(case_env, name, failure):
    assert run("run_llm_outlook.sh", case_env, "--check").returncode == 0
    export = Path(case_env["EXPORT_DIR"])
    if failure == "source":
        case_env["EXPORT_DIR"] = str(export / "absent")
    elif failure == "group":
        next(export.glob("forecast_exceedance*")).unlink()
    elif failure == "member":
        next(export.glob("forecast_possibility*")).unlink()
    else:
        next(export.glob("forecast_percentile_scenarios*")).write_text("{")
    result = run(name, case_env)
    saved = Path(case_env["JSON_TESTS_ROOT"]) / f"CASE_{INIT}" / "percentiles"
    assert all(json.loads(p.read_bytes()) == {} for p in saved.glob("*.json"))
    assert result.returncode != 0
    assert not (Path(case_env["CLYFAR_DIR"]) / "invoked").exists()
    if name == "run_llm_stage.sh":
        assert "reason=case_sync_failed" in result.stdout
