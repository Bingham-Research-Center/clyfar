import numpy as np
import pandas as pd

from run_gefs_clyfar import apply_ozone_persistence


def _df():
    return pd.DataFrame({'ozone_50pc': [30.0, 70.0, np.nan, 30.0], 'snow': [1, 2, 3, 4]})


def test_off_by_default_unchanged():
    df = _df()
    out = apply_ozone_persistence(df.copy(), 1.0)
    pd.testing.assert_frame_equal(out, df)


def test_smoothing_damps_jump_and_keeps_nan():
    out = apply_ozone_persistence(_df(), 0.5)
    assert out['ozone_50pc'].iloc[0] == 30.0
    assert 30.0 < out['ozone_50pc'].iloc[1] < 70.0
    assert np.isnan(out['ozone_50pc'].iloc[2])
    assert list(out['snow']) == [1, 2, 3, 4]
