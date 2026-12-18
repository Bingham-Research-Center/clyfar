import numpy as np
import pandas as pd
import pytest
import requests

from preprocessing import snow_initialization as snow
from utils.lookups import snow_stids

INIT = pd.Timestamp("2026-12-17 18:00")


def station(i, values, hours):
    times = [(INIT + pd.Timedelta(hours=h)).isoformat() + "Z" for h in hours]
    return {"STID": snow_stids[i], "OBSERVATIONS": {
        "date_time": times, "snow_depth_set_1": values,
    }}


def payload(*rows):
    return {"UNITS": {"snow_depth": "Millimeters"}, "STATION": list(rows)}


def test_three_distinct_recent_reports_required_even_for_zero():
    data = payload(
        station(0, [0., 0.], [-2, -1]), station(0, [0.], [-2]),
        station(1, [0.], [0]), station(2, [1., None, -1., np.inf, 4.], [-24, -8, -7, -6, 1]),
    )
    result = snow.snow_anchor(data, INIT)
    assert len(result["reports"]) == 2
    assert result["depth_mm"] is None
    data["STATION"].append(station(2, [0.], [-23]))
    assert snow.snow_anchor(data, INIT)["depth_mm"] == 0.
    data["UNITS"]["snow_depth"] = "Inches"
    assert snow.snow_anchor(data, INIT)["depth_mm"] is None


def test_latest_reports_use_gefs_spatial_statistic_in_mm():
    data = payload(
        station(0, [30., 999., 250.], [-1, -3, 1]),
        station(1, [10.], [0]), station(2, [20.], [-8]),
    )
    assert snow.snow_anchor(data, INIT)["depth_mm"] == 27.5


def test_melt_stops_at_zero_then_new_snow_accumulates():
    raw = [152.4, 120., np.nan, 80., 90., 0., 5.]
    actual = snow.adjust_snow_mm(raw, 0.)
    np.testing.assert_allclose(actual, [0., 0., np.nan, 0., 10., 0., 5.])


def test_one_request_at_init_and_shared_offset_in_both_directions(monkeypatch):
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return payload(*(station(i, [50.], [-2]) for i in range(3)))

    def receive(url, params, timeout):
        calls.append(params)
        assert timeout and params["qc_remove_data"] == "on"
        return Response()

    monkeypatch.setenv("SYNOPTIC_API_TOKEN", "test")
    monkeypatch.setattr(requests, "get", receive)
    times = pd.date_range(INIT, periods=3, freq="3h")
    frames = {
        "p01": pd.DataFrame({"sde": [20., 0., 60.]}, index=times),
        "p02": pd.DataFrame({"sde": [90., 30., 60.]}, index=times),
    }
    result = snow.initialize_snow_members(frames, INIT)
    assert result["status"] == "observed"
    assert len(calls) == 1
    assert calls[0]["start"] == "202612161800"
    assert calls[0]["end"] == "202612171800"
    assert frames["p01"].sde.tolist() == [50., 30., 90.]
    assert frames["p02"].sde.tolist() == [50., 0., 30.]
    assert frames["p01"].sde_raw_mm.tolist() == [20., 0., 60.]


def test_unavailable_reports_keep_gefs_and_omit_request_details(monkeypatch):
    def unavailable(*args, **kwargs):
        raise requests.Timeout("token=never-log-this")

    monkeypatch.setenv("SYNOPTIC_API_TOKEN", "test")
    monkeypatch.setattr(requests, "get", unavailable)
    frame = pd.DataFrame({"sde": [100., 140.]}, index=[INIT, INIT + pd.Timedelta(hours=3)])
    original = frame.copy()
    result = snow.initialize_snow_members({"p01": frame}, INIT)
    assert result == {"status": "unavailable", "depth_mm": None, "error": "Timeout"}
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize("first", [np.nan, -10.])
def test_missing_start_is_never_treated_as_bare_ground(first):
    frames = {"c00": pd.DataFrame({"sde": [first]}, index=[INIT])}
    assert snow.initialize_snow_members(frames, INIT)["status"] == "invalid_gefs_start"


