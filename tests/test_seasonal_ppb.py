import json
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from fis.identity import CONTROL, producer_identity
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
    with pytest.raises(ValueError):
        producer_identity(CONTROL, datetime(2028,3,1), table)
