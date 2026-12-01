import os
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_llm_generate_exposes_machine_parseable_status_markers():
    script = (REPO_ROOT / "LLM-GENERATE.sh").read_text(encoding="utf-8")

    assert "STATUS_LLM_GENERATION=" in script
    assert "ALERT_LLM_PROMPT_RENDER_FAILED" in script
    assert "STATUS_LLM_UPLOAD_PDF=" in script
    assert "STATUS_LLM_UPLOAD_MARKDOWN=" in script
    assert "scripts/validate_llm_outlook.py" in script


def test_submit_script_calls_the_outlook_stage_with_status_markers():
    submit = (REPO_ROOT / "scripts" / "submit_clyfar.sh").read_text(encoding="utf-8")
    stage = (REPO_ROOT / "scripts" / "run_llm_stage.sh").read_text(encoding="utf-8")

    assert "STATUS_FORECAST_EXPORT=" in submit
    assert "scripts/run_llm_stage.sh" in submit
    assert "STATUS_LLM_STAGE=" in stage
    assert "ALERT_LLM_STAGE_FAILED" in stage


def test_stage_fails_on_pdf_error_even_with_existing_outlook(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "sync_case_from_local.py").touch()
    generator = tmp_path / "LLM-GENERATE.sh"
    generator.write_text("#!/bin/sh\nexit 3\n")
    generator.chmod(0o755)
    cases = tmp_path / "cases"
    outlook = cases / "CASE_20260101_0000Z" / "llm_text" / "LLM-OUTLOOK-20260101_0000Z.md"
    outlook.parent.mkdir(parents=True)
    outlook.write_text("Older markdown\n")

    result = subprocess.run(
        [str(REPO_ROOT / "scripts" / "run_llm_stage.sh"), "2026010100"],
        env=os.environ | {
            "CLYFAR_DIR": str(tmp_path),
            "JSON_TESTS_ROOT": str(cases),
            "FFION_CHECKOUT": str(tmp_path / "brc-ffion"),
            "LLM_SKIP_UPLOAD": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 3
    assert "STATUS_LLM_STAGE=FAILED init=2026010100" in result.stdout
    assert "reason=pdf_generation_failed" in result.stdout
