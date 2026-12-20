"""Date-aligned alternative for review alongside the established Ffion groups."""

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

MIN_COVERAGE = .8
CUT_PPB = 5.
CUT_SUPPORT = .2


def _distances(curves):
    # Keep one-day spikes visible alongside the typical separation.
    # Largest difference between corresponding categories on each day.
    # A switch from moderate to extreme still counts at equal strength.
    gaps = abs(curves[:, None] - curves[None, :]).max(axis=-1)
    distance = (np.sqrt(np.mean(gaps**2, axis=-1)) + gaps.max(axis=-1)) / 2
    return squareform(distance)


def _agreement(curves, labels, threshold):
    """Fraction of deletions preserving every remaining pair on fixed dates."""
    same = labels[:, None] == labels[None, :]
    passed = 0
    for i in range(len(curves)):
        keep = np.arange(len(curves)) != i
        z = linkage(_distances(curves[keep]), method="average")
        trial = fcluster(z, threshold, criterion="distance")
        passed += np.array_equal(trial[:, None] == trial[None, :], same[np.ix_(keep, keep)])
    return passed / len(curves)


def _pattern(dates, usable, higher):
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
    return {"label": label, "longest_days": longest,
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
        "patterns": {m: _pattern(dates, supported[i], higher[i]) for i, m in enumerate(members)},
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
        "cut": threshold,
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
    if len(cut) == 1:
        return result
    result["isolated"] = [names[i] for i in sorted(cut) if i < n]
    groups = sorted(i for i in cut if i >= n)
    if len(groups) >= 2:
        labels = fcluster(z, threshold, criterion="distance")
        stability = _agreement(curves, labels, threshold)
        result["deletion_agreement"] = round(stability, 4)
        if stability == 1:
            result["stable_groups"] = groups
    return result
