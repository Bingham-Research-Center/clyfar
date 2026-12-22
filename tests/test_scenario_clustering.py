import json

import numpy as np
import pandas as pd

from utils.scenario_clustering import build_clustering_summary


def _build_poss_df(index, background, elevated, extreme):
    background = np.asarray(background, dtype=float)
    elevated = np.asarray(elevated, dtype=float)
    extreme = np.asarray(extreme, dtype=float)
    moderate = np.clip(1.0 - (background + elevated + extreme), 0.0, 1.0)
    return pd.DataFrame(
        {
            "background": background,
            "moderate": moderate,
            "elevated": elevated,
            "extreme": extreme,
        },
        index=index,
    )


def _build_pct_df(index, p50, p90):
    return pd.DataFrame({"p50": p50, "p90": p90}, index=index)


def test_build_clustering_summary_null_first_behavior():
    index = pd.date_range("2026-01-01", periods=15, freq="D")

    member_poss = {
        # Strict-background members should be the only members in cluster 0.
        "clyfar000": _build_poss_df(index, background=1.0, elevated=0.0, extreme=0.0),
        "clyfar001": _build_poss_df(index, background=1.0, elevated=0.0, extreme=0.0),
        # Non-background members (moderate and/or elevated) must not land in cluster 0.
        "clyfar010": _build_poss_df(index, background=0.65, elevated=0.05, extreme=0.00),
        "clyfar011": _build_poss_df(index, background=0.55, elevated=0.18, extreme=0.02),
        "clyfar012": _build_poss_df(index, background=0.42, elevated=0.30, extreme=0.08),
    }

    member_pct = {
        "clyfar000": _build_pct_df(index, p50=np.full(15, 34.0), p90=np.full(15, 44.0)),
        "clyfar001": _build_pct_df(index, p50=np.full(15, 36.0), p90=np.full(15, 46.0)),
        "clyfar010": _build_pct_df(index, p50=np.full(15, 55.0), p90=np.full(15, 70.0)),
        "clyfar011": _build_pct_df(index, p50=np.full(15, 60.0), p90=np.full(15, 78.0)),
        "clyfar012": _build_pct_df(index, p50=np.full(15, 68.0), p90=np.full(15, 88.0)),
    }

    summary = build_clustering_summary(
        norm_init="20260101_0000Z",
        member_poss=member_poss,
        member_percentiles=member_pct,
        weather_data={},
    )

    assert summary["schema_version"] == "1.3"
    assert summary["n_members"] == 5
    assert set(summary["member_assignment"].keys()) == set(member_poss.keys())
    assert summary["method"]["stage_1"]["missing_data_policy"] == "ignore_missing_days"
    assert summary["method"]["stage_2"]["singleton_policy"] == "evidence_gated_lenient"

    cluster_by_id = {c["id"]: c for c in summary["clusters"]}
    assert 0 in cluster_by_id

    null_cluster = cluster_by_id[0]
    assert null_cluster["kind"] == "null"
    assert set(null_cluster["members"]) == {"clyfar000", "clyfar001"}

    # All non-background members must be assigned to a non-null cluster.
    for member in ("clyfar010", "clyfar011", "clyfar012"):
        assert summary["member_assignment"][member] != 0

    assert summary["quality_flags"]["null_fallback_applied"] is False
    assert summary["quality_flags"]["strict_null_members"] == 2


