# Clyfar Freeze and Hibernation Runbook
Updated 2026-12-18

This repository is the maintenance-frozen Clyfar implementation. It preserves
the accepted forecast, replay, export, and Ffion paths without serving as a home
for new experiments, event studies, generated artifacts, or broad roadmaps.

## Frozen baseline

- Clyfar source version `1.0.10`. [Release methods](docs/RELEASES.md)
  covers ozone memory, solar, snow and the December 1 control. Check
  `ozone_memory.enabled` in `run.json` and the 31 `raw_fis/` tables.
  To turn off memory set `CLYFAR_OZONE_MEMORY=0` before submission.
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
4. For the first cycle match the initialization across the job’s `.out` and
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
