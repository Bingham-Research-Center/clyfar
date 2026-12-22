# Clyfar Freeze and Hibernation Runbook
Updated 2026-12-22

This repository is the maintenance-frozen Clyfar implementation. It preserves
the accepted forecast, replay, export, and Ffion paths without serving as a home
for new experiments, event studies, generated artifacts, or broad roadmaps.

## Frozen baseline

- See the [README](README.md) for the producer version. [Release methods](docs/RELEASES.md)
  cover ozone memory, solar, snow and the December 1 control. Check
  `ozone_memory.method` in `run.json` and the 31 `raw_fis/` tables.
  Mode 3 uses `light_limited_activation_v2` with the previous hour’s
  `:42` UTC `ozone_week` file. Verify the issue time, digest, station
  values and age in `observed_start`. When `fallback_to_mode_1` is true,
  inspect `observed_start.status` and the `brc-data-ops` ozone-week feed.
  Expect `asymmetric_activation_v1` in that case. Never replace a missing
  edition with a later snapshot. To restore the 1.0.11 treatment set
  `CLYFAR_OZONE_MEMORY=1` before submission. Mode 0 bypasses memory.
- Current Ffion bundle/tag line: `ffion-v1.1.4`.
- The exact checked-out revision is always `git rev-parse HEAD`; do not copy a
  mutable SHA into operational data without also recording the working-tree
  state.
- Keep maintenance fixes narrow and tested. Document any change to guidance. Science
  or feature work requires explicit authorization and belongs on a separate
  branch or in the appropriate sibling repository.

## Seasonal operations state

The full winter ozone job and the plots-only GEFS job have separate cron
entries. They can share a schedule and write products for the same
initialization. Check both before changing either.

```bash
crontab -l | rg -n 'run_clyfar_submit|submit_ffion_tabs|submit_(clyfar|gefs_plots)\.sh'
```

A leading `#` disables an entry. Check the cron host and its time zone.
On CHPC, `../brc-data-ops/cron/run_clyfar_submit.sh` gates submissions to
04:15, 10:15, 16:15 and 22:15 UTC. Clyfar subtracts 4 h 30 min from Slurm
submission time and rounds down to the previous six-hour cycle. Those slots
therefore select 18Z the previous day, then 00Z, 06Z and 12Z. The independent
`submit_ffion_tabs.sh` expects those same initializations 40 minutes later.
Check GEFS availability through +384 h before moving either schedule.
Observations, road forecasts and HRRR each have their own cadence.

### Diagnosing a late forecast

These slots target a run **10 h 15 min old** by construction. Moving the
cutoff to 4 h 15 min would advance the target by a full cycle. In a sample
of twelve December 15–17, 2026 cycles the final required AWS files appeared
6 h 31 min to 7 h 32 min after initialization. At +4 h 12 min a spot check
found f003 but no f384 on AWS, NOMADS, Google or Azure. Check the current
distribution before changing either schedule.

1. Compare the intended UTC cycle, submit time, job start, export, each host's
   receipt and the separate Ffion markers. Queue delay and narrative timeouts
   have different remedies from missing source files.
2. Check object and index timestamps for both grids, members and leads.
   Inspect the specific field retry messages, worker exits, watchdog, exit 75
   and `gefs_input_gaps`. Retain the same init across retries.
3. To test an earlier slot, first log availability without publishing from
   +8 h 15 min for the explicit intended cycle. Require data and readable
   indexes through f384 for all 31 members, then measure actual completion
   and time left for Ffion in an isolated trial. Keep the existing slot as
   fallback. Plan a joint schedule change with duplicate and skipped cycle
   checks for both producers if the observations support it.

## Check the weather charts

On each host compare `/api/weather-forecast/gefs` and
`/api/weather-forecast/gefs/members` with the same initialization in
`~/basinwx-data/clyfar/basinwx_export/forecast_gefs_weather_*.json`.
Match the run, member names, timestamps, units and 31 series. Open
`/forecast_weather?view=forecasters#gefs-ensemble` and check the displayed
run. Both the shaded band and the individual lines come from JSON.

- **Solar.** The native chart has 105 times. Hour zero is empty. Up to hour 240
  a three-hour average alternates with the full six-hour average. After
  hour 240 only six-hour averages remain. Compare the peaks using only
  six-hour boundaries on both sides. The shorter daytime window can
  capture a higher peak. Inspect `solar_estimated_hours` on the member’s
  representative solar Parquet. Hours 243, 249, …, 381 are expected
  midpoints outside the chart. An estimated multiple of six means that
  native window was unavailable. In 1.2.0 a viewer may instead draw 129
  three-hour points from `solar_3h`. Compare pairs of values in each
  member to its native six-hour mean, allowing for integer rounding.
  Check `fallback_window_ends_h` separately. A half-window shape is an
  estimate and an absent full window has no measured total.
- **Snow.** Check `snow_initialization` in `run.json`, then `sde_raw_mm`,
  adjusted `sde` and `coarse_snow_240_mm` on each representative snow
  table. The first chart point is blank even with a station anchor.
  After the grid change compare the coarse-grid difference with the
  adjusted change, allowing for the zero floor. The JSON uses rounded mm.
  Forecasters see inches. See [release methods](docs/RELEASES.md).