def test_build_clustering_summary_uses_adaptive_active_window():
    index = pd.date_range("2026-01-01", periods=15, freq="D")

    # Two strict-background members.
    bg = np.ones(15)
    member_poss = {
        "clyfar000": _build_poss_df(index, background=bg, elevated=np.zeros(15), extreme=np.zeros(15)),
        "clyfar001": _build_poss_df(index, background=bg, elevated=np.zeros(15), extreme=np.zeros(15)),
    }

    # Two scenario members with non-background signal only on last two days.
    b2 = np.ones(15)
    b2[-2:] = [0.20, 0.25]
    e2 = np.zeros(15)
    e2[-2:] = [0.15, 0.10]
    member_poss["clyfar010"] = _build_poss_df(index, background=b2, elevated=e2, extreme=np.zeros(15))

    b3 = np.ones(15)
    b3[-2:] = [0.10, 0.30]
    e3 = np.zeros(15)
    e3[-2:] = [0.20, 0.05]
    x3 = np.zeros(15)
    x3[-2:] = [0.05, 0.00]
    member_poss["clyfar011"] = _build_poss_df(index, background=b3, elevated=e3, extreme=x3)

    member_pct = {
        "clyfar000": _build_pct_df(index, p50=np.full(15, 35.0), p90=np.full(15, 45.0)),
        "clyfar001": _build_pct_df(index, p50=np.full(15, 36.0), p90=np.full(15, 46.0)),
        "clyfar010": _build_pct_df(index, p50=np.full(15, 52.0), p90=np.full(15, 68.0)),
        "clyfar011": _build_pct_df(index, p50=np.full(15, 54.0), p90=np.full(15, 70.0)),
    }

    summary = build_clustering_summary(
        norm_init="20260101_0000Z",
        member_poss=member_poss,
        member_percentiles=member_pct,
        weather_data={},
    )

    # Non-background signal appears only on the last two days.
    assert summary["quality_flags"]["active_window_days"] == 2
    assert set(
        c["id"] for c in summary["clusters"]
    ) >= {0}
    assert set(summary["clusters"][0]["members"]) == {"clyfar000", "clyfar001"}
    assert summary["member_assignment"]["clyfar010"] != 0
    assert summary["member_assignment"]["clyfar011"] != 0


def test_build_clustering_summary_flags_dropped_members_without_percentiles():
    index = pd.date_range("2026-01-01", periods=15, freq="D")

    member_poss = {
        "clyfar000": _build_poss_df(index, background=0.82, elevated=0.05, extreme=0.01),
        "clyfar001": _build_poss_df(index, background=0.30, elevated=0.35, extreme=0.15),
    }
    member_pct = {
        "clyfar000": _build_pct_df(index, p50=np.full(15, 36.0), p90=np.full(15, 46.0)),
    }

    summary = build_clustering_summary(
        norm_init="20260101_0000Z",
        member_poss=member_poss,
        member_percentiles=member_pct,
        weather_data={},
    )

    dropped = summary["quality_flags"]["dropped_members_missing_percentiles"]
    assert dropped == ["clyfar001"]
    assert set(summary["member_assignment"].keys()) == {"clyfar000"}


def test_build_clustering_summary_relaxes_min_size_guard_for_outlier_tail():
    index = pd.date_range("2026-01-01", periods=15, freq="D")

    member_poss = {}
    member_pct = {}
    for i in range(5):
        member = f"clyfar0{i:02d}"
        member_poss[member] = _build_poss_df(
            index,
            background=np.full(15, 0.75),
            elevated=np.full(15, 0.08),
            extreme=np.full(15, 0.01),
        )
        member_pct[member] = _build_pct_df(
            index,
            p50=np.full(15, 52.0 + i),
            p90=np.full(15, 66.0 + i),
        )

    # One high-risk outlier member that tends to isolate as a singleton cluster.
    member_poss["clyfar099"] = _build_poss_df(
        index,
        background=np.full(15, 0.10),
        elevated=np.full(15, 0.55),
        extreme=np.full(15, 0.25),
    )
    member_pct["clyfar099"] = _build_pct_df(
        index,
        p50=np.full(15, 92.0),
        p90=np.full(15, 118.0),
    )

    summary = build_clustering_summary(
        norm_init="20260101_0000Z",
        member_poss=member_poss,
        member_percentiles=member_pct,
        weather_data={},
    )

    stage2 = summary["method"]["stage_2"]
    assert stage2["fallback_used"] is True
    assert stage2["min_size_guard_relaxed"] is True
    assert stage2["selected_k"] >= 2
    # High-risk singleton tail should pass evidence gate.
    singleton = [c for c in summary["clusters"] if len(c["members"]) == 1][0]
    assert singleton["evidence"]["singleton_evidence_passed"] is True
    assert singleton["display"]["status"] == "primary"


