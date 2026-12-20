#!/usr/bin/env python3
"""Write and push the GEFS weather JSON for one init, independently of a Clyfar run.

BasinWx draws its GEFS weather charts from 32 files a run: one
``forecast_gefs_weather_clyfarNNN_*`` per member and one
``forecast_gefs_weather_percentiles_*``. Clyfar's export writes them only at the
tail of an ozone run (``export_all_products``), so when the ozone model is off
for the summer the charts go blank, although nothing in them needs the fuzzy
inference (website ask P4).

This writes the same files from what ``run_gefs_clyfar.py --no-clyfar`` has
already saved: the per-variable, per-member series under
``<data-root>/gefs_representative/<init>/``. It runs no ozone model.

The files must match the ones an ozone run sends, so the member tables are put
together the way ``run_singlemember_inference`` does it, and the JSON is written
by the same two functions in ``export.to_basinwx``:

* the times are the snow series' times;
* the first time is blank for every variable (the ozone loop skips it, because
  solar radiation has no value at the analysis time);
* wind, solar and temperature are read at each time, blank where a series has
  no value there; sea-level pressure is the value nearest in time;
* snow, pressure, wind and solar are clipped to the fuzzy system's input range
  (``Clyfar.universes``), as the ozone run clips them before it stores them.
  Temperature is not an input and is not clipped.

``tests/test_push_gefs_weather.py`` holds the script to those rules.

Usage:
    python scripts/push_gefs_weather.py --init 2026120606
    python scripts/push_gefs_weather.py --init 2026120606 --dry-run --output-dir /scratch/...

John Lawson & Claude, December 2026
"""
import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

LOG = logging.getLogger("push_gefs_weather")

DEFAULT_DATA_ROOT = Path(
    os.environ.get("DATA_ROOT", Path.home() / "basinwx-data" / "clyfar"))
DEFAULT_DATA_TYPE = "forecasts"
WEATHER_COLUMNS = ["snow", "mslp", "wind", "solar", "temp"]
#: The variables the ozone run clips to the fuzzy system's input range.
CLIPPED = ["snow", "mslp", "wind", "solar"]
ALL_MEMBERS = ["c00"] + [f"p{n:02d}" for n in range(1, 31)]


def clyfar_member_name(gefs_member: str) -> str:
    """c00 -> clyfar000, p07 -> clyfar007 (as run_gefs_clyfar names them)."""
    if gefs_member == "c00":
        return "clyfar000"
    if gefs_member.startswith("p"):
        return f"clyfar{int(gefs_member[1:]):03d}"
    raise ValueError(f"Unknown GEFS member format: {gefs_member}")


def series_path(gefs_root: Path, init_dt: datetime, variable: str, member: str) -> Path:
    """Where run_gefs_clyfar.save_forecast_data put one member's series."""
    stamp = init_dt.strftime("%Y%m%d_%H%MZ")
    return Path(gefs_root) / stamp / f"{stamp}_{variable}_{member}_df.parquet"


def member_weather_frame(
    series: Dict[str, pd.Series],
    limits: Optional[Dict[str, tuple]] = None,
) -> pd.DataFrame:
    """One member's weather table, as an ozone run stores it.

    Args:
        series: variable -> its series for this member (snow, mslp, wind, solar, temp).
        limits: variable -> (min, max) to clip to; the fuzzy system's input ranges.

    Returns:
        A frame on the snow series' times with the five weather columns.
    """
    times = series["snow"].index
    frame = pd.DataFrame(index=times)
    for name in WEATHER_COLUMNS:
        values = series[name]
        if name == "mslp":
            # Pressure may be on a coarser time step: take the value nearest in time.
            if len(values):
                nearest = values.index.get_indexer(times, method="nearest")
                column = values.to_numpy(dtype=float)[nearest]
            else:
                column = np.full(len(times), np.nan)
        else:
            column = values.reindex(times).to_numpy(dtype=float)
        if limits and name in limits:
            low, high = limits[name]
            # np.clip leaves NaN as NaN, which is what the ozone run does with it.
            column = np.clip(column, low, high)
        frame[name] = column
    # The ozone loop skips the first time, so its files carry nothing there.
    if len(frame):
        frame.iloc[0] = np.nan
    frame.attrs["solar_estimated_hours"] = list(series["solar"].attrs.get("solar_estimated_hours", []))
    return frame


def load_member_frames(
    gefs_root: Path,
    init_dt: datetime,
    members: List[str],
    array_names: Dict[str, str],
    limits: Optional[Dict[str, tuple]] = None,
) -> Dict[str, pd.DataFrame]:
    """Read every member's saved series and build its weather table.

    A member with a series missing is left out and named in the log; the caller
    decides whether that is acceptable.
    """
    frames: Dict[str, pd.DataFrame] = {}
    for member in members:
        series = {}
        for variable in WEATHER_COLUMNS:
            path = series_path(gefs_root, init_dt, variable, member)
            if not path.exists():
                LOG.warning("No %s series for %s: %s", variable, member, path)
                break
            series[variable] = pd.read_parquet(path)[array_names[variable]]
        else:
            frames[clyfar_member_name(member)] = member_weather_frame(series, limits)
    return frames


