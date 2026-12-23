# Clyfar

**Clyfar 1.2.2** forecasts winter ozone in Utah’s Uinta Basin using
31 GEFS members. Each member supplies representative snow depth, wind,
pressure and sunlight to FIS `v0p9`. Daily maxima are computed in local
time. A category value expresses fuzzy support. A threshold share counts
reporting members whose daily maximum p50 exceeds the threshold.

[Daily maximum ozone forecast](https://www.basinwx.com/forecast_air_quality) ·
[GEFS weather charts](https://www.basinwx.com/forecast_weather?view=forecasters#gefs-ensemble) ·
[Operator runbook](HIBERNATION.md)

## What changed in 1.2.2?

The outlook is written by Opus at `xhigh` effort, named in
`LLM-GENERATE.sh`. Until now the effort followed the operator’s
`~/.claude/settings.json`. `LLM_MODEL` and `LLM_EFFORT` override them for
one run. The forecast, its files and the timing are unchanged.

## What changed in 1.2.1?

The scheduled job recovers the original submission time from Slurm
accounting if needed. On the last retry, missing GEFS hours remain on
the time axis with gaps. An export failure stops the outlook. Slurm
exit 20 means export failed and 21 means the forecast was exported but
the outlook failed. Check the [recovery steps](HIBERNATION.md#logs-and-recovery)
before retrying either stage. The forecast rules and timing are unchanged.

## What changed in 1.2.0?

- **Ozone.** Scheduled runs use the median of recent station observations
  as a starting constraint and limit subsequent increases by available
  sunlight. An unusable snapshot automatically restores the 1.0.11
  memory method for that run. Check `ozone_memory.method`, `observed_start`
  and `fallback_to_mode_1` in `run.json`. [Methods and rollback](docs/RELEASES.md)
  describe the provisional rate, station screen and below-background offset.
- **Solar.** The weather export includes three-hour means for the chart.
  After hour 240 it estimates the shape within each six-hour interval
  from the same member’s earlier days. Native weather and the forecast
  cadence are preserved. [Check the transition](HIBERNATION.md#check-the-weather-charts).
- **Scenarios.** The [clustering Q&A](docs/SCENARIOS.md) explains why
  members with similar peaks on different dates can form different
  branches. The optional tree sets strict background runs aside as group 0,
  then compares cuts into two through five branches. The established
  assignments still feed bundled Ffion 1.1.4.

## Follow one forecast

| Stage | Entry point | Check |
| --- | --- | --- |
| Forecast | `scripts/submit_clyfar.sh` → `run_gefs_clyfar.py` | The initialization’s `run.json`, representative inputs, `raw_fis/` and `parquets/` |
| Publish | `scripts/push_clyfar_products.py` | 64 ozone and scenario JSON files plus 32 weather JSON files on each host |
| Outlook | `scripts/run_llm_stage.sh` | Local CASE, validated Markdown and PDF |
| Short text | `brc-data-ops/cron/submit_ffion_tabs.sh` | Separate Ffion job matching the same GEFS and Clyfar initialization |

Run the scheduled wrapper without a date for the normal cycle. It uses
Slurm submission time to choose the GEFS initialization. Retries inherit
that initialization and the selected memory mode. Direct Python runs,
explicitly dated submissions and winter replay default to memory off.
To reproduce the scheduled ozone treatment on retained inputs set
`CLYFAR_OZONE_MEMORY=3` and `CLYFAR_OZONE_SNAPSHOT=auto` or provide the
archived file path. Use isolated roots and disable uploads as described in
the [test guide](docs/TESTING.md#full-retained-cycle).

## Test on CHPC

Work in a separate worktree. For an offline check inside a Slurm allocation,
activate the maintained environment and keep test state outside the checkout.

```bash
source ~/software/pkg/miniforge3/etc/profile.d/conda.sh
conda activate clyfar-nov2025
export PYTHONDONTWRITEBYTECODE=1
export MPLCONFIGDIR="${TMPDIR:-/tmp}/clyfar-mpl-$SLURM_JOB_ID"
env PYTHONPATH=. pytest -q -p no:cacheprovider
```

From the worktree root, submit paired two-member control runs. Each
fetches GEFS inputs, disables uploads and writes to
`/scratch/general/vast/$USER/clyfar/smoke/<jobid>/`. Set the account and
partition on `sbatch` if needed.

```bash
mkdir -p ~/logs/basinwx
CLYFAR_OZONE_MEMORY=0 sbatch docs/slurm/clyfar_test.sbatch 2024010100
CLYFAR_OZONE_MEMORY=1 sbatch docs/slurm/clyfar_test.sbatch 2024010100
```

Check both jobs’ `clyfar_smoke_<jobid>.out` and `.err` under
`~/logs/basinwx/`, then compare the two [smoke outputs](docs/TESTING.md).
For the scheduled path, run the [retained-cycle test](docs/TESTING.md#full-retained-cycle)
with a matching ozone snapshot and repeat with a missing snapshot.
See [environment setup](docs/setup_conda.md) for a new installation.

## Other workflows

- **Operations.** [Runbook](HIBERNATION.md) covers cron, retries and delivery.
  The winter job supplies GEFS JSON. Keep the plots-only job disabled.
  `scripts/push_gefs_weather.py` can build weather JSON outside ozone season.
- **Retained CASE.** Set `CLYFAR_JSON_TESTS_ROOT` and run
  `scripts/run_llm_outlook.sh YYYYMMDDHH` on Slurm. Upload is opt-in.
- **Winter replay.** Use `scripts/run_winter_replay.py` and resume from the
  validated ledger. Follow the [storage guide](docs/STORAGE-GUIDE.md).
- **Research.** The [experiment plan](docs/EXPERIMENTS.md) pins the December 1
  paper and five-winter control. The seasonal 1.1.0 comparison remains
  dev-only. [Verification](verif/README.md) identifies the scorecard.
- **Maintenance.** Start with [AGENTS.md](AGENTS.md), the [test guide](docs/TESTING.md)
  and the [documentation index](docs/README.md).
