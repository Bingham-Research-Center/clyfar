"""Exercise memory on unnormalised v0p9 activations, before daily reduction."""

import numpy as np
import pandas as pd
import pytest

from fis.ozone_memory import CATEGORIES, advance, apply_ozone_memory
from fis.v0p9 import Clyfar
from utils.utils import compute_local_daily_max

PC = [10, 50, 90]
OZONE = [f"ozone_{p}pc" for p in PC]
BACKGROUND = [1., 0., 0., 0.]
MODERATE = [0., 1., 0., 0.]


@pytest.fixture(scope="module")
def model():
    return Clyfar()


def member(model, rows, solar=500., freq="3h"):
    index = pd.date_range("2026-12-24 21:00", periods=len(rows), freq=freq)
    frame = pd.DataFrame(rows, columns=CATEGORIES, index=index, dtype=float)
    frame["solar"] = solar
    frame["snow"] = 100.
    frame[OZONE] = np.nan
    for t, row in frame.iterrows():
        a = row[list(CATEGORIES)]
        if a.notna().all() and a.any():
            frame.loc[t, OZONE] = percentiles(model, a)
    return frame


def percentiles(model, activations):
    # Reconstruct using the same path as compute_ozone, independently of memory.
    poss = activations.to_frame(name="possibility")
    pieces = model.clipped_mfs_from_dict("ozone", poss)
    result = model.defuzzify_percentiles(model.ozone.universe, np.maximum.reduce(pieces), PC)
    return [result[p] for p in PC]


def test_memory_changes_activations_then_derives_ppb_once(model):
    raw = member(model, [BACKGROUND, MODERATE, MODERATE, BACKGROUND])
    saved = raw.copy()
    result = apply_ozone_memory(raw, model, PC)
    pd.testing.assert_frame_equal(raw, saved)
    pd.testing.assert_frame_equal(result[["solar", "snow"]], raw[["solar", "snow"]])
    pd.testing.assert_series_equal(result.iloc[0], raw.iloc[0])
    np.testing.assert_allclose(result.background, [1., .5, .25, 1.])
    np.testing.assert_allclose(result.moderate, [0., .5, .75, 0.])
    assert result.ozone_50pc.iloc[2] == 52.  # Blending the ppb instead would give 50.
    pd.testing.assert_series_equal(result.iloc[-1], raw.iloc[-1])
    for _, row in result.iterrows():
        assert row[OZONE].tolist() == percentiles(model, row[list(CATEGORIES)])
    daily = compute_local_daily_max(result)
    assert daily.moderate.max() == .75
    assert daily.ozone_50pc.max() == 52.


def test_cadence_and_darkness(model):
    bright = member(model, [BACKGROUND, MODERATE, MODERATE])
    three = apply_ozone_memory(bright, model, PC)
    six = apply_ozone_memory(bright.iloc[[0, 2]], model, PC)
    pd.testing.assert_series_equal(three.iloc[-1], six.iloc[-1])
    dark = apply_ozone_memory(bright.assign(solar=0.), model, PC)
    assert dark.moderate.iloc[1] == pytest.approx(1 - 2 ** (-3 / 24))
    dim = apply_ozone_memory(bright.assign(solar=250.), model, PC)
    assert 0 < dark.moderate.iloc[1] < dim.moderate.iloc[1] < three.moderate.iloc[1]


def test_clearing_and_partial_support_do_not_create_a_probability_vector():
    previous = np.array([.1, .75, .65, .3])
    current = np.array([.6, .5, .2, 0.])
    np.testing.assert_array_equal(advance(previous, current, 3., 0.), current)
    mixed = advance(np.array(BACKGROUND), np.array([.4, .6, .4, 0.]), 3., 500.)
    np.testing.assert_allclose(mixed, [.7, .3, .2, 0.])
    assert mixed.sum() != pytest.approx(1.)


def test_missing_or_unsupported_rows_cannot_invent_ozone_or_seed_another_member(model):
    raw = member(model, [[np.nan]*4, BACKGROUND, MODERATE, [0.]*4, BACKGROUND])
    result = apply_ozone_memory(raw, model, PC)
    pd.testing.assert_frame_equal(result.iloc[[0, 1, 3, 4]], raw.iloc[[0, 1, 3, 4]])
    assert result.ozone_50pc.isna().tolist() == [True, False, False, True, False]
    other = member(model, [MODERATE, BACKGROUND])
    pd.testing.assert_frame_equal(apply_ozone_memory(other, model, PC), other)
    pd.testing.assert_frame_equal(apply_ozone_memory(raw.iloc[:3], model, PC), result.iloc[:3])


