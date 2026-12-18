"""BasinWx draws the five GEFS weather charts (P20) and the ozone heatmaps (P39) from JSON."""

from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip("brc_tools.download.push_data")
from export import to_basinwx


def test_upload_excludes_the_five_weather_pngs_and_the_heatmaps(tmp_path, monkeypatch):
    init = datetime(2026, 12, 5, 12)
    stamp = "20261205-1200"
    dated_dir = "20261205_1200Z"
    weather_files = [
        tmp_path / subdir / f"meteogram_UB-repr_{variable}_{stamp}_GEFS.png"
        for variable, subdir in (
            ("temp", "meteograms"), ("snow", "."), ("wind", dated_dir),
            ("solar", "optim_pessim"), ("mslp", "heatmap"),
        )
    ]
    ozone_member = tmp_path / "optim_pessim" / f"meteogram_UB-pc_ozone_{stamp}_clyfar003.png"
    ozone_gefs = tmp_path / "meteograms" / f"meteogram_UB-repr_ozone_{stamp}_GEFS.png"
    heatmap = tmp_path / "heatmap" / f"heatmap_UB-dailymax_ozone_{stamp}_clyfar003.png"
    old_heatmap = tmp_path / "heatmap" / "heatmap_UB-dailymax_ozone_20261205-0600_clyfar003.png"
    for path in [*weather_files, ozone_member, ozone_gefs, heatmap, old_heatmap]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    hosts = ["https://primary.invalid", "https://mirror.invalid"]
    monkeypatch.setenv("BASINWX_API_URLS", ",".join(hosts))
    monkeypatch.setenv("DATA_UPLOAD_API_KEY", "test-key")
    send = Mock(return_value=True)
    monkeypatch.setattr(to_basinwx, "_upload_single_png", send)

    found = to_basinwx.export_figures_to_basinwx(str(tmp_path), init, upload=True)

    assert {Path(path) for path in found["meteograms"]} == {ozone_member, ozone_gefs}
    assert found["heatmaps"] == []
    assert sorted((args[2], Path(args[0])) for args, _ in send.call_args_list) == sorted(
        (f"{host}/api/upload/images", path)
        for host in hosts for path in (ozone_member, ozone_gefs)
    )
    assert all(path.is_file() for path in [*weather_files, heatmap, old_heatmap])
