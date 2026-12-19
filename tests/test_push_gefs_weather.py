"""The GEFS weather JSON written outside an ozone run must match the ozone run's.

`scripts/push_gefs_weather.py` rebuilds each member's weather table from the saved
series. These tests hold it to what `run_singlemember_inference` does to the same
series before `export.to_basinwx` writes them.
"""
import json
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from scripts.push_gefs_weather import (
    WEATHER_COLUMNS,
    clyfar_member_name,
    load_member_frames,
    member_weather_frame,
    series_path,
)

LIMITS = {"snow": (0.0, 250.0), "mslp": (950.0, 1070.0),
          "wind": (0.0, 15.0), "solar": (0.0, 800.0)}
ARRAY_NAMES = {"snow": "sde", "mslp": "prmsl", "wind": "si10",
               "solar": "sdswrf", "temp": "t2m"}


def _series():
    times = pd.date_range("2026-12-06 06:00", periods=5, freq="3h")
    return {
        "snow": pd.Series([10.0, 20.0, 300.0, 40.0, 50.0], index=times),
        # Pressure on a coarser step: only every other time.
        "mslp": pd.Series([1000.0, 1010.0, 1020.0], index=times[::2]),
        "wind": pd.Series([1.0, 2.0, 30.0, 4.0, 5.0], index=times),
        # Solar starts one step late, as it does in a real run.
        "solar": pd.Series([100.0, 900.0, 300.0, 400.0], index=times[1:]),
        "temp": pd.Series([-5.0, -60.0, 50.0, 0.0, 1.0], index=times),
    }


def test_times_are_the_snow_series_and_the_first_is_blank():
    frame = member_weather_frame(_series(), LIMITS)

    assert list(frame.columns) == WEATHER_COLUMNS
    assert frame.index.equals(_series()["snow"].index)
    assert frame.iloc[0].isna().all()
    assert frame.iloc[1:].notna().all().all()


def test_inputs_are_clipped_to_the_fuzzy_range_and_temperature_is_not():
    frame = member_weather_frame(_series(), LIMITS)

    assert frame["snow"].iloc[2] == 250.0
    assert frame["wind"].iloc[2] == 15.0
    assert frame["solar"].iloc[2] == 800.0
    assert frame["temp"].iloc[1] == -60.0
    assert frame["temp"].iloc[2] == 50.0


def test_pressure_is_the_value_nearest_in_time():
    frame = member_weather_frame(_series(), LIMITS)

    # 09Z has no pressure of its own; 06Z and 12Z are equally near and the earlier
    # wins, as pandas' "nearest" does in the ozone run.
    assert frame["mslp"].iloc[2] == 1010.0
    assert frame["mslp"].iloc[4] == 1020.0
    assert frame["mslp"].iloc[1] in (1000.0, 1010.0)


def test_a_time_missing_from_a_series_is_blank_not_filled():
    series = _series()
    series["wind"] = series["wind"].drop(series["wind"].index[3])

    frame = member_weather_frame(series, LIMITS)

    assert np.isnan(frame["wind"].iloc[3])
    assert frame["wind"].iloc[4] == 5.0


def test_member_names_follow_clyfar():
    assert clyfar_member_name("c00") == "clyfar000"
    assert clyfar_member_name("p07") == "clyfar007"
    assert clyfar_member_name("p30") == "clyfar030"
    with pytest.raises(ValueError):
        clyfar_member_name("mean")


def test_a_member_with_a_series_missing_is_left_out(tmp_path):
    init = datetime(2026, 12, 6, 6)
    for member in ("c00", "p01"):
        for variable, values in _series().items():
            if member == "p01" and variable == "solar":
                continue
            path = series_path(tmp_path, init, variable, member)
            path.parent.mkdir(parents=True, exist_ok=True)
            values.to_frame(ARRAY_NAMES[variable]).to_parquet(path)

    frames = load_member_frames(tmp_path, init, ["c00", "p01"], ARRAY_NAMES, LIMITS)

    assert list(frames) == ["clyfar000"]


def test_the_files_have_the_shape_the_website_reads(tmp_path):
    pytest.importorskip("brc_tools.download.push_data")
    from export.to_basinwx import (
        export_gefs_weather_members,
        export_gefs_weather_percentiles,
    )

    init = datetime(2026, 12, 6, 6)
    frames = {"clyfar000": member_weather_frame(_series(), LIMITS),
              "clyfar001": member_weather_frame(_series(), LIMITS)}

    members = export_gefs_weather_members(frames, init, str(tmp_path))
    percentiles = export_gefs_weather_percentiles(frames, init, str(tmp_path))

    assert [p.rsplit("/", 1)[-1] for p in members] == [
        "forecast_gefs_weather_clyfar000_20261206_0600Z.json",
        "forecast_gefs_weather_clyfar001_20261206_0600Z.json",
    ]
    member = json.loads(open(members[0]).read())
    assert member["metadata"]["member"] == "clyfar000"
    assert member["metadata"]["init_datetime"] == "2026-12-06T06:00:00Z"
    assert member["weather"]["snow"] == [None, 20, 250, 40, 50]
    assert len(member["forecast_times"]) == 5
    pct = json.loads(open(percentiles).read())
    assert pct["metadata"]["product_type"] == "gefs_weather_percentiles"
    assert pct["weather_percentiles"]["wind"]["p50"][2] == 15.0


def test_percentiles_keep_blank_times_and_align_unequal_members(tmp_path):
    """A missing member step and an all-missing column have different meanings."""
    import warnings

    pytest.importorskip("brc_tools.download.push_data")
    from export.to_basinwx import export_gefs_weather_percentiles

    init = datetime(2026, 12, 6, 6)
    times = pd.DatetimeIndex([init + pd.Timedelta(hours=h) for h in (0, 240, 246, 252)])
    frames = {
        "clyfar001": pd.DataFrame({"solar": [np.nan, 80, 0, 240]}, index=times),
        "clyfar002": pd.DataFrame({"solar": [np.nan, 100, 300]}, index=times.delete(2)),
    }
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        path = export_gefs_weather_percentiles(frames, init, str(tmp_path), [90, 10, 50])
    with open(path) as stream:
        doc = json.load(stream)
    assert doc["forecast_times"] == times.strftime("%Y-%m-%dT%H:%M:%SZ").tolist()
    assert doc["weather_percentiles"]["solar"] == {
        "p90": [None, 98, 0, 294], "p10": [None, 82, 0, 246], "p50": [None, 90, 0, 270],
    }
    assert doc["weather_percentiles"]["snow"]["p50"] == []
