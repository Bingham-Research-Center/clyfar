# Clyfar release methods

The [1.1.0 seasonal background comparison](EXPERIMENTS.md) runs separately
on archived members and has no effect on these releases.

## 1.0.10 hotfix

Issue [#31](https://github.com/Bingham-Research-Center/clyfar/issues/31) adds
a bounded persistence step to operational ozone inference to reduce abrupt
step-to-step oscillation around late-December episodes. In
`run_gefs_clyfar.py`, each member's inferred ozone percentiles and category
possibilities are blended with the previous inferred step using
`CLYFAR_OZONE_PERSISTENCE_ALPHA` (default `0.75`, clipped to `[0, 1]`).

This keeps the first computed ozone step unchanged and preserves output
schema and category naming. It does not modify `fis/v0p9.py` membership
functions or rules.

## 1.0.9

[PR 26](https://github.com/Bingham-Research-Center/clyfar/pull/26) bounds GEFS
downloads, including the separate pressure path. On CHPC each worker sets a
120-second alarm around Herbie setup and the read. The alarm repeats after
five seconds if a library catches it. The worker retries a transient failure
once after one second, rebuilding the request for that member, product and
lead. Existing timers take precedence. Threads outside the main thread and
platforms without interval timers lack this guard. The pool timeout remains
a last resort. The legacy fallback has the same guard per field.

If a worker exits unexpectedly, retain finished member/variable series and
restart just the unfinished tasks in a new pool once. A second loss goes to
the existing whole-run retry. Both pools share the original timeout.

Fresh runs check each requested member against the expected valid times
before saving, inference or publication. Solar starts one step after
initialization. The late six-hour grid allows the 1.0.8 solar estimates
and optional snow overlap fallback. A remaining gap triggers exit 75 and
the existing same-cycle retry. Only an explicit `--allow-incomplete`
(the scheduled final attempt by default) permits partial time series.
An absent, duplicate-index or entirely unusable series stops even that
attempt. An exception that interrupted the workflow cannot count as a
successful partial forecast. Inspect `gefs_input_gaps` in `run.json` for
missing lead hours by variable and member. An empty object means all
required values were present, null means cached input was not rechecked.

Use the tracked elevations in `data/geog/` alongside the coordinate grids.
The former path relied on untracked copies and triggered an elevation web
request on a clean checkout. Both grid masks match the operational copies
at the 1850 m and 2100 m thresholds.

There is no change to the submission clock, the 1.0.8 input methods,
the ozone rules or the website contract.

## 1.0.8

Two representative GEFS inputs change. The Basin mask, four fuzzy inputs,
membership functions, rules, area percentiles and BasinWx JSON schema stay
the same. The producer version comes from `__init__.py` via
`utils/versioning.py`. FIS lineage `v0p9` and bundled Ffion 1.1.4 are separate.

### Solar radiation after +240 h

Clyfar retains the member's Basin Hazen 90th percentile of downward shortwave
flux (W/m²) through +240 h. At +246, +252, …, +384 h it now uses the finite
nonnegative 0.5° GEFS six-hour average ending at the valid time, including
zero. Previously it replaced every late value with the early local-hour
median. The FIS follows the snow timestamps and sees six-hour values at
these leads. A six-hour average can smooth out a midday peak.

The stored three-hour series also needs the first half of each late window.
For each member and UTC hour, pair each early first-three-hour average with
its positive full-six-hour average. Multiply the late full average by the
median paired ratio bounded to [0, 2]. A zero full average gives zero.
Without a usable pair or late window, use the median of valid early values at
the same Denver hour, then the nearest available clock hour. Bound a first-half
estimate by twice its full-window mean when available. With no anchor the gap
stays missing. The solar Parquet attribute `solar_estimated_hours`
lists affected leads. See [issue 9](https://github.com/Bingham-Research-Center/clyfar/issues/9)
and [GEFS inventories](external_data_references.md).

### Snow at initialization

The scheduled job sets `CLYFAR_INITIALISE_SNOW=1`. The parent process makes
one [Synoptic time-series request](https://docs.synopticdata.com/services/time-series)
per forecast attempt. It requests metric snow depth with failed QC values
removed for the COOP sites in `utils/lookups.py`. Each site contributes
its latest finite nonnegative primary report in the 24 hours ending at
initialization, excluding the left endpoint. At least three distinct sites
are required, even for bare ground. Use the Hazen 75th percentile to match
the GEFS spatial reduction. The historical daily observation reducer is
separate. Station reports may be hours old and the sites may miss local snow.

Convert GEFS from metres to mm once. For each member with raw depths G set
S₀ to the shared observation. At successive valid times use
`Sᵢ = max(0, Sᵢ₋₁ + Gᵢ − Gᵢ₋₁)`. Missing depths remain missing. Use the last
valid depth for the next change. For example, starting bare with GEFS depths
152, 100, 120 mm gives 0, 0, 20 mm. Excess melt cannot cancel new snow.
If GEFS starts too shallow and then stays flat, the added depth can persist.

Skip the observational correction if any member lacks a valid start,
coverage falls short, units are unverified or the service is unavailable. A successful
adjustment keeps `sde_raw_mm` beside `sde` in representative Parquet files.
Check `snow_initialization` in the per-init `run.json` for status, depth,
stations and times. Plots, inference, weather export and CASE use the same
adjusted series before their usual clipping and rounding. As before, the
first ozone and exported weather row lacks solar and is empty. The anchor
itself is visible in the representative snow file.

Use `CLYFAR_INITIALISE_SNOW=0` to disable the request. Retries inherit the
scheduled choice. Direct or explicitly dated runs default to the GEFS starting depth.
The replay launcher disables the request. Cached inference uses the stored
series once. A later query can include reports received after the original
issue, so use retained inputs to reproduce a particular forecast.

### Snow at the grid change

For fresh GEFS runs, request the 0.5° snow field at +240 h as well as the
0.25° field. Keep the fine-grid value at that time, with any station
adjustment applied. Advance it to +246 h using the difference between the
+246 h and +240 h coarse-grid depths. Continue with coarse-grid changes and
the same zero floor. This prevents a spatial sampling difference from
appearing as accumulation or melt, including when station coverage is poor.
It does not correct subsequent mountain contamination of the coarse grid.

The extra field uses the same mask and quantile as the subsequent coarse
fields. Retain `coarse_snow_240_mm` as a Parquet attribute and one +240 h
row. Without a valid overlap, retain the ordinary transition for that
member. See `snow_initialization.grid_transition` for the count corrected
and fallback member names. An invalid ensemble start disables both
adjustments when observations are requested. See
[issue 8](https://github.com/Bingham-Research-Center/clyfar/issues/8).

### Fuzzy simulation state

Reset the scikit-fuzzy simulation before each member. Its default cache
flush clears the term memberships on every thousandth distinct input
before Clyfar can read them. A single member has at most 104 inference
steps in the operational forecast. Resetting preserves the rules and
prevents the missing category rows. A valid all-zero activation still has
no area and therefore no ppb estimate.

## 1.0.7 on December 1, 2026

All four operational initialization records for December 1 identify
[`75b840b`](https://github.com/Bingham-Research-Center/clyfar/commit/75b840ba4747c9b39540ac1152356c93be65f3d4).
Use that exact producer with archived inputs for the v1 system description.
The earlier `v1.0.7` tag predates several packaging and publication changes.
The four-input control used raw GEFS snow and local-hour persistence beyond
+240 h for solar. It maps a pure background activation to a symmetric
20/30/40/50 ppb trapezoid with an area median near 35 ppb.

For the [five-winter evaluation](../verif/README.md), record the actual
producer and input provenance for each case. Keep 1.0.8 adjustments and
experimental ppb mappings separate from the control.
