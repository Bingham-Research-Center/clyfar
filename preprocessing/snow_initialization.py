"""Observation initialization for the Basin snow series, in millimetres."""

import os
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from utils.lookups import snow_stids

WINDOW = pd.Timedelta(hours=24)
MIN_STATIONS = 3


def snow_anchor(payload, init_dt):
    """Use one latest primary sensor report per COOP site in (init-24h, init]."""
    init = pd.to_datetime(init_dt, utc=True)
    if payload.get("UNITS", {}).get("snow_depth") not in ("Millimeters", "mm"):
        return {"status": "unverified_units", "depth_mm": None}

    reports = {}
    for station in payload.get("STATION", []):
        stid = station.get("STID")
        if stid not in snow_stids:
            continue
        obs = station.get("OBSERVATIONS", {})
        times = obs.get("date_time", [])
        values = obs.get("snow_depth_set_1", [])
        if len(times) != len(values):
            continue
        for when, value in zip(times, values):
            if not isinstance(when, str) or isinstance(value, bool):
                continue
            try:
                timestamp = pd.Timestamp(when)
                depth = float(value)
            except (TypeError, ValueError, OverflowError):
                continue
            if timestamp.tz is None or not init - WINDOW < timestamp <= init:
                continue
            if not np.isfinite(depth) or depth < 0:
                continue
            if stid not in reports or timestamp > reports[stid][0]:
                reports[stid] = (timestamp, depth)

    result = {
        "status": "insufficient_stations",
        "depth_mm": None,
        "reports": {
            site: {"time": stamp.isoformat(), "depth_mm": value}
            for site, (stamp, value) in reports.items()
        },
    }
    if len(reports) >= MIN_STATIONS:
        # Match the spatial statistic of the GEFS snow predictor.
        values = [depth for _, depth in reports.values()]
        result.update(status="observed", depth_mm=float(np.quantile(values, 0.75, method="hazen")))
    return result


def fetch_snow_anchor(init_dt):
    """One bounded Synoptic request per run. Never log a URL containing a token."""
    init = pd.to_datetime(init_dt, utc=True)
    try:
        token = os.environ.get("SYNOPTIC_API_TOKEN")
        if not token:
            import tomllib

            config = Path.home() / ".config/SynopticPy/config.toml"
            token = tomllib.loads(config.read_text()).get("token")
        if not token:
            return {"status": "no_token", "depth_mm": None}
        response = requests.get(
            "https://api.synopticdata.com/v2/stations/timeseries",
            params={
                "token": token, "stid": ",".join(snow_stids), "vars": "snow_depth",
                "start": (init - WINDOW).strftime("%Y%m%d%H%M"),
                "end": init.strftime("%Y%m%d%H%M"), "obtimezone": "utc",
                "units": "metric", "qc": "on", "qc_remove_data": "on",
            },
            timeout=(5, 15),
        )
        response.raise_for_status()
        return snow_anchor(response.json(), init)
    except (OSError, ImportError, ValueError, TypeError, AttributeError) as exc:
        # Requests transport errors also inherit OSError.
        return {"status": "unavailable", "error": type(exc).__name__, "depth_mm": None}


def adjust_snow_mm(raw_mm, observed_mm):
    """Apply GEFS changes from f000, discarding melt below zero at each step."""
    raw = np.asarray(raw_mm, dtype=float)
    if not len(raw) or not np.isfinite(raw[0]) or raw[0] < 0:
        return raw.copy()
    if not np.isfinite(observed_mm) or observed_mm < 0:
        raise ValueError("Snow anchor must be a finite nonnegative depth in mm")
    adjusted = np.full_like(raw, np.nan)
    previous = raw[0]
    depth = observed_mm
    for i, current in enumerate(raw):
        if np.isfinite(current) and current >= 0:
            depth = max(0.0, depth + (current - previous))
            adjusted[i] = depth
            previous = current
    return adjusted


def initialize_snow_members(frames, init_dt, *, use_observations=True):
    """Apply one station estimate and each member's own grid transition."""
    anchor = {"status": "disabled", "depth_mm": None}
    if use_observations:
        for frame in frames.values():
            if (frame.empty or frame.index[0] != init_dt or not frame.index.is_monotonic_increasing
                    or not frame.index.is_unique or not np.isfinite(frame.sde.iloc[0])
                    or frame.sde.iloc[0] < 0):
                return {"status": "invalid_gefs_start", "depth_mm": None}
        anchor = fetch_snow_anchor(init_dt)

    seam = pd.Timestamp(init_dt) + pd.Timedelta(hours=240)
    fallback = []
    corrected = 0
    for member, frame in frames.items():
        raw = frame.sde.to_numpy(dtype=float)
        depth = anchor["depth_mm"]
        adjusted = adjust_snow_mm(raw, depth) if depth is not None else raw.copy()
        applied = False
        if len(frame) and frame.index[-1] > seam:
            coarse = frame.attrs.get("coarse_snow_240_mm")
            if (coarse is not None and np.isfinite(coarse) and coarse >= 0
                    and seam in frame.index):
                i = frame.index.get_loc(seam)
                if np.isfinite(adjusted[i]) and adjusted[i] >= 0:
                    # Keep the adjusted fine depth at f240. Apply only changes
                    # within the coarse grid, including melt down to zero.
                    late = np.r_[coarse, raw[i+1:]]
                    adjusted[i+1:] = adjust_snow_mm(late, adjusted[i])[1:]
                    applied = True
                    corrected += 1
            if not applied:
                fallback.append(member)
        if applied or depth is not None:
            frame["sde_raw_mm"] = raw
            frame["sde"] = adjusted

    if corrected or fallback:
        anchor["grid_transition"] = {"corrected": corrected, "fallback": fallback}
    return anchor