## Safe resume

1. Verify the checked-out commit, local edits, environment and external product
   roots on the cron host. Back up the crontab before an approved change.
2. Run the upload-disabled compute-node smoke in [README.md](README.md).
   Check the member files and initialization. A smoke covers only part of a cycle.
3. Keep the legacy plots-only entry disabled. It uploads the five GEFS PNGs
   that the seasonal exporter now keeps on disk. The weather page uses the
   GEFS percentile and member JSON. At season end, check those products on
   both hosts when handing off to the year-round GEFS producer. Read back
   the live entries after a seasonal schedule change.
4. For the first two cycles match the initialization across the job’s `.out` and
   `.err`, `STATUS_FORECAST_EXPORT`, `STATUS_LLM_STAGE`, and the per-host
   upload receipts. Retries and downstream warnings can accompany a clean
   Slurm exit. Match `clyfar_version` and `snow_initialization` in
   `<init>_run/run.json` to the log. For observed starts verify raw and
   adjusted snow at f000 and check for missing native late solar leads in
   `solar_estimated_hours` (multiples of six).
5. On both www.basinwx.dev and www.basinwx.com inspect `/api/health`,
   `/api/monitoring/freshness`, and the corresponding files under
   `/api/filelist/forecasts`, `/api/filelist/images` and
   `/api/filelist/llm_outlooks`. Open the expected files for that init.
   Check the human Ozone Alert separately with the duty forecaster.

## Logs and recovery

Start with `~/logs/clyfar_submit.log`, then
`~/logs/basinwx/clyfar_<jobid>.out` and `.err`. Follow any retry job IDs.
For older jobs see [log rotation](https://github.com/Bingham-Research-Center/brc-data-ops#logs).
Check `~/logs/ffion/submissions.log`, `~/logs/ffion/slurm-<jobid>.log`
and `~/logs/basinwx/push_receipts.jsonl`. Match both `describes.gefs`
and `describes.clyfar` in `/api/llm-forecasts/latest` to the charts.

For 1.2.1, interpret the final job in the same-init chain as follows.

| Slurm exit | What to check |
| --- | --- |
| 0 | Look for another retry ID first. Otherwise verify forecast and outlook markers, receipts and both sites. |
| 1 with `ALERT_INIT_ANCHOR_FAILED` | Neither the controller nor accounting supplied a valid submit time. Recover the intended cycle from the UTC slot. Preserve snow and memory settings on an explicit retry. |
| 20 | Export failed. The wrapper skipped the outlook. Inspect the dated tables, export errors and per-host receipts. Recover the forecast first. |
| 21 | The forecast export succeeded. Inspect CASE, validator, PDF and individual upload markers. Reuse a validated pair for a transport failure. |
| 75–79 | GEFS remained unavailable or processing failed after bounded retries. Check missing leads and any external retry supervisor. |

The cron caller supplies two 1,500-second outlook attempts. These run
after forecast delivery. Avoid repeating GEFS on a narrative failure.
For a failed CASE sync, verify all 96 files with the same initialization
and member identities. Run `scripts/sync_case_from_local.py` with
`--require-ensemble --overwrite` in an isolated CASE root before a
reviewed recovery. A missing historical cycle is optional.
When checking a slot near log rotation, include `clyfar_submit.log-*`.
The experimental background comparison is dev-only. An absent comparison
on production does not require a forecast retry.

For a forecast-only retry, inspect the archived producer and files first.
In a compute allocation use the same revision and initialization. Rehearse
to a fresh directory with uploads disabled.

```bash
check_dir=$(mktemp -d "/scratch/general/vast/$USER/clyfar-check.XXXXXXXX")
python scripts/push_clyfar_products.py --init "${INIT:?set INIT to YYYYMMDDHH}" --only forecasts \
  --require-ensemble --no-upload --export-dir "$check_dir"
```

Omitting `--no-upload` publishes. An `--only images` retry excludes
outlooks. An `--only llm_outlooks` retry selects the exact CASE’s PDF
and Markdown. If the forecast changed, review the matching CASE,
outlook, tabs and website caches before reissuing anything.

## Frozen-repo boundaries

- Runtime output and caches follow `docs/STORAGE-GUIDE.md`; none belong in this
  checkout.
- During checkout cleanup, separate derived outputs from regenerable caches.
  Move reviewed outputs to an explicit recovery/archive root, but do not copy a
  deep Herbie cache across filesystems merely to preserve it; use the bounded
  cleanup procedure in `docs/STORAGE-GUIDE.md`.
- Durable run reports and task cards belong in `../ceidwad`.
- Manuscript material belongs in `../preprint-clyfar-v0p9`.
- Research notes and event context belong in `../brc-knowledge`.
- Historical repository material remains recoverable from Git history and
  should not be reintroduced as an in-tree archive.

Approved evaluation, extraction, or tuning work starts in a separate branch
and worktree from one exact, annotated baseline tag. Keep one scientific
treatment per branch and keep its generated data outside the checkout. The
stable ownership, compatibility, and provenance contracts for those lanes are
summarised in `docs/project_overview.md`.
