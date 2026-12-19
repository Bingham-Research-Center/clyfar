# Operational Clyfar

Cron runs from `~/gits/clyfar`. Develop in a separate worktree. Preserve
accepted behaviour unless the task authorizes a change.

## Before changing or deploying

- Read the [runbook](HIBERNATION.md), [test guide](docs/TESTING.md) and
  [storage guide](docs/STORAGE-GUIDE.md). Use the [README](README.md) for
  environment setup and the upload-disabled smoke. On CHPC run tests,
  forecasts and plots on Slurm. Run `env PYTHONPATH=. pytest -q` in
  `clyfar-nov2025` with external caches.
- Check branch, HEAD, local edits, queue and same-init retries before
  switching the live revision. A completed job can have submitted a retry.
  Verify the deployed tree against the tested commit. Match `__version__`
  to the annotated `vX.Y.Z` tag. Version FIS and Ffion separately.
- Read [experiments](docs/EXPERIMENTS.md) and [release methods](docs/RELEASES.md)
  before changing forecasts. Preserve the December 1 system for the v1 paper
  and five-winter evaluation. Test added complexity against it for v2.
  Run the 1.1.0 seasonal ppb pilot only on `exp/background/dev-pilot` in
  another worktree with archived inputs. Send its paired file only to
  www.basinwx.dev. Keep it out of cron, CASE, Ffion and operational prefixes.

## Trace a cycle

- Follow `../brc-data-ops/cron/run_clyfar_submit.sh` → `scripts/submit_clyfar.sh`
  → `run_gefs_clyfar.py`. Preserve spawn guards, submit-time anchoring,
  retry identity and cache locks. For late files check source times,
  `nwp/fetch.py`, worker exits and `gefs_input_gaps` before changing clocks.
- Inputs live in `preprocessing/`, rules in `fis/v0p9.py`. Scheduled
  `fis/ozone_memory.py` adjusts strengths before ppb and daily maxima.
  Compare the same run’s `raw_fis/` and `parquets/`.
- `scripts/push_clyfar_products.py` publishes from the dated archive.
  `scripts/run_llm_stage.sh` builds the CASE and runs bundled Ffion.
  Use `scripts/run_llm_outlook.sh` for a retained CASE. Check the separate
  Ffion tabs schedule against the same initialization.
- Verify Slurm state, `.out`, `.err`, `run.json`, member timestamps, export
  and LLM markers, receipts and served products on **each** host.

## Keep work in the right place

- Keep outputs, CASE data, logs and caches outside the checkout. Preserve
  tracked `data/geog/`. Separate static inputs, derived files and Herbie
  caches. Bound NFS inventories and stage large moves by same-filesystem
  rename before resumable transfer.
- For `scripts/run_winter_replay.py`, inspect logs, manifests, quicklooks and
  `ledger.csv`. Resume only from ledger `SUCCESS` or
  `validated, ledger updated, cache cleanup complete`.
- Keep producer code, contracts, templates, static lookups and maintained docs
  here. Put run reports in `../ceidwad` and research notes in `../brc-knowledge`.
  Exclude dated handoffs, case artifacts and roadmaps.
- `../preprint-clyfar-v0p9` owns the paper. `../preprint-clyfar-v0p9-five-winter`
  owns reducers, adapters, campaigns, scores and figures. Retain
  `eval/daily-verification-contract` as migration input. Review ops fixes separately.
  Pin the exact [scorecard source](verif/README.md).
- [Ownership](docs/project_overview.md) covers Ffion, `../brc-tools` transport
  and `../ubair-website` ingestion and display. Use Uinta for geography and
  meteorology, Uintah for civic or human entities.
