"""Member-local ozone persistence between rule activation and defuzzification."""

import numpy as np
import pandas as pd

CATEGORIES = ("background", "moderate", "elevated", "extreme")
BRIGHT_W_M2 = 500.0
BRIGHT_HALF_LIFE_H = 3.0
DARK_HALF_LIFE_H = 24.0
# Operational limit on area median growth. Provisional, pending verification.
BRIGHT_RISE_PPB_H = 2.5


def memory_metadata(enabled: bool, *, bounded=False) -> dict:
    if not enabled:
        return {"enabled": False}
    return {
        "enabled": True,
        "method": "light_limited_activation_v2" if bounded else "asymmetric_activation_v1",
        **({"bright_rise_ppb_h": BRIGHT_RISE_PPB_H,
            "light_window": "nonoverlapping"} if bounded else {}),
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


def _bounded_activation(proposal, ceiling, evaluate):
    """Keep the largest feasible share along the line from background.

    A change to a single trapezoid's height barely changes its median. Move
    the *mixture* instead, retaining a feasible endpoint at every iteration.
    Always derive all reported percentiles from the returned strengths.
    """
    pc = evaluate(proposal)
    if pc[50] <= ceiling:
        return proposal, pc
    background = np.array([1., 0., 0., 0.])
    low, high = 0., 1.
    best = background, evaluate(background)
    for _ in range(14):
        share = (low + high) / 2
        trial = background + share * (proposal - background)
        pc = evaluate(trial)
        if pc[50] <= ceiling:
            low, best = share, (trial, pc)
        else:
            high = share
    return best


def apply_ozone_memory(raw: pd.DataFrame, model, percentiles, *, bounded=False, start_ppb=None) -> pd.DataFrame:
    """Return a new member table. All state is local to this initialization."""
    times = raw.index
    if (not isinstance(times, pd.DatetimeIndex) or not times.is_monotonic_increasing
            or not times.is_unique or times.hasnans):
        raise ValueError("Ozone memory requires strictly increasing valid times")

    result = raw.copy()
    categories = list(CATEGORIES)
    ppb = [f"ozone_{p}pc" for p in percentiles]
    shapes = [model.mfs["ozone"][c] for c in categories]

    def evaluate(strengths):
        aggregate = model.aggregate_maximal(*model.compute_clipped_mfs(shapes, strengths))
        return model.defuzzify_percentiles(model.ozone.universe, aggregate, percentiles=percentiles)

    if bounded and 50 not in percentiles:
        raise ValueError("Bounded ozone memory requires p50")
    previous = previous_time = last_median = None
    if start_ppb is not None:
        if raw.empty:
            raise ValueError("Observed start requires the initialization row")
        if not bounded or not np.isfinite(start_ppb) or start_ppb < 0:
            raise ValueError("Observed start requires a finite nonnegative value and bounded memory")
        # f000 is a blank placeholder. An observation constrains the next
        # supported row without turning the placeholder into a forecast.
        previous_time = times[0]
        last_median = start_ppb
        result["ozone_offset_ppb"] = np.nan
    inputs = raw[categories + ["solar"]].to_numpy(dtype=float)
    for i, (t, values) in enumerate(zip(times, inputs)):
        current, solar = values[:-1], values[-1]
        # Never manufacture a forecast from history when no rule fires.
        if not np.isfinite(values).all() or not current.any():
            previous = None
            continue
        if ((not current[1:].any() and start_ppb is None)
                or (previous is None and (not bounded or last_median is None))):
            effective = current
        else:
            hours = (t - previous_time).total_seconds() / 3600
            if bounded:
                # A 6 h GEFS mean at 00/06/12/18 UTC overlaps the preceding
                # 3 h value. Credit only energy received since the last step.
                # Following a gap, credit at most the current GEFS window.
                utc = t if t.tz is None else t.tz_convert("UTC")
                window = 6 if utc.hour % 6 == 0 else 3
                if i:
                    hours = min(hours, (t - times[i - 1]).total_seconds() / 3600)
                if hours == 3 and window == 6:
                    first = inputs[i - 1, -1]
                    solar = max(0., 2 * solar - first) if np.isfinite(first) else 0.
                hours = min(hours, window)
            effective = (advance(previous, current, hours, solar)
                         if previous is not None and current[1:].any() else current)
            if bounded:
                ceiling = last_median + hours * BRIGHT_RISE_PPB_H * np.clip(solar / BRIGHT_W_M2, 0, 1)
                # The v0p9 background area median is 35 ppb at any height.
                # Only an observed start may take it below that value.
                offset = min(0., ceiling - 35.) if start_ppb is not None else 0.
                effective, pc = _bounded_activation(effective, ceiling - offset, evaluate)
                if start_ppb is not None:
                    result.at[t, "ozone_offset_ppb"] = offset
                    pc = {p: max(0., v + offset) for p, v in pc.items()}
            else:
                pc = evaluate(effective)
            result.loc[t, categories] = effective
            result.loc[t, ppb] = [pc[p] for p in percentiles]
        if bounded:
            last_median = result.at[t, "ozone_50pc"]
        previous, previous_time = effective, t
    return result
