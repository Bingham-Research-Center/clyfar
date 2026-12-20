import json

import numpy as np
import pandas as pd
import pytest

from utils.scenario_clustering import build_clustering_summary


def tree(rows, *, missing=None, unsupported=None):
    idx = pd.date_range("2026-12-17", periods=len(rows[0]))
    poss, pc = {}, {}
    for i, row in enumerate(rows):
        active = np.array(row) > 40
        poss[str(i)] = pd.DataFrame(dict(background=.8, moderate=active.astype(float),
                                          elevated=0., extreme=0.), index=idx)
        pc[str(i)] = pd.DataFrame(dict(p50=row, p90=np.array(row) + 10), index=idx)
    if unsupported is not None:
        poss["0"].iloc[unsupported] = 0.
        pc["0"].iloc[unsupported] = np.nan
    summary = build_clustering_summary("20261217_1200Z", poss, pc, member_missing_masks=missing)
    return json.loads(json.dumps(summary["scenario_tree"], allow_nan=False))


def partition(result):
    nodes = [[m] for m in result["members"]]
    for merge in result["support"]["merges"]:
        branch = nodes[merge["left"]] + nodes[merge["right"]]
        assert merge["example"] in branch
        nodes.append(branch)
    assert sorted(nodes[-1]) == sorted(result["members"])
    return sorted(sorted(nodes[i]) for i in result["support"]["stable_groups"])


@pytest.mark.parametrize("n", [5, 15, 17])
def test_preserve_peak_dates_not_whole_period_averages(n):
    a, b = [35.] * n, [35.] * n
    a[1] = b[-1] = 65.
    result = tree([a, b, a, b, a, b])
    assert partition(result) == [["0", "2", "4"], ["1", "3", "5"]]
    assert result["support"]["deletion_agreement"] == 1
    assert result["over_ppb"]["60"][-1] == 3
    assert result["over_ppb"]["75"][-1] == 0
    assert result["higher_category"][0] == 0  # .8 background alone


def test_no_forced_split_or_outlier_scenario():
    a = [35.] * 15
    result = tree([a, a, a, a])
    assert not partition(result)
    assert result["support"]["deletion_agreement"] is None
    result = tree([a, a, a, a, [65.] * 15])
    assert result["support"]["isolated"] == ["4"]
    assert not partition(result)


def test_count_unsupported_and_missing_without_calling_them_quiet():
    a = [50.] * 15
    result = tree([a, a, a], missing={"1": [False] * 14 + [True], "2": [True] * 15},
                  unsupported=0)
    assert result["compared"] == list(range(1, 14))
    assert result["reporting"] == [1] + [2] * 13 + [1]
    assert result["over_ppb"]["50"] == [0] * 15
    assert result["unsupported"][0] == 1
    assert result["missing"][-1] == 2
    assert result["unplaced"] == ["2"]


def test_no_shared_window_no_distance():
    a = [35.] * 5
    result = tree([a, a], missing={"0": [True] + [False] * 4, "1": [False] * 4 + [True]})
    assert result["members"] == result["compared"] == result["support"]["merges"] == []
    assert result["unplaced"] == ["0", "1"]


def test_fixed_patterns_are_separate_from_tree_groups_and_strict_background():
    idx = pd.date_range("2026-12-17", periods=5)
    base = pd.DataFrame(dict(background=1., moderate=0., elevated=0., extreme=0.), index=idx)
    poss = {m: base.copy() for m in "abcde"}
    poss["b"].iloc[-1, 0] = .8
    poss["c"].iloc[:3, 1] = .6
    poss["d"].iloc[:3, 3] = .6
    poss["e"].iloc[:3, 1] = .6
    pc = {m: pd.DataFrame(dict(p50=35., p90=45.), index=idx) for m in poss}
    result = build_clustering_summary("20261217_1200Z", poss, pc,
                                      member_missing_masks={"e": [False, True, False, False, False]})
    t = result["scenario_tree"]
    assert t["background"] == ["a"]
    assert t["members"] == list("bcde")
    assert t["patterns"]["b"]["label"] == "quiet"
    assert t["patterns"]["c"]["label"] == "sustained"
    assert t["patterns"]["e"]["label"] == "brief"
    assert t["patterns"]["e"]["gaps"] == [1]
    assert t["reporting"] == [5, 4, 5, 5, 5]
    assert t["support"]["merges"][-1]["height"] > .2
    assert t["p50"]["merges"][-1]["height"] == 0
    assert t["over_ppb"]["50"] == [0] * 5


def test_memory_traces_in_group_zero_do_not_count_as_higher_support():
    idx = pd.date_range("2026-12-17", periods=3)
    base = pd.DataFrame(dict(background=1., moderate=[1e-6, 1e-10, 0.],
                             elevated=0., extreme=0.), index=idx)
    poss = {"a": base, "b": base.copy()}
    poss["b"].iloc[1, 1] = 1.1e-6
    pc = {m: pd.DataFrame(dict(p50=35., p90=45.), index=idx) for m in poss}
    t = build_clustering_summary("20261217_1200Z", poss, pc)["scenario_tree"]
    assert t["background"] == ["a"]
    assert t["patterns"]["a"]["label"] == "quiet"
    assert t["patterns"]["b"]["higher_days"] == [1]
    assert t["higher_category"] == [0, 1, 0]


@pytest.mark.parametrize("k", range(2, 6))
def test_distinct_peak_dates_produce_two_to_five_stable_branches(k):
    rows = []
    for i in range(k):
        row = [35.] * 15
        row[3 * i] = 60.
        rows.extend([row] * 3)
    t = tree(rows)
    for method in ("support", "p50"):
        h = t[method]
        assert h["selected_k"] == k
        assert len(h["stable_groups"]) == k
        assert h["deletion_agreement"] == 1
        # Equal heights cannot justify intermediate cuts.
        assert [c["k"] for c in h["cuts"]] == [k]
    assert t["patterns"]["0"]["category_days"]["moderate"] == [0]
    assert t["patterns"][str(3*k-1)]["category_days"]["moderate"] == [3*(k-1)]
    assert t["patterns"]["0"]["peak_category"] == "moderate"


def test_small_or_singleton_splits_are_inspectable_without_recommendation():
    rows = [[35.] * 6] * 3 + [[36.] * 6] * 3
    h = tree(rows)["p50"]
    assert h["selected_k"] == 1
    assert h["cuts"][0]["k"] == 2 and not h["cuts"][0]["eligible"]
    h = tree([[35.] * 6, [60.] * 6])["support"]
    assert h["selected_k"] == 1
    assert h["cuts"][0]["deletion_agreement"] is None
    assert h["cuts"][0]["nodes"] == [0, 1]
