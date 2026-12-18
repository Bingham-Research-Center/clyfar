"""Member-local ozone persistence between rule activation and defuzzification."""

import numpy as np
import pandas as pd

CATEGORIES = ("background", "moderate", "elevated", "extreme")
BRIGHT_W_M2 = 500.0
BRIGHT_HALF_LIFE_H = 3.0
DARK_HALF_LIFE_H = 24.0


def memory_metadata(enabled: bool) -> dict:
    if not enabled:
        return {"enabled": False}
    return {
        "enabled": True,
        "method": "asymmetric_activation_v1",
        "bright_w_m2": BRIGHT_W_M2,
        "bright_half_life_hours": BRIGHT_HALF_LIFE_H,
        "dark_half_life_hours": DARK_HALF_LIFE_H,
        "raw_member_directory": "raw_fis",
    }


def advance(previous: np.ndarray, current: np.ndarray, hours: float, solar: float) -> np.ndarray:
    """Relax toward higher ozone support, accepting evidence for clearance now."""
    light = np.clip(solar / BRIGHT_W_M2, 0.0, 1.0)
    rate = light / BRIGHT_HALF_LIFE_H + (1.0 - light) / DARK_HALF_LIFE_H
    carry = 2.0 ** (-hours * rate)
    blended = carry * previous + (1.0 - carry) * current
    # Background changes in the opposite direction to the other categories.
    effective = np.minimum(current, blended)
    effective[0] = max(current[0], blended[0])
    return effective


def apply_ozone_memory(raw: pd.DataFrame, model, percentiles) -> pd.DataFrame:
    """Return a new member table. All state is local to this initialization."""
    times = raw.index
    if (not isinstance(times, pd.DatetimeIndex) or not times.is_monotonic_increasing
            or not times.is_unique or times.hasnans):
        raise ValueError("Ozone memory requires strictly increasing valid times")

    result = raw.copy()
    categories = list(CATEGORIES)
    ppb = [f"ozone_{p}pc" for p in percentiles]
    shapes = [model.mfs["ozone"][c] for c in categories]
    previous = None
    previous_time = None
    for t, values in zip(times, raw[categories + ["solar"]].to_numpy(dtype=float)):
        current, solar = values[:-1], values[-1]
        # Never manufacture a forecast from history when no rule fires.
        if not np.isfinite(values).all() or not current.any():
            previous = None
            continue
        if previous is None or not current[1:].any():
            effective = current
        else:
            hours = (t - previous_time).total_seconds() / 3600
            effective = advance(previous, current, hours, solar)
            clipped = model.compute_clipped_mfs(shapes, effective)
            aggregate = model.aggregate_maximal(*clipped)
            pc = model.defuzzify_percentiles(
                model.ozone.universe, aggregate, percentiles=percentiles)
            result.loc[t, categories] = effective
            result.loc[t, ppb] = [pc[p] for p in percentiles]
        previous, previous_time = effective, t
    return result