def test_reject_ambiguous_valid_times(model):
    raw = member(model, [BACKGROUND, MODERATE])
    with pytest.raises(ValueError, match="increasing"):
        apply_ozone_memory(raw.iloc[::-1], model, PC)
    with pytest.raises(ValueError, match="increasing"):
        apply_ozone_memory(raw.iloc[[0, 0]], model, PC)


def test_no_carry_of_elevated_support_as_light_and_wind_change(model):
    # Dec 18 06Z, member 12, 14/17/20 MST on Dec 24 (rounded inputs).
    rows = []
    for snow, mslp, wind, solar in [(105., 1027.21, 4.16, 473.59),
                                    (100., 1028.56, 2.88, 340.16),
                                    (100., 1031.31, 2.05, 0.)]:
        _, poss = model.compute_ozone(snow, mslp, wind, solar, PC)
        rows.append(poss.possibility.to_list())
    raw = member(model, rows, solar=[473.59, 340.16, 0.])
    result = apply_ozone_memory(raw, model, PC)
    assert raw.ozone_50pc.tolist() == [35., 53., 55.]
    assert result.ozone_50pc.tolist() == [35., 40., 39.]
    assert result.elevated.iloc[1] == pytest.approx(.14, abs=.002)
    assert result.elevated.iloc[2] == 0
    assert result.extreme.eq(0).all()


def test_zero_support_resets_memory_without_filling_gap(model):
    raw = member(model, [BACKGROUND, [0.]*4, MODERATE])
    pd.testing.assert_frame_equal(apply_ozone_memory(raw, model, PC), raw)


@pytest.mark.parametrize("light,hours,limit", [(0, 3, 0), (50, 3, 0), (150, 3, 2),
                                              (500, 3, 7), (500, 6, 15)])
def test_growth_ceiling_preserves_consistent_curves(model, light, hours, limit):
    raw = member(model, [[.01, 0, 0, 0], [0, 0, 0, 1], BACKGROUND],
                 solar=light, freq=f"{hours}h")
    raw.index = pd.date_range(end="2026-12-24 18:00", periods=3, freq=f"{hours}h")
    out = apply_ozone_memory(raw, model, PC, bounded=True)
    assert out.ozone_50pc.iloc[1] == 35 + limit
    assert out.ozone_50pc.iloc[-1] == 35
    for _, row in out.iterrows():
        assert row[OZONE].tolist() == percentiles(model, row[list(CATEGORIES)])
    pd.testing.assert_series_equal(raw.solar, out.solar)


def test_growth_uses_second_half_light_and_keeps_unsupported_gaps(model):
    raw = member(model, [BACKGROUND, MODERATE, [0]*4, MODERATE, MODERATE],
                 solar=[500, 250, 0, 0, 500])
    bounded = apply_ozone_memory(raw, model, PC, bounded=True)
    assert bounded.ozone_50pc.iloc[1] == 35
    assert bounded.iloc[2][OZONE].isna().all()
    assert bounded.ozone_50pc.iloc[3] == 35
    assert 35 < bounded.ozone_50pc.iloc[4] <= 42
    assert apply_ozone_memory(raw, model, PC).ozone_50pc.iloc[3] == 55
    other = raw.iloc[[3]]
    pd.testing.assert_frame_equal(apply_ozone_memory(other, model, PC, bounded=True), other)


def test_low_start_fades_with_light_and_high_start_allows_clearance(model):
    raw = member(model, [[np.nan]*4, BACKGROUND, [0.]*4, MODERATE, BACKGROUND],
                 solar=[np.nan, 0., 0., 250., 0.])
    trial = apply_ozone_memory(raw, model, PC, bounded=True, start_ppb=22.)
    assert trial.ozone_50pc.iloc[[0, 2]].isna().all()
    assert trial.ozone_50pc.iloc[1] == 22.
    assert trial.ozone_offset_ppb.iloc[1] == -13.
    assert trial.ozone_50pc.iloc[3] == 29.5
    assert trial.ozone_50pc.iloc[4] == 29.5
    high = apply_ozone_memory(raw, model, PC, bounded=True, start_ppb=66.)
    assert high.ozone_50pc.iloc[1] == 35.
    assert high.ozone_offset_ppb.iloc[1] == 0.
