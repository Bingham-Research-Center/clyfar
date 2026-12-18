import json
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from scripts.background_pilot import project, upload_dev
from fis.seasonal import BackgroundTable, ppb_projection
from fis.v0p9 import Clyfar


@pytest.fixture(scope="module")
def fis():
    return Clyfar()


@pytest.mark.parametrize("center", [24.25, 35., 44.75])
def test_only_background_projection_moves(fis, center):
    activations = [[1, 0, 0, 0], [.5, .7, 0, 0], [0, 0, 1, 0], [0, 0, 0, 0]]
    original = ppb_projection(fis, activations, 35.)
    shifted = ppb_projection(fis, activations, center)
    assert abs(shifted[0, 1] - center) < .02
    np.testing.assert_allclose(shifted[2], original[2])
    assert np.all(np.diff(shifted[:3], axis=1) >= 0)
    assert np.isnan(shifted[3]).all()
    if center != 35.:
        assert not np.allclose(shifted[1], original[1])
    for row, degrees in zip(original[:3], activations[:3]):
        agg = np.max([np.minimum(curve, degree) for curve, degree in
                      zip(fis.mfs["ozone"].values(), degrees)],axis=0)
        control = fis.defuzzify_percentiles(fis.ozone.universe, agg)
        np.testing.assert_equal(np.rint(row), list(control.values()))


def test_lookup_uses_fixed_mst_and_handles_leap_day(tmp_path):
    days = {(date(2000,1,1) + timedelta(days=i)).strftime("%m-%d"):
            {"center_ppb":35., "window_days":0} for i in range(366)}
    days["02-29"] = {"center_ppb":42., "window_days":31, "days":20, "winters":3}
    path = tmp_path / "lookup.json"
    path.write_text(json.dumps({"training_cutoff":"2025-03-31","days":days}))
    table = BackgroundTable(path)
    assert table.center(datetime(2028,3,1,6)) == 42.
    assert table.center(datetime(2028,3,1,7)) == 35.


def test_projection_preserves_gaps_and_unaffected_rows(fis):
    import pandas as pd
    from types import SimpleNamespace
    rows = pd.DataFrame({"background": [1., 0., 0.], "moderate": [0., 1., 0.],
                         "elevated": 0., "extreme": 0., "ozone_10pc": [26., 46., np.nan],
                         "ozone_50pc": [35., 55., np.nan], "ozone_90pc": [44., 64., np.nan]})
    shifted = project(rows, fis, SimpleNamespace(center=lambda dt: 43.))
    assert shifted.ozone_50pc.iloc[0] == 43.
    pd.testing.assert_frame_equal(rows.iloc[1:], shifted.iloc[1:])
    pd.testing.assert_frame_equal(rows, project(rows, fis, SimpleNamespace(center=lambda dt: 35.)))


def test_pilot_refuses_operational_filename(tmp_path):
    with pytest.raises(ValueError, match="filename"):
        upload_dev(tmp_path / "forecast_exceedance_probabilities_20261217_1800Z.json")


def test_dev_only_upload_ignores_host_configuration(tmp_path, monkeypatch):
    from unittest.mock import Mock
    import requests
    path = tmp_path / "experiment_clyfar_background_20261217_1800Z.json"
    path.write_bytes(b"{}")
    monkeypatch.setenv("BASINWX_API_URLS", "https://www.basinwx.com")
    monkeypatch.setenv("DATA_UPLOAD_API_KEY", "test")
    post = Mock(return_value=Mock(status_code=200))
    get = Mock(return_value=Mock(status_code=200, content=b"{}"))
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(requests, "get", get)
    upload_dev(path)
    for call in (post, get):
        assert call.call_count == 1
        assert call.call_args.args[0].startswith("https://www.basinwx.dev/")
        assert call.call_args.kwargs["allow_redirects"] is False
