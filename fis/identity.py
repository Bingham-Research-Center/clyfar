"""Version identities belong to the code and data that produced the member table."""
import hashlib
from pathlib import Path
import subprocess

from __init__ import __version__ as software_version

ROOT = Path(__file__).resolve().parent.parent
CONTROL = "v0p9"
FIS_VERSIONS = (CONTROL,)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_value(*args):
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def producer_identity(version, init):
    if version not in FIS_VERSIONS:
        raise ValueError(f"Unknown FIS version {version!r}")
    status = git_value("status", "--porcelain", "--untracked-files=normal")
    sources = ["fis/v0p9.py", "fis/fis.py", "run_gefs_clyfar.py"]
    return {
        "software_version": software_version,
        "fis_version": version,
        "source_sha256": {name: digest(ROOT / name) for name in sources},
        "lookup_sha256": None,
        "git_commit": git_value("rev-parse", "HEAD"),
        "git_dirty": None if status is None else bool(status),
        "init_utc": init.strftime("%Y%m%d%H"),
    }


def forecast_metadata(tables, init):
    """Resolve the common original identity, including older unlabelled parquets."""
    identities = [frame.attrs.get("clyfar_producer") for frame in tables.values()]
    identity = identities[0] if identities else None
    if any(other != identity for other in identities):
        raise ValueError("Mixed producer identities in forecast member tables")
    if identity is None:
        return {"data_source": "Clyfar (legacy archive, version unknown)"}
    if identity["init_utc"] != init.strftime("%Y%m%d%H"):
        raise ValueError("Member table initialisation differs from requested export")
    return {"data_source": f"Clyfar v{identity['software_version']}", "producer": identity}
