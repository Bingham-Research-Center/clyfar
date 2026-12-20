from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_submit_defaults_skip_internal_export():
    text = (REPO_ROOT / "scripts" / "submit_clyfar.sh").read_text()
    assert 'CLYFAR_SKIP_INTERNAL_EXPORT="${CLYFAR_SKIP_INTERNAL_EXPORT:-1}"' in text
    assert "export CLYFAR_SKIP_INTERNAL_EXPORT" in text


def test_run_gefs_honors_skip_internal_export():
    text = (REPO_ROOT / "run_gefs_clyfar.py").read_text()
    assert 'CLYFAR_SKIP_INTERNAL_EXPORT' in text
    assert "Skipping internal BasinWx export in run_gefs_clyfar" in text


def test_scheduled_ozone_default_and_retry_exports():
    import os
    import subprocess

    script = (REPO_ROOT / "scripts" / "submit_clyfar.sh").read_text()
    defaults = script.split("# Scheduled runs opt in.", 1)[1].split("# Auto-detect", 1)[0]
    defaults = defaults[defaults.index("\n"):]
    for overrides, expected in [
        ({}, "3 auto"),
        ({"CLYFAR_OZONE_MEMORY": "1"}, "1"),
        ({"CLYFAR_OZONE_MEMORY": "0"}, "0"),
        ({"CLYFAR_OZONE_SNAPSHOT": "/archive/edition.json"}, "3 /archive/edition.json"),
    ]:
        cmd = defaults + """bash -c 'echo "$CLYFAR_OZONE_MEMORY" "${CLYFAR_OZONE_SNAPSHOT:-}"'"""
        assert subprocess.check_output(["bash", "-ec", cmd], text=True,
                                       env={"PATH": os.environ["PATH"], **overrides}).strip() == expected
    assert "--export=ALL,RETRY_COUNT=" in script
