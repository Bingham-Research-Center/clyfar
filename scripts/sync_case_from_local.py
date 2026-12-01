#!/usr/bin/env python3
"""
Populate CASE_YYYYMMDD_HHMMZ directories from a local JSON source tree.

This mirrors fetch_case_from_api.py but copies files from a local folder
instead of downloading over HTTP. For each requested init it copies:
 - forecast_possibility_heatmap_*_{init}.json  -> CASE_.../possibilities/
 - forecast_percentile_scenarios_*_{init}.json -> CASE_.../percentiles/
 - forecast_exceedance_probabilities_*_{init}.json -> CASE_.../probs/
 - forecast_clustering_summary_{init}.json      -> CASE_.../

Usage (from repo root):
    python scripts/sync_case_from_local.py --init 2025121518 \
        --source /path/to/json/forecasts --history 5
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from tempfile import TemporaryDirectory
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]


def parse_init(init: str) -> str:
    """Normalise init string to 'YYYYMMDD_HHMMZ'."""
    init = init.strip()
    if "_" in init and init.endswith("Z"):
        return init
    if len(init) == 10 and init.isdigit():
        date = init[:8]
        hour = init[8:]
        hhmm = hour.ljust(4, "0")
        return f"{date}_{hhmm}Z"
    raise ValueError(f"Unrecognised init format: {init}")


def case_root_for_init(base: Path, norm_init: str) -> Path:
    """Return CASE_YYYYMMDD_HHMMZ directory for a normalised init."""
    date, hhmmz = norm_init.split("_")
    hhmm = hhmmz.replace("Z", "")
    case_id = f"CASE_{date}_{hhmm}Z"
    return base / case_id


def gather_matches(source: Path, init_str: str) -> Dict[str, List[Path]]:
    """Collect local JSON files for a given init."""
    groups: Dict[str, List[Path]] = {
        "possibilities": [], "percentiles": [], "probs": [], "weather": [], "clustering": []
    }
    for path in source.glob(f"*{init_str}.json"):
        name = path.name
        if name.startswith("forecast_possibility_heatmap_"):
            groups["possibilities"].append(path)
        elif name.startswith("forecast_percentile_scenarios_"):
            groups["percentiles"].append(path)
        elif name.startswith("forecast_exceedance_probabilities"):
            groups["probs"].append(path)
        elif name.startswith("forecast_gefs_weather_"):
            groups["weather"].append(path)
        elif name.startswith("forecast_clustering_summary_"):
            groups["clustering"].append(path)
    return groups


def check_current_export(groups: Dict[str, List[Path]], case_root: Path, init: str) -> None:
    """Check the source inventory before a standalone outlook uses this CASE."""
    prefixes = {
        "possibilities": "forecast_possibility_heatmap_",
        "percentiles": "forecast_percentile_scenarios_",
        "weather": "forecast_gefs_weather_",
    }
    members = {}
    suffix = f"_{init}.json"
    for group, prefix in prefixes.items():
        members[group] = {
            path.name[len(prefix):-len(suffix)] for path in groups[group]
            if path.name != f"forecast_gefs_weather_percentiles{suffix}"
        }
        if not members[group]:
            raise ValueError(f"missing {group} members")
    if members["possibilities"] != members["percentiles"]:
        raise ValueError("possibility and percentile member sets differ")

    for group, stem, member_group in (
        ("probs", "forecast_exceedance_probabilities", "possibilities"),
        ("weather", "forecast_gefs_weather_percentiles", "weather"),
    ):
        name = stem + suffix
        aggregate = next((p for p in groups[group] if p.name == name), None)
        if aggregate is None:
            raise ValueError(f"missing {name}")
        count = json.loads(aggregate.read_bytes())["metadata"]["num_members"]
        # Exceedance excludes members without the median ozone column.
        actual = len(members[member_group])
        if (type(count) is not int or not 1 <= count <= actual
                or (group == "weather" and count != actual)):
            raise ValueError(f"{name} reports {count} members, found {actual}")

    for group in ("possibilities", "percentiles", "probs", "weather"):
        source_names = {p.name for p in groups[group]}
        stale = sorted(p.name for p in (case_root / group).glob("*.json")
                       if p.name not in source_names)
        if stale:
            raise ValueError(f"{group} contains files absent from the export: {stale[0]}")


def refresh_current_export(groups: Dict[str, List[Path]], case_root: Path, init: str) -> None:
    # Validate a snapshot before replacing any current input. The model also
    # reads prior outlooks from this tree, so keep llm_text and history intact.
    with TemporaryDirectory(dir=case_root.parent) as temp:
        staging = Path(temp)
        for files in groups.values():
            for source in files:
                snapshot = staging / source.name
                shutil.copy2(source, snapshot)
                try:
                    if not isinstance(json.loads(snapshot.read_bytes()), dict):
                        raise ValueError("expected a forecast JSON object")
                except ValueError as exc:
                    raise ValueError(f"{source.name}: {exc}") from exc
        staged = gather_matches(staging, init)
        check_current_export(staged, case_root, init)
        for group, files in staged.items():
            dest = case_root if group == "clustering" else case_root / group
            dest.mkdir(parents=True, exist_ok=True)
            for path in files:
                path.replace(dest / path.name)
            print(f"    - {group}: refreshed {len(files)} file(s)")


def copy_group(
    files: List[Path],
    dest_dir: Path,
    init_str: str,
    group: str,
    overwrite: bool = False,
) -> int:
    dest_dir.mkdir(parents=True, exist_ok=True)
    created = 0
    for src in files:
        # When multiple probability files exist, prefer the canonical name
        if group == "probs" and src.name != f"forecast_exceedance_probabilities_{init_str}.json":
            # Only keep non-standard filenames if the canonical file is missing
            canonical = dest_dir / f"forecast_exceedance_probabilities_{init_str}.json"
            if canonical.exists():
                continue
        dest = dest_dir / src.name
        if dest.exists() and not overwrite:
            continue
        shutil.copy2(src, dest)
        created += 1
    return created


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync CASE directories from a local forecast JSON folder."
    )
    parser.add_argument(
        "--init",
        required=True,
        help="Init time as YYYYMMDDHH or YYYYMMDD_HHMMZ",
    )
    parser.add_argument(
        "--history",
        type=int,
        default=5,
        help="Number of 6-hour inits (current + past) to ensure exist (default 5).",
    )
    parser.add_argument(
        "--source",
        required=True,
        type=str,
        help="Local directory containing forecast JSON files (flat).",
    )
    parser.add_argument(
        "--target-root",
        type=str,
        default=None,
        help="Target json_tests root for CASE directories (default: CLYFAR_JSON_TESTS_ROOT or repo data/json_tests).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing CASE files with source versions.",
    )
    parser.add_argument(
        "--require-current", action="store_true",
        help="Validate and refresh current CASE inputs. Historical inits use normal copy rules.",
    )
    args = parser.parse_args()

    source_dir = Path(args.source).expanduser().resolve()
    if not source_dir.exists():
        raise SystemExit(f"Source directory not found: {source_dir}")

    target_root = args.target_root or os.environ.get("CLYFAR_JSON_TESTS_ROOT")
    data_root = Path(target_root).expanduser().resolve() if target_root else REPO_ROOT / "data" / "json_tests"
    data_root.mkdir(parents=True, exist_ok=True)

    norm_init = parse_init(args.init)

    from datetime import datetime, timedelta

    init_dt = datetime.strptime(norm_init, "%Y%m%d_%H%MZ")
    history_inits = []
    for i in range(max(1, args.history)):
        dt = init_dt - timedelta(hours=6 * i)
        history_inits.append(dt.strftime("%Y%m%d_%H%MZ"))

    print(f"Source: {source_dir}")
    print(f"Target root: {data_root}")
    print(f"Ensuring {len(history_inits)} init(s): {', '.join(history_inits)}")

    for init_str in history_inits:
        case_root = case_root_for_init(data_root, init_str)
        case_root.mkdir(parents=True, exist_ok=True)

        groups = gather_matches(source_dir, init_str)
        if args.require_current and init_str == norm_init:
            try:
                refresh_current_export(groups, case_root, init_str)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                raise SystemExit(f"Incomplete CASE {init_str}: {exc}") from exc
            continue

        if not any(groups.values()):
            print(f"  Warning: no local files matched {init_str}; skipping CASE {case_root.name}")
            continue

        print(f"  Populating {case_root.name} ...")
        for group_name, files in groups.items():
            if not files:
                print(f"    - {group_name}: no files found locally")
                continue
            if group_name == "clustering":
                dest_dir = case_root
            else:
                dest_dir = case_root / group_name
            new_files = copy_group(
                files,
                dest_dir,
                init_str,
                group_name,
                overwrite=args.overwrite,
            )
            print(
                f"    - {group_name}: ensured {len(files)} file(s) "
                f"(copied {new_files}, skipped {len(files) - new_files})"
            )

    print("Done syncing CASE directories from local source.")


if __name__ == "__main__":
    main()
