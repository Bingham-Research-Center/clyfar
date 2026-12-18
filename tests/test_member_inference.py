import pandas as pd
import pytest


def test_member_boundary_prevents_scikit_fuzzy_cache_flush(monkeypatch):
    import run_gefs_clyfar as driver

    # Reproduce the final calculation before the library clears term values.
    model = driver.Clyfar()
    monkeypatch.setattr(driver, "clyfar", model)
    model.simulation._run = model.simulation._flush_after_run - 1
    times = pd.date_range("2026-12-01", periods=2, freq="3h")
    inputs = {"snow": 0., "solar": 300., "mslp": 1018., "wind": 1., "temp": -10.}
    cache = {
        var: {"p01": pd.DataFrame({driver.L.string_dict[var]["array_name"]: value}, index=times)}
        for var, value in inputs.items()
    }
    output = driver.run_singlemember_inference(times[0], "p01", [10, 50, 90], cache)
    assert output.iloc[1].background == 1.
    assert output.iloc[1].ozone_50pc == 35.


def test_ozone_persistence_default_blend(monkeypatch):
    import run_gefs_clyfar as driver

    model = driver.Clyfar()
    monkeypatch.setattr(driver, "clyfar", model)
    monkeypatch.delenv("CLYFAR_OZONE_PERSISTENCE_ALPHA", raising=False)

    times = pd.date_range("2026-12-24 00:00", periods=4, freq="3h")
    cache = {
        var: {"p01": pd.DataFrame({driver.L.string_dict[var]["array_name"]: 0.0}, index=times)}
        for var in ["snow", "solar", "mslp", "wind", "temp"]
    }

    series = [
        ({10: 30.0, 50: 35.0, 90: 40.0}, {"background": 1.0, "moderate": 0.0, "elevated": 0.0, "extreme": 0.0}),
        ({10: 60.0, 50: 70.0, 90: 80.0}, {"background": 0.0, "moderate": 0.0, "elevated": 1.0, "extreme": 0.0}),
        ({10: 20.0, 50: 25.0, 90: 30.0}, {"background": 1.0, "moderate": 0.0, "elevated": 0.0, "extreme": 0.0}),
    ]

    call = {"i": 0}

    def fake_compute_ozone(snow_val, mslp_val, wind_val, solar_val, percentiles):
        pc, poss = series[call["i"]]
        call["i"] += 1
        poss_df = pd.DataFrame.from_dict({"possibility": poss})
        return pc, poss_df

    monkeypatch.setattr(model, "compute_ozone", fake_compute_ozone)
    output = driver.run_singlemember_inference(times[0], "p01", [10, 50, 90], cache)

    # First computed row is unchanged (no prior ozone state).
    assert output.iloc[1].ozone_50pc == pytest.approx(35.0)
    # Default alpha=0.75 gives 0.75*70 + 0.25*35 = 61.25
    assert output.iloc[2].ozone_50pc == pytest.approx(61.25)
    # Next step blends with previous smoothed value: 0.75*25 + 0.25*61.25 = 34.0625
    assert output.iloc[3].ozone_50pc == pytest.approx(34.0625)
    assert output.iloc[2].elevated == pytest.approx(0.75)
    assert output.iloc[3].background == pytest.approx(0.75)


def test_ozone_persistence_alpha_one_disables_memory(monkeypatch):
    import run_gefs_clyfar as driver

    model = driver.Clyfar()
    monkeypatch.setattr(driver, "clyfar", model)
    monkeypatch.setenv("CLYFAR_OZONE_PERSISTENCE_ALPHA", "1.0")

    times = pd.date_range("2026-12-24 00:00", periods=3, freq="3h")
    cache = {
        var: {"p01": pd.DataFrame({driver.L.string_dict[var]["array_name"]: 0.0}, index=times)}
        for var in ["snow", "solar", "mslp", "wind", "temp"]
    }

    def fake_compute_ozone(snow_val, mslp_val, wind_val, solar_val, percentiles):
        return ({10: 30.0, 50: 70.0, 90: 90.0},
                pd.DataFrame.from_dict({"possibility": {
                    "background": 0.0, "moderate": 1.0, "elevated": 0.0, "extreme": 0.0
                }}))

    monkeypatch.setattr(model, "compute_ozone", fake_compute_ozone)
    output = driver.run_singlemember_inference(times[0], "p01", [10, 50, 90], cache)
    assert output.iloc[1].ozone_50pc == pytest.approx(70.0)
    assert output.iloc[2].ozone_50pc == pytest.approx(70.0)
