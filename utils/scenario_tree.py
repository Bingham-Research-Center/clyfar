"""Date-aligned alternative for review alongside the established Ffion groups."""

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

MIN_COVERAGE = .8
CUT_PPB = 5.
CUT_SUPPORT = .2
MIN_GAP_FRACTION = .10
MAX_BRANCHES = 5


def _distances(curves):
    # Keep one-day spikes visible alongside the typical separation.
    # Largest difference between corresponding categories on each day.
    # A switch from moderate to extreme still counts at equal strength.
    gaps = abs(curves[:, None] - curves[None, :]).max(axis=-1)
    distance = (np.sqrt(np.mean(gaps**2, axis=-1)) + gaps.max(axis=-1)) / 2
    return squareform(distance)


def _cuts(z, distance, floor):
    """Compare horizontal cuts, excluding ties. Keep group 0 outside k."""
    n = len(distance)
    remaining = set(range(n))
    cuts = []
    for j, (left, right, upper, _) in enumerate(z):
        lower = z[j - 1, 2] if j else 0.
        k = len(remaining)
        # Tied joins do not define separate cuts at the exported precision.
        if k <= MAX_BRANCHES and round(float(upper), 5) > round(float(lower), 5):
            cuts.append({
                "k": k, "nodes": sorted(remaining),
                "height": float((upper + lower) / 2),
                "gap_fraction": float((upper - lower) / z[-1, 2]),
                "deletion_agreement": None,
                "eligible": False,
            })
        remaining.difference_update((int(left), int(right)))
        remaining.add(n + j)
    if n > 2 and cuts:
        # Reuse each deletion tree across cuts, always at the same height.
        trials = []
        for i in range(n):
            keep = np.arange(n) != i
            sub = squareform(distance[np.ix_(keep, keep)])
            trials.append((keep, linkage(sub, method="average")))
        for candidate in cuts:
            h = candidate["height"]
            labels = fcluster(z, h, criterion="distance")
            passed = 0
            for keep, sub in trials:
                orig = labels[keep]
                trial = fcluster(sub, h, criterion="distance")
                passed += np.array_equal(trial[:, None] == trial[None, :],
                                         orig[:, None] == orig[None, :])
            candidate["deletion_agreement"] = round(passed / n, 4)
            upper = z[n - candidate["k"], 2]
            candidate["eligible"] = bool(
                passed == n and upper >= floor
                and candidate["gap_fraction"] >= MIN_GAP_FRACTION
                and sum(i >= n for i in candidate["nodes"]) >= 2
            )
    return cuts[::-1]


def _pattern(dates, usable, higher, strengths, threshold):
    longest = run = 0
    for i, active in enumerate(higher):
        if i and (dates[i].date() - dates[i - 1].date()).days != 1:
            run = 0
        run = run + 1 if active else 0
        longest = max(longest, run)
    if not usable.any():
        label = "unavailable"
    elif longest >= 3:
        label = "sustained"
    else:
        label = "brief" if longest else "quiet"
    categories = ["moderate", "elevated", "extreme"]
    days = {c: np.flatnonzero(usable & (strengths[:, i] > threshold)).tolist()
            for i, c in enumerate(categories)}
    peak = None
    if higher.any():
        maxima = np.nan_to_num(strengths[higher], nan=0.).max(axis=0)
        peak = categories[max(range(3), key=lambda i: (maxima[i], i))]
    return {"peak_category": peak, "category_days": days,
            "label": label, "longest_days": longest,
            "higher_days": np.flatnonzero(higher).tolist(),
            "gaps": np.flatnonzero(~usable).tolist()}


def scenario_tree(members, dates, possibilities, percentiles, valid_day_masks, strict,
                  *, higher_threshold):
    """Use only shared dates. Keep excluded rows on the grid, outside the tree."""
    cats = ["background", "moderate", "elevated", "extreme"]
    values = np.array([possibilities[m].reindex(dates)[cats].to_numpy(float) for m in members])
    median = np.array([percentiles[m].reindex(dates).p50.to_numpy(float) for m in members])
    known = np.array([valid_day_masks[m] for m in members])
    supported = known & (values > 0).any(axis=2)
    usable = supported & np.isfinite(median)
    available = usable.any(axis=0)
    n_dates = int(available.sum())
    # A decaying memory can leave traces below the group 0 tolerance.
    # Apply the same test to dated counts and to qualitative labels.
    higher = supported & (values[:, :, 1:] > higher_threshold).any(axis=2)
    background = np.isin(members, strict) & usable.any(axis=1)
    keep = ~background & (usable.sum(axis=1) >= max(1, MIN_COVERAGE * n_dates))
    common = usable[keep].all(axis=0) & available & keep.any()
    if common.sum() < max(1, MIN_COVERAGE * n_dates):
        keep[:] = False
        common[:] = False

    def counts(mask):
        return mask.sum(axis=0).tolist()

    names = np.asarray(members)[keep].tolist()
    return {
        "method": "dated_trajectories_v1",
        "background": np.asarray(members)[background].tolist(),
        "patterns": {
            m: _pattern(dates, supported[i], higher[i], values[i, :, 1:], higher_threshold)
            for i, m in enumerate(members)
        },
        "dates": dates.strftime("%Y-%m-%d").tolist(),
        "reporting": counts(usable),
        "missing": counts(~known),
        "unsupported": counts(known & ~supported),
        "higher_category": counts(higher),
        "higher_threshold": higher_threshold,
        "over_ppb": {str(t): counts(usable & (median > t)) for t in (30, 50, 60, 75)},
        "compared": np.flatnonzero(common).tolist(),
        "min_coverage": MIN_COVERAGE,
        "members": names,
        "unplaced": np.asarray(members)[~(keep | background)].tolist(),
        "support": _hierarchy(names, values[keep][:, common, 1:], CUT_SUPPORT),
        "p50": _hierarchy(names, median[keep][:, common, None], CUT_PPB),
    }


def _hierarchy(names, curves, threshold):
    result = {
        "cut": None,
        "min_separation": threshold,
        "min_gap_fraction": MIN_GAP_FRACTION,
        "cuts": [],
        "selected_k": int(bool(names)),
        "merges": [],
        "stable_groups": [],
        "isolated": [],
        "deletion_agreement": None,
    }
    n = len(names)
    if n < 2:
        return result
    condensed = _distances(curves)
    distance = squareform(condensed)
    z = linkage(condensed, method="average", optimal_ordering=True)
    leaves = [[i] for i in range(n)]
    cut = set(range(n))
    for a, b, height, _ in z:
        left, right = int(a), int(b)
        rows = leaves[left] + leaves[right]
        # Choose a real member, with deterministic tie breaking by member id.
        costs = distance[np.ix_(rows, rows)].sum(axis=1)
        medoid = min(zip(costs, rows))[1]
        result["merges"].append({"left": left, "right": right,
                                 "height": round(float(height), 5), "example": names[medoid]})
        if height <= threshold:
            cut.difference_update((left, right))
            cut.add(len(leaves))
        leaves.append(rows)
    result["cuts"] = _cuts(z, distance, threshold)
    best = max((c for c in result["cuts"] if c["eligible"]),
               key=lambda c: (c["gap_fraction"], -c["k"]), default=None)
    if best:
        cut = best["nodes"]
        result.update(selected_k=best["k"], cut=best["height"],
                      stable_groups=[i for i in cut if i >= n],
                      deletion_agreement=best["deletion_agreement"])
    # Without a recommended split, mark isolated leaves only on expansion.
    result["isolated"] = [names[i] for i in sorted(cut) if i < n]
    return result
