"""Seasonal ppb projection of the frozen category activations."""
from datetime import date, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path

import numpy as np

CANDIDATE = "1.1.0-rc.1"
MST = timezone(timedelta(hours=-7))


class BackgroundTable:
    def __init__(self, path):
        content = Path(path).read_bytes()
        lookup = json.loads(content)
        self.sha256 = hashlib.sha256(content).hexdigest()
        self.cutoff = date.fromisoformat(lookup["training_cutoff"])
        self.days = lookup["days"]
        start = date(2000, 1, 1)
        keys = {(start + timedelta(days=i)).strftime("%m-%d") for i in range(366)}
        if self.days.keys() != keys:
            raise ValueError("Expected every calendar date, including 02-29")
        for row in self.days.values():
            center = row["center_ppb"]
            if not math.isfinite(center) or not 0 <= center <= 140:
                raise ValueError("Invalid background concentration")
            width = row["window_days"]
            if width not in (0, 31, 61):
                raise ValueError("Invalid climatology window")
            if width and (row["days"] < 20 or row["winters"] < 3):
                raise ValueError("Insufficient observed background support")
            if width == 0 and center != 35:
                raise ValueError("Unsupported dates must retain the control center")

    def center(self, valid_utc):
        if valid_utc.tzinfo is None:
            valid_utc = valid_utc.replace(tzinfo=timezone.utc)
        return self.days[valid_utc.astimezone(MST).strftime("%m-%d")]["center_ppb"]


def ppb_projection(fis, activations, center, percentiles=(10, 50, 90)):
    """Unrounded area percentiles, one row per forecast, for one seasonal center."""
    original = fis.ozone.universe
    offset = float(center) - 35.
    # Extend the original half-ppb grid to capture the entire translated trapezoid.
    lo = min(original[0], np.floor(2 * (20 + offset)) / 2)
    hi = max(original[-1], np.ceil(2 * (50 + offset)) / 2)
    grid = np.arange(lo, hi + .25, .5)
    curves = [np.interp(grid - (offset if name == "background" else 0), original, curve,
                        left=0., right=0.) for name, curve in fis.mfs["ozone"].items()]
    activations = np.atleast_2d(np.asarray(activations, dtype=float))
    aggregate = np.zeros((len(activations), len(grid)))
    for amplitude, curve in zip(activations.T, curves, strict=True):
        np.maximum(aggregate, np.minimum(amplitude[:, None], curve), out=aggregate)
    area = np.cumsum((aggregate[:, :-1] + aggregate[:, 1:]) * .25, axis=1)
    cdf = np.column_stack([np.zeros(len(area)), area])
    output = np.full((len(area), len(percentiles)), np.nan)
    supported = np.isfinite(cdf[:, -1]) & (cdf[:, -1] > 0)
    cdf = cdf[supported] / cdf[supported, -1, None]
    rows = np.arange(len(cdf))
    for col, pct in enumerate(percentiles):
        prob = pct / 100.
        idx = (cdf >= prob).argmax(axis=1)
        lower = np.maximum(idx - 1, 0)
        span = cdf[rows, idx] - cdf[rows, lower]
        fraction = np.divide(prob - cdf[rows, lower], span, out=np.zeros(len(cdf)), where=span > 0)
        output[supported, col] = grid[lower] + fraction * (grid[idx] - grid[lower])
    return output