def test_build_clustering_summary_ignores_missing_days_for_strict_null():
    index = pd.date_range("2026-01-01", periods=15, freq="D")
    member_poss = {
        "clyfar000": _build_poss_df(index, background=np.ones(15), elevated=np.zeros(15), extreme=np.zeros(15)),
        "clyfar001": _build_poss_df(index, background=np.ones(15), elevated=np.zeros(15), extreme=np.zeros(15)),
        "clyfar010": _build_poss_df(index, background=np.full(15, 0.60), elevated=np.full(15, 0.10), extreme=np.zeros(15)),
    }
    member_pct = {
        "clyfar000": _build_pct_df(index, p50=np.full(15, 35.0), p90=np.full(15, 45.0)),
        "clyfar001": _build_pct_df(index, p50=np.full(15, 36.0), p90=np.full(15, 46.0)),
        "clyfar010": _build_pct_df(index, p50=np.full(15, 58.0), p90=np.full(15, 72.0)),
    }
    member_missing_masks = {m: np.zeros(15, dtype=bool) for m in member_poss}

    # First day missing for otherwise strict-null members.
    for m in ("clyfar000", "clyfar001"):
        member_missing_masks[m][0] = True
        member_poss[m].iloc[0, :] = np.nan
        member_pct[m].iloc[0, :] = np.nan

    summary = build_clustering_summary(
        norm_init="20260101_0000Z",
        member_poss=member_poss,
        member_percentiles=member_pct,
        weather_data={},
        member_missing_masks=member_missing_masks,
    )

    assert summary["quality_flags"]["strict_null_members"] == 2
    cluster0 = {c["id"]: c for c in summary["clusters"]}[0]
    assert set(cluster0["members"]) == {"clyfar000", "clyfar001"}


def test_build_clustering_summary_flags_weak_singleton_tail_for_display():
    index = pd.date_range("2026-01-01", periods=15, freq="D")

    member_poss = {}
    member_pct = {}
    for i in range(5):
        member = f"clyfar0{i:02d}"
        member_poss[member] = _build_poss_df(
            index,
            background=np.full(15, 0.90),
            elevated=np.zeros(15),
            extreme=np.zeros(15),
        )
        member_poss[member]["moderate"] = 0.10
        member_pct[member] = _build_pct_df(
            index,
            p50=np.full(15, 60.0 + (0.3 * i)),
            p90=np.full(15, 70.0 + (0.3 * i)),
        )

    # Singleton with timing-shifted moderate possibility but little risk lift.
    member_poss["clyfar099"] = _build_poss_df(
        index,
        background=np.ones(15),
        elevated=np.zeros(15),
        extreme=np.zeros(15),
    )
    member_poss["clyfar099"]["moderate"] = 0.0
    member_poss["clyfar099"].loc[index[::2], "moderate"] = 0.20
    member_poss["clyfar099"]["background"] = 1.0 - member_poss["clyfar099"]["moderate"]
    member_pct["clyfar099"] = _build_pct_df(
        index,
        p50=np.full(15, 61.0),
        p90=np.full(15, 71.0),
    )

    summary = build_clustering_summary(
        norm_init="20260101_0000Z",
        member_poss=member_poss,
        member_percentiles=member_pct,
        weather_data={},
    )

    singleton = [c for c in summary["clusters"] if len(c["members"]) == 1][0]
    assert singleton["members"] == ["clyfar099"]
    assert singleton["evidence"]["singleton_evidence_passed"] is False
    assert singleton["display"]["status"] == "deemphasized"
    assert singleton["display"]["warning_code"] == "weak_singleton_evidence"
    assert summary["quality_flags"]["weak_singleton_clusters"] == 1


