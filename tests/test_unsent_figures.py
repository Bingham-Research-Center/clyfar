"""The five GEFS weather meteograms are written but no longer uploaded (website P20).

The website has drawn those charts itself from ``forecast_gefs_weather_*`` since 2.1.0
and reads no PNG. Everything else `export_figures_to_basinwx` sweeps still goes.
"""

from datetime import datetime
from pathlib import Path

import pytest

# to_basinwx pulls in pandas/numpy/brc_tools; skip cleanly where they are absent.
to_basinwx = pytest.importorskip(
    "export.to_basinwx",
    reason="requires the full clyfar runtime (pandas, numpy, brc_tools)",
)

INIT = datetime(2026, 12, 5, 12)
STAMP = "20261205-1200"
GEFS_WEATHER = [f"meteogram_UB-repr_{v}_{STAMP}_GEFS.png" for v in ("snow", "mslp", "wind", "solar", "temp")]


def _touch(root: Path, subdir: str, name: str) -> None:
    (root / subdir).mkdir(parents=True, exist_ok=True)
    (root / subdir / name).write_bytes(b"png")


def test_gefs_weather_meteograms_are_not_collected(tmp_path):
    for name in GEFS_WEATHER:
        _touch(tmp_path, "meteograms", name)
    _touch(tmp_path, "optim_pessim", f"meteogram_UB-pc_ozone_{STAMP}_clyfar003.png")
    _touch(tmp_path, "heatmap", f"heatmap_UB-dailymax_ozone_{STAMP}_clyfar003.png")

    found = to_basinwx.export_figures_to_basinwx(str(tmp_path), INIT, upload=False)

    assert [Path(p).name for p in found["meteograms"]] == [f"meteogram_UB-pc_ozone_{STAMP}_clyfar003.png"]
    assert [Path(p).name for p in found["heatmaps"]] == [f"heatmap_UB-dailymax_ozone_{STAMP}_clyfar003.png"]


def test_the_rule_names_only_the_gefs_weather_meteograms():
    assert all(to_basinwx._is_unsent_figure(name) for name in GEFS_WEATHER)
    assert not to_basinwx._is_unsent_figure(f"meteogram_UB-pc_ozone_{STAMP}_clyfar003.png")
    assert not to_basinwx._is_unsent_figure(f"heatmap_UB-poss_ozone_{STAMP}_clyfar003.png")
