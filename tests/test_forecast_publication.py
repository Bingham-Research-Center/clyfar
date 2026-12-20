"""Check export identity and primary delivery without contacting BasinWx."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("brc_tools.download.push_data")
from export import to_basinwx
from scripts import push_clyfar_products as push

INIT = datetime(2026, 12, 6, 6)
STAMP = "20261206_0600Z"


def write_member(folder, init, member="clyfar001"):
    (folder / "dailymax").mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame({"solar": [100.]}, index=pd.DatetimeIndex([init]))
    df.to_parquet(folder / f"{member}_df.parquet")
    df.to_parquet(folder / "dailymax" / f"{member}_dailymax.parquet")


@pytest.fixture
def publication(tmp_path, monkeypatch):
    args = SimpleNamespace(data_root=tmp_path, export_dir=tmp_path / "exports",
                           upload=True, require_ensemble=False)
    export = Mock(return_value={})
    monkeypatch.setattr(to_basinwx, "export_all_products", export)
    return args, export


def test_republish_uses_dated_archive_when_latest_has_advanced(publication):
    args, export = publication
    write_member(args.data_root, datetime(2026, 12, 6, 12))
    write_member(args.data_root / f"{STAMP}_run" / "parquets", INIT)

    push.push_forecasts(args, INIT)
    for field in ("dailymax_df_dict", "clyfar_df_dict"):
        assert export.call_args.kwargs[field]["clyfar001"].index[0] == INIT


def test_legacy_root_accepts_matching_init_only(publication):
    args, export = publication
    write_member(args.data_root, INIT)
    assert push.push_forecasts(args, datetime(2026, 12, 6, 12)) is None
    export.assert_not_called()
    push.push_forecasts(args, INIT)
    export.assert_called_once()


def test_incomplete_archive_cannot_borrow_latest_tables(publication):
    args, export = publication
    write_member(args.data_root, INIT)
    (args.data_root / f"{STAMP}_run" / "parquets").mkdir(parents=True)
    assert push.push_forecasts(args, INIT) is None
    export.assert_not_called()


def test_scheduled_export_requires_all_native_and_daily_tables(publication):
    args, export = publication
    args.require_ensemble = True
    write_member(args.data_root, INIT)
    write_member(args.data_root / f"{STAMP}_run" / "parquets", INIT)
    assert push.push_forecasts(args, INIT) is None
    export.assert_not_called()


def test_primary_shortfall_is_an_export_error(tmp_path, monkeypatch):
    times = pd.date_range(INIT, periods=15, freq="D")
    df = pd.DataFrame({"background": 1., "moderate": 0., "elevated": 0., "extreme": 0.,
                       "ozone_10pc": 30., "ozone_50pc": 35., "ozone_90pc": 40.}, index=times)
    monkeypatch.setattr(to_basinwx, "_parallel_upload_jsons", Mock(return_value=3))
    with pytest.raises(RuntimeError, match="3/4"):
        to_basinwx.export_all_products({"clyfar001": df}, INIT, str(tmp_path), upload=True)


def test_archive_is_written_from_this_runs_frames(tmp_path):
    from run_gefs_clyfar import archive_clyfar_parquets_to_run

    write_member(tmp_path, datetime(2026, 12, 6, 12))
    frame = pd.DataFrame({"solar": [245.]}, index=pd.DatetimeIndex([INIT]))
    daily = pd.DataFrame({"solar": [245.]}, index=pd.DatetimeIndex(["2026-12-05"]))
    archive_clyfar_parquets_to_run(str(tmp_path), INIT, {"clyfar001": frame},
                                   {"clyfar001": daily})

    archive = tmp_path / f"{STAMP}_run" / "parquets"
    for name, expected in [("clyfar001_df.parquet", frame),
                           ("dailymax/clyfar001_dailymax.parquet", daily)]:
        pd.testing.assert_frame_equal(pd.read_parquet(archive / name), expected)
        assert (archive / name).read_bytes() == (tmp_path / name).read_bytes()


@pytest.mark.parametrize("only", ["images", "llm_outlooks"])
def test_retry_only_collects_the_requested_current_files(tmp_path, only):
    case = tmp_path / f"CASE_{STAMP}" / "llm_text"
    case.mkdir(parents=True)
    outlook = case / f"LLM-OUTLOOK-{STAMP}.pdf"
    old = case / "LLM-OUTLOOK-20261206_0000Z.pdf"
    image = tmp_path / "meteogram_UB-pc_ozone_20261206-0600_clyfar001.png"
    for file in [outlook, old, image]:
        file.touch()
    args = SimpleNamespace(fig_root=str(tmp_path), json_tests_root=str(tmp_path), upload=False)
    result = push.push_figures(args, INIT, only == "images", only == "llm_outlooks")
    assert result["outlooks"] == ([str(outlook)] if only == "llm_outlooks" else [])
    assert result["meteograms"] == ([str(image)] if only == "images" else [])


@pytest.mark.parametrize("damage", ["missing_solar", "stale_daily", "duplicate_hours", None])
def test_scheduled_archive_contract(publication, monkeypatch, damage):
    from utils.utils import compute_local_daily_max

    args, export = publication
    args.require_ensemble = True
    daily_dir = args.data_root / f"{STAMP}_run" / "parquets" / "dailymax"
    daily_dir.mkdir(parents=True)
    times = pd.date_range(INIT, periods=9, freq="3h")
    fields = [*to_basinwx.WEATHER_VARIABLES, *to_basinwx.OZONE_CATEGORIES,
              "ozone_10pc", "ozone_50pc", "ozone_90pc"]
    df = pd.DataFrame(0., index=times, columns=fields)
    df.loc[times[0]] = float("nan")  # f000 lacks solar and ozone
    df.loc[times[4], "solar"] = float("nan")  # permitted final-retry gap
    maxima = compute_local_daily_max(df)
    full = {f"clyfar{i:03d}": df for i in range(31)}
    daily = dict.fromkeys(full, maxima)
    if damage == "missing_solar":
        full["clyfar019"] = df.drop(columns="solar")
    elif damage == "stale_daily":
        daily["clyfar007"] = maxima.assign(ozone_50pc=60.)
    elif damage == "duplicate_hours":
        full["clyfar000"] = pd.concat([df.iloc[:1], df])
    monkeypatch.setattr(push, "_load_member_tables", Mock(side_effect=[daily, full]))

    result = push.push_forecasts(args, INIT)
    if damage:
        assert result is None
        export.assert_not_called()
    else:
        export.assert_called_once()


@pytest.mark.parametrize("failed", ["primary", "mirror"])
def test_image_upload_reports_primary_failure_and_attempts_both_hosts(tmp_path, monkeypatch, failed):
    (tmp_path / "meteogram_UB-pc_ozone_20261206-0600_clyfar001.png").touch()
    monkeypatch.setenv("BASINWX_API_URLS", "https://primary.invalid,https://mirror.invalid")
    monkeypatch.setenv("DATA_UPLOAD_API_KEY", "test-key")
    send = Mock(side_effect=lambda path, session, url, headers: failed not in url)
    monkeypatch.setattr(to_basinwx, "_upload_single_png", send)
    if failed == "primary":
        with pytest.raises(RuntimeError, match="PNG"):
            to_basinwx.export_figures_to_basinwx(str(tmp_path), INIT)
    else:
        to_basinwx.export_figures_to_basinwx(str(tmp_path), INIT)
    assert send.call_count == 2


def test_outlook_retry_reports_partial_upload(tmp_path, monkeypatch):
    case = tmp_path / f"CASE_{STAMP}" / "llm_text"
    case.mkdir(parents=True)
    for ext in ("md", "pdf"):
        (case / f"LLM-OUTLOOK-{STAMP}.{ext}").touch()
    send = Mock(side_effect=[True, False])
    monkeypatch.setattr(to_basinwx, "upload_outlook_to_basinwx", send)
    with pytest.raises(RuntimeError, match="1/2 outlook"):
        to_basinwx.export_figures_to_basinwx(str(tmp_path), INIT, json_tests_root=str(tmp_path))
    assert send.call_count == 2


def test_two_member_case_contract(tmp_path):
    """Generate the minimal reference CASE from current serializers."""
    import json
    from scripts.sync_case_from_local import gather_matches

    dates = pd.date_range(INIT.date(), periods=3)
    member = pd.DataFrame(dict(background=[1., 1., np.nan], moderate=0.,
                               elevated=0., extreme=0., ozone_10pc=25.,
                               ozone_50pc=35., ozone_90pc=45.), index=dates)
    member.iloc[-1] = np.nan
    weather = pd.DataFrame(0., columns=list(to_basinwx.WEATHER_VARIABLES),
                           index=pd.date_range(INIT, periods=5, freq="3h"))
    weather.iloc[0] = np.nan
    names = ["clyfar000", "clyfar001"]
    to_basinwx.export_all_products(dict.fromkeys(names, member), INIT, str(tmp_path),
                                   clyfar_df_dict=dict.fromkeys(names, weather), upload=False)
    groups = gather_matches(tmp_path, STAMP)
    assert {k: len(v) for k, v in groups.items()} == dict(
        possibilities=2, percentiles=2, clustering=1, weather=3, probs=1)
    tree = json.loads(groups["clustering"][0].read_text())["scenario_tree"]
    assert tree["background"] == names and not tree["members"]
    assert tree["reporting"] == [2, 2, 0]
    probs = json.loads(groups["probs"][0].read_text())
    assert probs["reporting_members"] == tree["reporting"]
    assert probs["exceedance_probabilities"]["50ppb"] == [0., 0., None]
