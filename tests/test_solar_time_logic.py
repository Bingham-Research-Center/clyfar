import datetime as dt

import numpy as np
import pandas as pd
import pytz

from preprocessing.representative_nwp_values import (
    LOCAL_SOLAR_TIMEZONE,
    _fill_late_solar_with_persistence,
)
from preprocessing.representative_obs import MOUNTAIN_TIMEZONE, get_solar_noon


def _synthetic_solar_df(init_dt: dt.datetime, max_h: int = 240, delta_h: int = 3) -> pd.DataFrame:
    """Create deterministic solar values keyed to local hour for lookup tests."""
    idx = pd.date_range(init_dt, periods=(max_h // delta_h) + 1, freq=f"{delta_h}h")
    idx_utc = idx.tz_localize("UTC")
    local_hours = idx_utc.tz_convert(MOUNTAIN_TIMEZONE).hour
    values = local_hours.astype(float) * 10.0
    return pd.DataFrame({"sdswrf": values}, index=idx)


def test_fill_late_solar_uses_local_hour_lookup_across_dst():
    init_dt = dt.datetime(2026, 2, 27, 0, 0)
    base = _synthetic_solar_df(init_dt, max_h=240, delta_h=3)

    filled = _fill_late_solar_with_persistence(
        solar_df=base,
        init_dt_naive=init_dt,
        delta_h=3,
        max_h=264,
        local_tz=MOUNTAIN_TIMEZONE,
    )

    # +249h falls after the DST transition (Sunday 2026-03-08), so local-hour
    # mapping should still resolve correctly in America/Denver.
    target_ts = pd.Timestamp(init_dt) + pd.Timedelta(hours=249)
    expected_local_hour = target_ts.tz_localize("UTC").tz_convert(MOUNTAIN_TIMEZONE).hour
    expected_value = float(expected_local_hour) * 10.0

    assert target_ts in filled.index
    assert float(filled.loc[target_ts, "sdswrf"]) == expected_value
    assert int(filled.loc[target_ts, "fxx"]) == 249


def test_fill_late_solar_uses_anchor_median_per_local_hour():
    init_dt = dt.datetime(2026, 2, 27, 0, 0)
    base = _synthetic_solar_df(init_dt, max_h=240, delta_h=3)

    # Distort one sample so expected post-240h value must still be the local-hour
    # median, not simply a copied terminal value.
    first_idx = base.index[0]
    base.loc[first_idx, "sdswrf"] = -999.0

    target_ts = pd.Timestamp(init_dt) + pd.Timedelta(hours=255)
    target_local_hour = target_ts.tz_localize("UTC").tz_convert(LOCAL_SOLAR_TIMEZONE).hour

    idx_utc = pd.DatetimeIndex(base.index).tz_localize("UTC")
    fxx = np.round(
        (idx_utc - pd.Timestamp(init_dt, tz="UTC")).total_seconds() / 3600.0
    ).astype(int)
    anchor = base.loc[fxx <= 240, "sdswrf"]
    anchor_hours = idx_utc[fxx <= 240].tz_convert(LOCAL_SOLAR_TIMEZONE).hour
    expected_value = float(anchor.groupby(anchor_hours).median().loc[target_local_hour])

    filled = _fill_late_solar_with_persistence(
        solar_df=base,
        init_dt_naive=init_dt,
        delta_h=3,
        max_h=264,
        local_tz=LOCAL_SOLAR_TIMEZONE,
    )

    assert float(filled.loc[target_ts, "sdswrf"]) == expected_value


def test_fill_late_solar_uses_nearest_hour_when_target_hour_missing():
    init_dt = dt.datetime(2026, 2, 27, 0, 0)
    base = _synthetic_solar_df(init_dt, max_h=240, delta_h=3)
    target_ts = pd.Timestamp(init_dt) + pd.Timedelta(hours=249)
    target_local_hour = target_ts.tz_localize("UTC").tz_convert(LOCAL_SOLAR_TIMEZONE).hour

    idx_utc = pd.DatetimeIndex(base.index).tz_localize("UTC")
    fxx = np.round(
        (idx_utc - pd.Timestamp(init_dt, tz="UTC")).total_seconds() / 3600.0
    ).astype(int)
    target_hour_mask = (fxx <= 240) & (
        idx_utc.tz_convert(LOCAL_SOLAR_TIMEZONE).hour == target_local_hour
    )

    sparse = base.copy()
    sparse.loc[sparse.index[target_hour_mask], "sdswrf"] = np.nan
    anchor_df = sparse.loc[(fxx <= 240), ["sdswrf"]].copy()
    anchor_df["hour"] = idx_utc[fxx <= 240].tz_convert(LOCAL_SOLAR_TIMEZONE).hour
    grouped = anchor_df.dropna(subset=["sdswrf"]).groupby("hour")["sdswrf"].median()
    available_hours = sorted(int(h) for h in grouped.index.tolist())
    nearest_hour = min(
        available_hours,
        key=lambda h: min((h - target_local_hour) % 24, (target_local_hour - h) % 24),
    )
    expected_value = float(grouped.loc[nearest_hour])

    filled = _fill_late_solar_with_persistence(
        solar_df=sparse,
        init_dt_naive=init_dt,
        delta_h=3,
        max_h=264,
        local_tz=LOCAL_SOLAR_TIMEZONE,
    )

    assert float(filled.loc[target_ts, "sdswrf"]) == expected_value
    assert int(filled.loc[target_ts, "fxx"]) == 249


def test_fill_late_solar_dst_transition_does_not_collapse_to_single_value():
    init_dt = dt.datetime(2026, 2, 25, 18, 0)
    base = _synthetic_solar_df(init_dt, max_h=240, delta_h=3)

    filled = _fill_late_solar_with_persistence(
        solar_df=base,
        init_dt_naive=init_dt,
        delta_h=3,
        max_h=384,
        local_tz=LOCAL_SOLAR_TIMEZONE,
    )

    # After DST starts (2026-03-08), long-lead samples are 6-hourly.
    # They should map to nearest local-hour anchors, not collapse to one
    # anchor-wide median value.
    sample_hours = [258, 264, 270, 276]
    sample_values = [
        float(filled.loc[pd.Timestamp(init_dt) + pd.Timedelta(hours=h), "sdswrf"])
        for h in sample_hours
    ]
    assert len(set(sample_values)) > 1


def test_get_solar_noon_is_timezone_aware_and_dst_sensitive():
    tz = pytz.timezone(MOUNTAIN_TIMEZONE)

    # Day before and day of DST start in 2026 (Sunday, March 8, 2026).
    noon_before = get_solar_noon(dt.date(2026, 3, 7), tz)
    noon_after = get_solar_noon(dt.date(2026, 3, 8), tz)

    assert noon_before.tzinfo is not None
    assert noon_after.tzinfo is not None
    assert noon_before.utcoffset() != noon_after.utcoffset()
    assert 11 <= noon_before.hour <= 13
    assert 11 <= noon_after.hour <= 13


def test_keep_native_six_hour_flux_and_scale_missing_first_half():
    start = pd.Timestamp("2026-12-01 12:00", tz="UTC")
    leads = [3, 6, 27, 30, 51, 54, 240, 246, 252, 270]
    base = pd.DataFrame(
        {"sdswrf": [20., 100., 30., 100., 150., 100., 8., 80., 0., 120.]},
        index=start + pd.to_timedelta(leads, unit="h"),
    )
    filled = _fill_late_solar_with_persistence(base, start, 3, 270)
    values = filled.set_index("fxx").sdswrf
    np.testing.assert_allclose(values.loc[leads], base.sdswrf)
    # The median of the matched first-half ratios is 0.3.
    np.testing.assert_allclose(values.loc[[243, 249, 267]], [24., 0., 36.])
    assert filled.index.is_unique
    assert 246 not in filled.attrs["solar_estimated_hours"]
    assert 243 in filled.attrs["solar_estimated_hours"]


def test_six_hour_solar_fills_invalid_only_from_early_period():
    start = pd.Timestamp("2026-12-01")
    base = pd.DataFrame(
        {"sdswrf": [14., 20., 999., -1., np.inf, np.nan]},
        index=start + pd.to_timedelta([6, 30, 246, 270, 294, 318], unit="h"),
    )
    filled = _fill_late_solar_with_persistence(base, start, 6, 384)
    values = filled.set_index("fxx").sdswrf
    assert values.loc[246] == 999.
    assert (values.loc[[270, 294, 318, 342]] == 17.).all()
    assert list(values.index[2:]) == list(range(246, 385, 6))


def test_no_early_solar_does_not_turn_missing_into_night():
    start = pd.Timestamp("2026-12-01")
    base = pd.DataFrame({"sdswrf": [6.]}, index=[start + pd.Timedelta(hours=246)])
    filled = _fill_late_solar_with_persistence(base, start, 6, 252)
    assert filled.sdswrf.iloc[0] == 6.
    assert np.isnan(filled.sdswrf.iloc[1])


def test_missing_ratio_fallback_cannot_exceed_available_energy():
    start = pd.Timestamp("2026-12-01")
    base = pd.DataFrame(
        {"sdswrf": [300., 30.]},
        index=start + pd.to_timedelta([3, 246], unit="h"),
    )
    filled = _fill_late_solar_with_persistence(base, start, 3, 246)
    assert filled.set_index("fxx").sdswrf.loc[243] == 60.


def test_comparable_windows_conserve_energy_and_keep_native_missing():
    from preprocessing.solar_windows import three_hour_solar
    start = pd.Timestamp("2026-03-01 18:00")
    leads = [0, 3, 6, 9, 12, 15, 18, 27, 30, 240, 246, 252, 258, 264]
    native = pd.DataFrame({"solar": [np.nan, 400, 300, 60, 20, 0, 0, 200, 150,
                                     140, 180, 0, 12, np.nan]},
                          index=start + pd.to_timedelta(leads, unit="h"))
    saved = native.copy()
    result = three_hour_solar(native, start)
    pd.testing.assert_frame_equal(native, saved)
    assert len(result) == 89 and pd.isna(result.iloc[0])
    np.testing.assert_allclose(result.iloc[1:5], [400, 200, 40, 0])
    np.testing.assert_allclose(result.iloc[81:85], [240, 120, 0, 0])
    assert result.iloc[85:].isna().all()  # no shape, then no full window
    assert three_hour_solar(native.iloc[[0, 2, 4, 9, 10]], start) is None


def test_solar_band_from_members_not_percentile_shapes(tmp_path):
    import json
    import pytest
    pytest.importorskip("brc_tools.download.push_data")
    from export.to_basinwx import export_gefs_weather_members, export_gefs_weather_percentiles

    start = pd.Timestamp("2026-12-01")
    idx = start + pd.to_timedelta([0, 3, 6, 246], unit="h")
    frames = {"a": pd.DataFrame({"solar": [np.nan, 400, 200, 100]}, index=idx),
              "b": pd.DataFrame({"solar": [np.nan, 0, 400, 300]}, index=idx)}
    frames["a"].attrs["solar_estimated_hours"] = [243, 246]
    path = export_gefs_weather_percentiles(frames, start, str(tmp_path))
    with open(path) as stream:
        doc = json.load(stream)
    assert doc["weather_percentiles"]["solar"]["p50"][-1] == 200
    assert doc["solar_3h"]["p50"][-2:] == [100, 300]
    assert doc["solar_3h"]["fallback_window_ends_h"] == [246]
    members = export_gefs_weather_members(frames, start, str(tmp_path))
    with open(members[0]) as stream:
        assert json.load(stream)["solar_3h"]["values"][-2:] == [200, 0]
