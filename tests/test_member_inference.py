import pandas as pd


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


def test_partial_retry_preserves_weather_but_skips_ozone_with_missing_light():
    import run_gefs_clyfar as driver

    times = pd.date_range("2026-12-01", periods=3, freq="3h")
    inputs = {"snow": 0., "solar": [0., float("nan"), 100.], "mslp": 1018.,
              "wind": 1., "temp": -10.}
    cache = {
        var: {"p01": pd.DataFrame({driver.L.string_dict[var]["array_name"]: value}, index=times)}
        for var, value in inputs.items()
    }
    out = driver.run_singlemember_inference(times[0], "p01", [10, 50, 90], cache)
    assert out.wind.iloc[1] == 1.
    assert out.iloc[1][["background", "moderate", "elevated", "extreme", "ozone_50pc"]].isna().all()
    assert out.ozone_50pc.iloc[2] == 35.