def test_gefs_metres_converted_before_offset(monkeypatch):
    import xarray as xr
    from preprocessing import representative_nwp_values as nwp

    times = pd.date_range(INIT, periods=3, freq="3h")
    field = xr.Dataset({"sde": ("time", [0.1524, 0.12, 0.17])}, coords={"time": times})
    monkeypatch.setattr(nwp, "process_nwp_timeseries", lambda *a, **k: field)
    monkeypatch.setattr(snow, "fetch_snow_anchor", lambda init: {"depth_mm": 0.})
    result = nwp.do_nwpval_snow(INIT, 0, 6, {}, 3, initialise_with_obs=True)
    np.testing.assert_allclose(result.sde, [0., 0., 50.])
    raw = nwp.do_nwpval_snow(INIT, 0, 6, {}, 3)
    np.testing.assert_allclose(raw.sde, [152.4, 120., 170.])


def test_late_first_valid_time_does_not_anchor_at_wrong_lead(monkeypatch):
    monkeypatch.setattr(snow, "fetch_snow_anchor", lambda init: pytest.fail("unexpected request"))
    frame = pd.DataFrame({"sde": [50.]}, index=[INIT + pd.Timedelta(hours=3)])
    assert snow.initialize_snow_members({"p01": frame}, INIT)["status"] == "invalid_gefs_start"
    assert "sde_raw_mm" not in frame


@pytest.mark.parametrize("observed", [None, 10., 110.])
def test_grid_transition_uses_coarse_changes_with_or_without_stations(monkeypatch, observed):
    monkeypatch.setattr(snow, "fetch_snow_anchor",
                        lambda init: {"status": "test", "depth_mm": observed})
    index = INIT + pd.to_timedelta([0, 240, 246, 252, 258], unit="h")
    raw = [50., 50., 70., 0., 10.]
    frame = pd.DataFrame({"sde": raw}, index=index)
    frame.attrs["coarse_snow_240_mm"] = 90.
    info = snow.initialize_snow_members({"p01": frame}, INIT)
    start = 50. if observed is None else observed
    expected = [start, start, max(0., start-20.), max(0., start-90.), max(0., start-90.)+10.]
    assert frame.sde.tolist() == expected
    assert frame.sde_raw_mm.tolist() == raw
    assert info["grid_transition"] == {"corrected": 1, "fallback": []}


@pytest.mark.parametrize("coarse", [None, np.nan, -1.])
def test_invalid_overlap_keeps_original_transition_and_records_member(coarse):
    index = INIT + pd.to_timedelta([0, 240, 246], unit="h")
    frame = pd.DataFrame({"sde": [15., 30., 60.]}, index=index)
    frame.attrs["coarse_snow_240_mm"] = coarse
    info = snow.initialize_snow_members({"c00": frame}, INIT, use_observations=False)
    assert info["grid_transition"] == {"corrected": 0, "fallback": ["c00"]}
    assert frame.sde.tolist() == [15., 30., 60.]


def test_snow_retains_only_fine_f240_and_carries_coarse_reference(monkeypatch):
    import xarray as xr
    from preprocessing import representative_nwp_values as nwp

    def grids(*args, **kwargs):
        assert not kwargs["skip_first_0p5"]

        def field(hours, depths):
            return xr.Dataset(
                {"sde": (("time", "latitude", "longitude"), np.array(depths)[:, None, None])},
                coords={"time": INIT + pd.to_timedelta(hours, unit="h"),
                        "latitude": [40.], "longitude": [-110.]},
            )
        return field([0, 240], [.05, .08]), field([240, 246], [.12, .10])

    monkeypatch.setattr(nwp, "get_grid_timeseries", grids)
    masks = {res: np.array([[True]]) for res in ("0p25", "0p5")}
    data = nwp.do_nwpval_snow(INIT, 0, 246, masks, 3)
    assert data.indexes["time"].is_unique
    np.testing.assert_allclose(data.sde, [50., 80., 100.])
    assert data.attrs["coarse_snow_240_mm"] == 120.