def fuzzy_input_limits() -> Dict[str, tuple]:
    """(min, max) of each input the fuzzy system clips to."""
    from fis.v0p9 import Clyfar

    universes = Clyfar().universes
    return {
        name: (float(universes[name].min()), float(universes[name].max()))
        for name in CLIPPED
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Write and upload the GEFS weather JSON for one init time")
    parser.add_argument(
        "--init", required=True,
        type=lambda s: datetime.strptime(s, "%Y%m%d%H"),
        help="Forecast init time, YYYYMMDDHH")
    parser.add_argument(
        "--data-root", default=str(DEFAULT_DATA_ROOT),
        help=f"Clyfar data root (default: {DEFAULT_DATA_ROOT})")
    parser.add_argument(
        "--gefs-root", default=None,
        help="Where the saved series are (default: $CLYFAR_GEFS_DATA_ROOT, "
             "else <data-root>/gefs_representative)")
    parser.add_argument(
        "--output-dir", default=None,
        help="Where the JSON is written (default: <data-root>/basinwx_export)")
    parser.add_argument(
        "--members", default=None,
        help="Comma-separated GEFS members, e.g. c00,p01 (default: all 31)")
    parser.add_argument(
        "--min-members", type=int, default=None,
        help="Fewest members that must have every series (default: all asked for)")
    parser.add_argument(
        "--data-type", default=DEFAULT_DATA_TYPE,
        help=f"Upload bucket (default: {DEFAULT_DATA_TYPE})")
    parser.add_argument(
        "--server-url", default=None,
        help="Single-host override (default: fan out to every configured site)")
    parser.add_argument(
        "--dry-run", action="store_true", help="Write the files, upload nothing")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S")

    data_root = Path(args.data_root).expanduser()
    gefs_root = Path(
        args.gefs_root
        or os.environ.get("CLYFAR_GEFS_DATA_ROOT")
        or data_root / "gefs_representative").expanduser()
    output_dir = Path(args.output_dir or data_root / "basinwx_export").expanduser()
    members = ([m.strip() for m in args.members.split(",")]
               if args.members else list(ALL_MEMBERS))
    min_members = len(members) if args.min_members is None else args.min_members

    from export.to_basinwx import (
        export_gefs_weather_members,
        export_gefs_weather_percentiles,
    )
    from utils.lookups import Lookup

    lookup = Lookup()
    array_names = {v: lookup.string_dict[v]["array_name"] for v in WEATHER_COLUMNS}

    frames = load_member_frames(
        gefs_root, args.init, members, array_names, fuzzy_input_limits())
    if len(frames) < max(min_members, 1):
        # Loud by default: too few members almost always means the GEFS stage
        # failed upstream.
        LOG.error("Only %d of %d members have every series for init %s under %s",
                  len(frames), len(members), args.init.strftime("%Y-%m-%d %HZ"),
                  gefs_root)
        return 1

    files = export_gefs_weather_members(frames, args.init, str(output_dir))
    files.append(export_gefs_weather_percentiles(frames, args.init, str(output_dir)))
    LOG.info("Wrote %d files for init %s to %s (%d members)", len(files),
             args.init.strftime("%Y%m%d-%H%M"), output_dir, len(frames))

    if args.dry_run:
        LOG.info("Dry run -- nothing uploaded")
        return 0

    try:
        from brc_tools.download.push_data import load_config_urls, send_json_to_all
    except ImportError as exc:
        LOG.error("Cannot import brc_tools (%s). Install it: "
                  "pip install -e /path/to/brc-tools", exc)
        return 1

    api_key, config_urls = load_config_urls()
    urls = [args.server_url.rstrip("/")] if args.server_url else config_urls
    LOG.info("Uploading to %d host(s): primary=%s mirrors=%s",
             len(urls), urls[0], urls[1:])

    failures = 0
    for path in files:
        try:
            send_json_to_all(urls, str(path), args.data_type, api_key)
        except Exception as exc:
            # send_json_to_all raises only when the PRIMARY host fails.
            LOG.error("Primary upload failed for %s: %s", Path(path).name, exc)
            failures += 1

    if failures:
        LOG.error("%d/%d file(s) failed on the primary host", failures, len(files))
        return 1

    LOG.info("Uploaded %d file(s) to %s", len(files), args.data_type)
    return 0


if __name__ == "__main__":
    sys.exit(main())
