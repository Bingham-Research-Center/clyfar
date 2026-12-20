"""Comparable 3 h solar fluxes from overlapping GEFS window means."""

import numpy as np
import pandas as pd


def first_half_ratios(first, full):
    """Median first-half / full-window ratio per UTC slot in one member."""
    ratio = (first / full.where(full > 0)).clip(0, 2)
    return ratio.groupby(first.index.hour).median()


def three_hour_solar(frame, init):
    """Return a display series. Keep native weather and FIS timestamps intact.

    Uses the archived, domain-clipped representative flux. Both 3 h means
    together conserve the representative 6 h energy before JSON rounding.
    No division of a nonzero late window without a usable early shape.
    """
    if "solar" not in frame or frame.empty:
        return None
    start = pd.Timestamp(init)
    leads = (frame.index - start) / pd.Timedelta(hours=1)
    if not ((leads > 0) & (leads <= 240) & (leads % 6 == 3)).any():
        return None  # six-hour-only run
    grid = pd.date_range(start, frame.index.max(), freq="3h")
    flux = frame.solar.reindex(grid).astype(float)
    flux = flux.where(np.isfinite(flux) & (flux >= 0))
    result = pd.Series(np.nan, index=grid)
    first = flux.iloc[1::2].copy()
    whole = flux.shift(-1).reindex(first.index)
    early = first.index <= start + pd.Timedelta(hours=240)
    ratios = first_half_ratios(first[early], whole[early])
    # At an early midnight or sunset an inconsistent pair can have F > 2M.
    # Retain the full energy and never assign a negative second half.
    first = first.clip(upper=2 * whole)
    late = ~early
    first.loc[late] = whole[late] * first.index[late].hour.map(ratios)
    first.loc[whole.eq(0) & late] = 0.
    result.loc[first.index] = first
    result.iloc[2::2] = (2 * whole - first).iloc[:len(result) // 2].to_numpy()
    return result
