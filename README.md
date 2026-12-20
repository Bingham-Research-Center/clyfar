# Clyfar

Clyfar forecasts winter ozone in Utah’s Uinta Basin. For each of 31 GEFS
members, it reduces snow depth, wind, pressure and sunlight to Basin values.
Fuzzy rules give the support for four ozone categories. Scheduled runs carry
that support forward within each member before calculating ppb and daily
maxima. A category’s support is a possibility. A threshold share is the
fraction of reporting members whose daily maximum p50 exceeds the threshold.

**Clyfar 1.2.0** (review candidate) uses FIS `v0p9` and bundled Ffion 1.1.4.
[Release methods](docs/RELEASES.md) cover the solar estimates, observation-start
trial, input adjustments and rollback. [Scenario Q&A](docs/SCENARIOS.md)
explains the two trees, group 0 and dated counts. The scheduled memory
setting and established scenario assignments remain the controls.

[Daily maximum ozone forecast](https://www.basinwx.com/forecast_air_quality) ·
[GEFS weather charts](https://www.basinwx.com/forecast_weather?view=forecasters#gefs-ensemble) ·
[Operator runbook](HIBERNATION.md)

## Follow one forecast

| Stage | Entry point | Check |
| --- | --- | --- |
| Forecast | `scripts/submit_clyfar.sh` → `run_gefs_clyfar.py` | The initialization’s `run.json`, representative inputs, `raw_fis/` and `parquets/` |
| Publish | `scripts/push_clyfar_products.py` | 64 ozone and scenario JSON files plus 32 weather JSON files on each host |
| Outlook | `scripts/run_llm_stage.sh` | Local CASE, validated Markdown and PDF |
| Short text | `brc-data-ops/cron/submit_ffion_tabs.sh` | Separate Ffion job matching the same GEFS and Clyfar initialization |

The weather JSON retains native snow and solar. After hour 240 GEFS
changes grids and supplies only six-hour means for solar. A compatible
viewer can use the separate three-hour display series. Compare the original
six-hour windows on both sides of the change when checking GEFS itself. Snow depth starts from station reports when available and
uses changes on the same grid across the transition. See the
[weather checks](HIBERNATION.md#check-the-weather-charts) for a suspected stale chart.

## Test on CHPC

Work in a separate worktree. For an offline check inside a Slurm allocation,
activate the maintained environment and keep test state outside the checkout.

```bash
source ~/software/pkg/miniforge3/etc/profile.d/conda.sh
conda activate clyfar-nov2025
export PYTHONDONTWRITEBYTECODE=1
export MPLCONFIGDIR="${TMPDIR:-/tmp}/clyfar-mpl-$SLURM_JOB_ID"
env PYTHONPATH=. pytest -q -p no:cacheprovider tests/test_versioning.py tests/test_storage_defaults.py
```

From the worktree root, submit a two-member smoke test. It fetches GEFS
inputs, disables uploads and writes to
`/scratch/general/vast/$USER/clyfar/smoke/<jobid>/`. Set the account and
partition on `sbatch` if needed.

```bash
mkdir -p ~/logs/basinwx
CLYFAR_OZONE_MEMORY=0 sbatch docs/slurm/clyfar_test.sbatch 2024010100
CLYFAR_OZONE_MEMORY=1 sbatch docs/slurm/clyfar_test.sbatch 2024010100
```

Check both jobs’ `clyfar_smoke_<jobid>.out` and `.err` under
`~/logs/basinwx/`, then compare the two [smoke outputs](docs/TESTING.md).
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
