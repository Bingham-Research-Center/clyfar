"""Daily cells retain equal widths even for a short or partly missing run."""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from viz.possibility_funcs import plot_dailymax_heatmap


@pytest.mark.parametrize("length", [1, 11, 15, 17])
def test_daily_extent_and_missing_cell(length, monkeypatch):
    monkeypatch.setattr(plt, "show", lambda: None)
    frame = pd.DataFrame(.5, index=pd.date_range("2026-12-17", periods=length),
                         columns=["background", "moderate", "elevated", "extreme"])
    frame.iloc[-1] = np.nan
    fig, ax = plot_dailymax_heatmap(frame)
    try:
        fig.canvas.draw()
        assert ax.get_xlim() == (-.5, length - .5)
        assert ax.get_ylim() == (-.5, 3.5)
        for mesh in ax.collections:
            np.testing.assert_allclose(mesh.get_coordinates()[0, :, 0], np.arange(length + 1) - .5)
        assert ax.patches[-1].get_x() == length - 1.5
    finally:
        plt.close(fig)


def test_local_weather_center_resists_an_outlier_and_keeps_reporting_times():
    from viz.plotting import add_member_percentiles

    idx = pd.date_range("2026-12-17", periods=2)
    frames = {i: pd.DataFrame({"wind": row}, index=idx)
              for i, row in enumerate([[1, 3], [2, 1], [50, 5]])}
    frames[2] = frames[2].iloc[:1]
    fig, ax = plt.subplots()
    try:
        add_member_percentiles(ax, frames, "wind")
        np.testing.assert_allclose(ax.lines[0].get_ydata(), [2., 2.])
    finally:
        plt.close(fig)
