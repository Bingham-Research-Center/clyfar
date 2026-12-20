"""Read a pre-initialization ozone_week snapshot without a live station query."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from utils.lookups import ozone_stids


def _timestamp(value):
    t = pd.Timestamp(value)
    if t.tz is None or pd.isna(t):
        raise ValueError("Expected a timestamp with an explicit offset")
    return t.tz_convert("UTC")


def ozone_start(path, init_dt):
    """Use two or more distinct sites in the same recent hourly slot."""
    result = {"status": "unavailable", "ppb": None}
    if not path:
        return result
    init = pd.to_datetime(init_dt, utc=True)
    if path == "auto":
        # brc-data-ops writes ozone_week at :42 UTC. Use only the previous
        # hour's edition, never a newer file from the same seven-day series.
        issued_slot = init.floor("h") - pd.Timedelta(minutes=18)
        name = issued_slot.strftime("ozone_week_%Y%m%d_%H%MZ.json")
        path = Path.home() / ".cache" / "brc-tools" / "basinwx" / name
    result["file"] = Path(path).name
    try:
        data = Path(path).read_bytes()
        result["sha256"] = hashlib.sha256(data).hexdigest()
        doc = json.loads(data)
        if (doc["product"] != "ozone_week" or doc["units"]["ozone"] != "ppb"
                or doc["source"] != "Synoptic time series"):
            return dict(result, status="invalid_source")
        issued = _timestamp(doc["generated_at"])
        result["generated_at"] = issued.isoformat()
        if issued > init:
            return dict(result, status="future_snapshot")
        hours = [_timestamp(t) for t in doc["hours"]]
        if hours != sorted(set(hours)) or any(t > issued or t != t.floor("h") for t in hours):
            return dict(result, status="invalid_hours")
        stations = {}
        for site in doc["stations"]:
            name = site["stid"]
            if name not in ozone_stids:
                continue
            if name in stations or not isinstance(site["ozone"], list) or len(site["ozone"]) != len(hours):
                return dict(result, status="invalid_station")
            stations[name] = site["ozone"]
        for i in reversed(range(len(hours))):
            age = (init - hours[i]).total_seconds() / 3600
            if age > 3:
                break
            reports = {name: row[i] for name, row in stations.items()
                       if type(row[i]) in (int, float) and 0 <= row[i] <= 140}
            if len(reports) >= 2:
                return dict(result, status="applied", time=hours[i].isoformat(), age_hours=age,
                            reports=reports, ppb=float(np.median(list(reports.values()))),
                            screening="units_time_range_only")
    except FileNotFoundError:
        return dict(result, status="missing_snapshot")
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return dict(result, status="invalid_snapshot")
    return dict(result, status="insufficient_recent_stations")