def test_last_five_day_profile_ignores_dates_after_day_15():
    """Changing days 16 and 17 cannot change a fixed member's 15-day profile."""
    def profile(days, tail):
        index = pd.date_range("2026-12-17", periods=days, freq="D")
        elevated = np.zeros(days)
        elevated[10:15] = [0.1, 0.2, 0.3, 0.4, 0.5][:days - 10]
        elevated[15:] = tail
        member = "clyfar001"
        summary = build_clustering_summary(
            norm_init="20261217_1200Z",
            member_poss={member: _build_poss_df(index, 1 - elevated, elevated, np.zeros(days))},
            member_percentiles={member: _build_pct_df(index, np.full(days, 45), np.full(days, 55))},
            weather_data={},
        )
        # Clustering itself still sees active days beyond the profile window.
        assert summary["quality_flags"]["active_window_days"] == np.count_nonzero(elevated)
        return summary["clusters"][0]["risk_profile"]

    reference = profile(15, 0)
    assert reference["block_means"]["high"]["days_11_15"] == 0.3
    assert reference["weighted_high"] == 0.045
    assert profile(17, 0) == reference
    assert profile(17, 1) == reference
    assert profile(12, 0)["block_means"]["high"]["days_11_15"] == 0.15


def test_tail_signal_cannot_fill_an_unavailable_profile_block():
    index = pd.date_range("2026-12-17", periods=17, freq="D")
    elevated = np.r_[np.zeros(10), np.full(5, np.nan), 1.0, 1.0]
    member = "clyfar001"
    summary = build_clustering_summary(
        norm_init="20261217_1200Z",
        member_poss={member: _build_poss_df(index, 1 - elevated, elevated, np.zeros(17))},
        member_percentiles={member: _build_pct_df(index, np.full(17, 45), np.full(17, 55))},
        weather_data={},
    )

    assert summary["quality_flags"]["active_window_days"] == 2
    profile = summary["clusters"][0]["risk_profile"]
    assert profile["weighted_high"] == 0.0
    assert profile["block_means"]["high"]["days_11_15"] is None
    json.dumps(summary, allow_nan=False)


def test_unavailable_silhouette_does_not_change_selection_or_become_a_score(monkeypatch):
    from utils import scenario_clustering as clustering

    # Both cuts isolate a single member. The existing fallback chooses k=2.
    cuts = {2: np.array([1, 1, 1, 1, 1, 2]), 3: np.array([1, 1, 1, 2, 2, 3])}
    monkeypatch.setattr(clustering, "_cluster_from_distance", lambda d, k: cuts[k])
    distance = np.abs(np.subtract.outer(np.arange(6), np.arange(6)))
    labels, info = clustering._choose_k(distance)
    np.testing.assert_array_equal(labels, cuts[2])
    assert info["selected_k"] == 2 and info["fallback_used"]
    assert info["scores"] == info["scores_passing_min_size"] == {}
    assert info["unavailable"] == {"2": "singleton", "3": "singleton"}

    cuts[2] = np.array([1, 1, 1, 2, 2, 2])
    labels, info = clustering._choose_k(distance)
    assert not info["fallback_used"]
    assert info["scores"]["2"] > 0
    assert info["scores_passing_min_size"] == info["scores"]
    assert info["unavailable"] == {"3": "singleton"}


def test_measured_negative_one_is_distinct_from_an_unavailable_silhouette():
    from utils.scenario_clustering import _silhouette_from_distance

    # Masked pair distances need not satisfy the triangle inequality.
    distance = np.array([[0., 1., 0., 0.], [1., 0., 0., 0.],
                         [0., 0., 0., 1.], [0., 0., 1., 0.]])
    assert _silhouette_from_distance(distance, np.array([1, 1, 2, 2])) == -1.
    assert _silhouette_from_distance(distance, np.array([1, 1, 1, 2])) is None
    assert _silhouette_from_distance(distance, np.ones(4)) is None
