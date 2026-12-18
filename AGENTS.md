# Operational Clyfar

Preserve accepted behaviour unless the task authorizes a change. This checkout
feeds cron. Develop in a separate worktree and check the Slurm queue, retries,
branch and local edits before switching the live revision.

## Science boundary

Read [the experiment and publication plan](docs/EXPERIMENTS.md) before
changing the forecast. Preserve the December 1 system for the v1 preprint
and five-winter evaluation. Test added complexity against that benchmark
for the v2 paper. Run the 1.1.0 seasonal ppb comparison only from
`exp/background/dev-pilot` in a separate worktree with archived inputs.
Its paired file goes to www.basinwx.dev alone. Keep it out of cron,
CASE, Ffion and operational prefixes.

## Start here

- [Runbook](HIBERNATION.md) and [README](README.md) cover cron, smoke runs and
  publication. [Release methods](docs/RELEASES.md) distinguishes the December 1
  paper baseline, operational adjustments and replay defaults.
- [Tests](docs/TESTING.md) and [storage](docs/STORAGE-GUIDE.md) apply to every
  change. Use [the index](docs/README.md) for deeper references.
- Follow a cycle from `../brc-data-ops/cron/run_clyfar_submit.sh` through
  `scripts/submit_clyfar.sh` and `run_gefs_clyfar.py`. Representative inputs
  live in `preprocessing/`, rules in `fis/v0p9.py`. Scheduled ozone memory
  in `fis/ozone_memory.py` adjusts strengths before ppb and daily maxima.
  Compare `raw_fis/` and `parquets/` in each run. Preserve spawn guards,
  init anchoring, retry identity and `nwp/` cache locks. For late files,
  check source times, `nwp/fetch.py`, worker exits and `gefs_input_gaps`
  before changing the clock.
- `scripts/push_clyfar_products.py` owns the scheduled export.
  `scripts/run_llm_stage.sh` runs bundled Ffion. For a retained CASE use
  `scripts/run_llm_outlook.sh`. The separate Ffion tabs schedule checks the
  exact expected init. Review both schedules together.
- Check `.out`, `.err`, `run.json`, member timestamps, export and LLM markers,
  and receipts on each host. A completed Slurm job can have queued a retry.

## Work safely

- On CHPC run tests, forecasts and plots via Slurm. Activate with
  `source ~/software/pkg/miniforge3/etc/profile.d/conda.sh && conda activate clyfar-nov2025`.
  Use `env PYTHONPATH=. pytest -q` and the README upload-disabled smoke.
- Keep outputs, caches, CASE data, logs and Matplotlib state outside Git and
  the checkout. Preserve tracked `data/geog/`. Avoid recursive NFS inventories.
  Classify static data, derived files and Herbie caches separately before cleanup.
  Stage large output moves by same-filesystem rename and resumable transfer.
- For `scripts/run_winter_replay.py`, inspect exact logs, manifests, quicklooks
  and `ledger.csv`. Resume only from ledger `SUCCESS` or
  `validated, ledger updated, cache cleanup complete`.
- Use Uinta for geography and meteorology, Uintah for civic or human entities.

## Ownership

- Keep producer code, contract tests, templates, static lookups and maintained
  docs here. Send run reports to `../ceidwad` and research notes to
  `../brc-knowledge`. Exclude dated handoffs, case artifacts and roadmaps.
- `../preprint-clyfar-v0p9` owns the v1 system paper.
  `../preprint-clyfar-v0p9-five-winter` owns seasonal reducers, adapters,
  campaigns, scores and figures. Keep `eval/daily-verification-contract` as
  migration input. Review operational fixes separately.
- [Verification](verif/README.md) routes to the versioned scorecard in
  `../manuscripts/forecast-verification-scorecard/docs/clyfar-scoring.md`.
  Pin the exact source. [Project overview](docs/project_overview.md) covers
  Ffion and experiment boundaries. Shared transport lives in `../brc-tools`
  and ingestion and display in `../ubair-website`.
