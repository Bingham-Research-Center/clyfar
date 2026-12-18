# Clyfar

Clyfar forecasts winter ozone in Utah’s Uinta Basin. For each GEFS ensemble
member, it reduces snow, pressure, wind and sunlight to basin values, then
applies fuzzy rules to estimate which ozone categories are possible. The
operational release is **Clyfar 1.0.10** with FIS `v0p9` and bundled Ffion
1.1.4. Scheduled forecasts give each member memory of earlier ozone
possibilities. Heatmaps and ppb use the same adjusted strengths at each
time. See [release methods](docs/RELEASES.md) for the timing assumptions,
raw output, rollback, GEFS changes and the December 1 paper baseline.

## Why keep Clyfar?

Its four inputs make a forecast traceable and let Ffion work with small
member series. Keep it as a benchmark and measure whether added complexity
earns its cost in skill, timeliness and forecaster use. A precise null result
can save needless complexity. A robust gain can justify a more elaborate model.

**[Experimental 1.1.0 and the three papers](docs/EXPERIMENTS.md)** explains
the dev-only seasonal background comparison and the evidence required for
release. Describe the December 1, 2026 system first, evaluate that frozen
system over five winters, then test each change on the way to v2. Keep the
[dev pilot](https://github.com/Bingham-Research-Center/clyfar/blob/exp/background/dev-pilot/docs/BACKGROUND-PILOT.md)
in its own CHPC worktree.

## Follow one forecast

| Step | Where to look | What comes out |
| --- | --- | --- |
| Forecast on CHPC | `scripts/submit_clyfar.sh` calls `run_gefs_clyfar.py` | Member-level parquet and figures for one initialization |
| Publish the forecast | `scripts/push_clyfar_products.py` | BasinWx JSON, images and local CASE inputs for Ffion |
| Generate the outlook | `scripts/run_llm_stage.sh` | Ffion text and PDF linked from BasinWx |

Keep the legacy plots-only job, `scripts/submit_gefs_plots.sh`, disabled.
The weather page reads the GEFS percentile and member JSON. Observations,
HRRR and road feeds have their own schedules. A fresh map on the website
tells you about that feed only.

## First steps on CHPC

In a Slurm allocation, activate the maintained Python environment and run a
small offline test of the version and output-path configuration.

```bash
source ~/software/pkg/miniforge3/etc/profile.d/conda.sh
conda activate clyfar-nov2025
env PYTHONPATH=. pytest -q tests/test_versioning.py tests/test_storage_defaults.py
```

For a two-member forecast smoke test, use a compute allocation. This command
can fetch GEFS inputs and writes to an external run root.

```bash
CLYFAR_ENABLE_UPLOAD=0 LLM_SKIP_UPLOAD=1 scripts/run_smoke.sh 2024010100
```

For a new environment, start with [environment setup](docs/setup_conda.md).
For seasonal startup, follow the [operator runbook](HIBERNATION.md). It covers
cron, the Slurm logs and checking the same forecast on both website hosts.

**Logs on CHPC.** Each forecast job writes `~/logs/basinwx/clyfar_<jobid>.out` and
`.err`. Nothing is deleted, but a weekly job in `brc-data-ops` gzips the ones older
than 30 days where they lie: read an old one with `zless` or `zgrep`. The submit log
(`~/logs/clyfar_submit.log`) is set aside weekly as `clyfar_submit.log-YYYYMMDD` and
26 weeks are kept. How it works:
[brc-data-ops README, "Logs"](https://github.com/Bingham-Research-Center/brc-data-ops#logs).

`scripts/push_gefs_weather.py` writes the GEFS weather JSON for the website without
an ozone run, for the months the forecast is paused. `brc-data-ops` schedules it.

## Find the right workflow

- **Historical replay** uses `scripts/run_winter_replay.py`. Resume from the
  validated ledger. Paths, retention and cache policy are in the
  [storage guide](docs/STORAGE-GUIDE.md).
- **Ffion for an existing case** uses `scripts/run_llm_outlook.sh YYYYMMDDHH`.
  Set `CLYFAR_JSON_TESTS_ROOT` to the CASE root. Upload is opt-in for this wrapper.
- **Forecast verification** starts with the [producer field map and scorecard handoff](verif/README.md).
- **Development** starts with [AGENTS.md](AGENTS.md), the [test guide](docs/TESTING.md)
  and the [maintained references](docs/README.md).
