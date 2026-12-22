"""Keep gaps in one member from redefining the expected forecast grid."""
import numpy as np
import pandas as pd
import pytest

from run_gefs_clyfar import check_forecast_inputs, IncompleteForecastError, L


@pytest.mark.parametrize("step", [3, 6])
def test_required_valid_times_and_final_retry(step):
    init = pd.Timestamp("2026-12-17 18:00")
    leads = list(range(0, 241, step)) + list(range(246, 385, 6))
    index = init + pd.to_timedelta(leads, unit="h")
    results = {}
    for var in ("snow", "solar", "wind", "temp", "mslp"):
        times = index[1:] if var == "solar" else index
        results[var] = {"c00": pd.DataFrame({L.string_dict[var]["array_name"]: 0.}, index=times)}

    def check(**kwargs):
        return check_forecast_inputs(results, init, ["c00"], list(results), testing=step == 6, **kwargs)

    assert check() == {}
    results["snow"]["c00"].drop(index[-1], inplace=True)
    results["mslp"]["c00"].iloc[1] = np.nan
    with pytest.raises(IncompleteForecastError):
        check()
    assert check(allow_incomplete=True) == {"snow/c00": [384], "mslp/c00": [step]}
    assert list(results["snow"]["c00"].index) == list(index)
    assert np.isnan(results["snow"]["c00"].iloc[-1].sde)
    del results["mslp"]["c00"]
    with pytest.raises(IncompleteForecastError):
        check(allow_incomplete=True)


def test_clean_checkout_uses_tracked_elevations(monkeypatch):
    from run_gefs_clyfar import initialize_geography
    from utils import geog_funcs
    monkeypatch.setattr(geog_funcs, "elevation_from_latlon", lambda *_: pytest.fail("unexpected lookup"))
    _, masks = initialize_geography({})
    assert masks["0p25"].shape == (7, 10)
    assert masks["0p5"].shape == (4, 5)


def _lost_worker(task):
    import os
    name, path = task
    if name == "lost" and not path.exists():
        path.touch()
        os._exit(7)
    if name == "completed" and path.exists():
        raise AssertionError("Completed series repeated")
    path.touch()
    return name


def test_worker_loss_retries_only_unfinished_series(tmp_path):
    from run_gefs_clyfar import collect_member_tasks
    tasks = [("completed", tmp_path / "first"), ("lost", tmp_path / "retry")]
    assert collect_member_tasks(tasks, 1, 120, process=_lost_worker, poll=.1) == ["completed", "lost"]


def test_partial_attempt_preserves_init_other_weather_and_missing_pressure():
    from run_gefs_clyfar import run_singlemember_inference

    init = pd.Timestamp("2026-12-17 18:00")
    leads = list(range(0, 241, 3)) + list(range(246, 385, 6))
    times = init + pd.to_timedelta(leads, unit="h")
    values = dict(snow=0., wind=1., mslp=1018., solar=100., temp=-10.)
    data = {var: {"c00": pd.DataFrame({L.string_dict[var]["array_name"]: value,
                                      "fxx": leads}, index=times)}
            for var, value in values.items()}
    data["snow"]["c00"].attrs["coarse_snow_240_mm"] = 12.
    data["snow"]["c00"].drop(times[[0, 2, -1]], inplace=True)
    data["mslp"]["c00"].drop(times[3], inplace=True)
    gaps = check_forecast_inputs(data, init, ["c00"], list(values), allow_incomplete=True)
    assert gaps == {"snow/c00": [0, 6, 384], "mslp/c00": [9]}
    assert data["snow"]["c00"].attrs["coarse_snow_240_mm"] == 12.
    assert list(data["snow"]["c00"].fxx) == leads
    result = run_singlemember_inference(init, "c00", [10, 50, 90], data)
    assert list(result.index) == list(times)
    assert result.iloc[[0, 2, 3, -1]].ozone_50pc.isna().all()
    assert result.iloc[1].ozone_50pc == 35.
    assert result.iloc[[2, 3, -1]].temp.eq(-10.).all()
    assert np.isnan(result.iloc[3].mslp)
