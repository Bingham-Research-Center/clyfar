# Clyfar release methods

The [1.1.0 seasonal background comparison](EXPERIMENTS.md) runs separately
on archived members and has no effect on these releases.

## 1.0.11

[PR 36](https://github.com/Bingham-Research-Center/clyfar/pull/36) limits
`days_11_15` to positions 11–15 of the existing daily axis. A shorter
forecast contributes only dates it has. Missing dates keep their positions.
An unavailable block is JSON `null`. The three weights remain 0.55, 0.30
and 0.15, renormalised over available blocks within each member.

Later dates still count towards strict background selection and the active
window for clustering distances. The corrected profile can change severity
ordering, labels and singleton evidence. Summed support for overlapping
categories can exceed one. Use the member counts for threshold shares.
This patch leaves the FIS, ozone memory, GEFS reductions and daily maxima
unchanged. [Issue 14](https://github.com/Bingham-Research-Center/clyfar/issues/14)
tracks the wider evaluation of clustering.

The producer writes `<init>_run/parquets/` directly from the run’s frames
and refreshes the shared latest copies from that archive. Scheduled export
requires all 31 members in the dated archive. It checks the initialization,
increasing timestamps, five weather fields and daily ozone maxima against
the same member’s native table. The final retry can still carry gaps.

Weather percentiles share time alignment and quantile calculation. Empty
hours remain null. The export stage reports incomplete primary delivery
of forecast JSON, images or outlooks. Mirrors remain best effort. Check
receipts on both hosts even after a successful Slurm exit.

For a full rollback, check the queue and retries first and restore the
annotated `v1.0.10` tree for the next cycle. The ozone-memory switch
alone has no effect on the scenario time blocks.

## 1.0.10

### Ozone memory

[Issue 31](https://github.com/Bingham-Research-Center/clyfar/issues/31)
identified abrupt increases when weather became favourable. Keep the four
inputs, six rules, category membership functions and output universe of
`fis/v0p9.py`. The scheduled product now has a temporal step after rule
activation. It operates independently within each GEFS member and forecast
initialization. There is no observed ozone anchor or state from an earlier
issue.

For each valid time let R be the four raw category strengths and P the
previous effective strengths. Let S be the same representative shortwave
flux in W/m² that the FIS saw. Over Δt hours compute

```text
L = clip(S / 500, 0, 1)
w = 2 ** (−Δt × ((1 − L) / 24 + L / 3))
B = w × P + (1 − w) × R
background = max(R_background, B_background)
moderate, elevated, extreme = min(R, B) for each of these categories
```

At 500 W/m² or more, half the difference closes in three hours. In
darkness this takes 24 hours. Use the elapsed time across the switch
to six-hour leads. Evidence for clearance takes effect immediately.
A pure background row passes through. The first supported row starts
from the raw forecast. A missing or all-zero activation or missing solar
breaks the sequence. Leave the original row intact.

These are unnormalised effective possibilities. Clip the existing ozone
trapezoids to these heights, aggregate by maximum and compute area p10,
p50 and p90 once from that effective curve. Do not smooth ppb again.
The website heatmaps and ppb scenarios take separate componentwise
maxima over a Mountain day. Their peaks can occur at different hours.
Use the same adjusted members for clustering, member shares over the
thresholds, CASE and Ffion.

The time scales are provisional operational choices. This method makes
overnight buildup slower and can reduce or delay real peaks. It does
not impose a maximum growth rate. A single active category can give a
similar area median at very different activation strengths. GEFS
shortwave windows can overlap. This treatment leaves those inputs alone.
Evaluate onset, peak and clearance separately against the unchanged
December control before making skill claims.

### Reproduction and rollback

The scheduled wrapper sets `CLYFAR_OZONE_MEMORY=1` and passes it to
same-init retries. Direct Python, explicitly dated jobs and the smoke
default to 0. Winter replay forces 0. Use 1 explicitly to reproduce
operations from retained representative inputs with `--no-gefs`. Use
an isolated output root and disable uploads. The control comparison
must use those same inputs.

Check `ozone_memory` in the initialization's `run.json`. When enabled,
`raw_fis/<member>_df.parquet` beside it holds the original native results.
`parquets/` holds the forecast actually used downstream. Setting
`CLYFAR_OZONE_MEMORY=0` before submission bypasses this step. Check for
outstanding retries first. Restoring the flag affects subsequent runs
only. Reissuing an existing initialization also requires refreshing the
BasinWx chart cache and matching the outlook and tab text.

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
