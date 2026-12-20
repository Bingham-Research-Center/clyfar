# Operational Clyfar

Cron runs from `~/gits/clyfar`. Develop in a separate worktree. Preserve
accepted behaviour unless the task authorizes a change.

## Release checklist

1. Read the [runbook](HIBERNATION.md), [tests](docs/TESTING.md) and
   [storage guide](docs/STORAGE-GUIDE.md). On CHPC run tests, forecasts
   and plots on Slurm in `clyfar-nov2025` with external caches.
   Follow the [README](README.md#test-on-chpc) for `env PYTHONPATH=. pytest -q`
   and the upload-disabled controls. Exercise the scheduled ozone path
   on a retained cycle with both an eligible and a rejected snapshot.
2. Check branch, HEAD, local edits, queue and same-init retries before
   switching the live revision. A completed job can have submitted a retry.
   Verify the deployed tree against the tested commit. Match `__version__`
   to the annotated `vX.Y.Z` tag. Version FIS and Ffion separately.
3. Verify the first two cycles using the [runbook](HIBERNATION.md#safe-resume).
   Check Slurm, both logs, member timestamps, export and LLM markers,
   upload receipts and served products on **each** host.

## Trace a cycle

- Follow `../brc-data-ops/cron/run_clyfar_submit.sh` → `scripts/submit_clyfar.sh`
  → `run_gefs_clyfar.py`. Preserve spawn guards, submit-time anchoring,
  retry identity and cache locks. For late files check source times,
  `nwp/fetch.py`, worker exits and `gefs_input_gaps` before changing clocks.
- Inputs live in `preprocessing/`, rules in `fis/v0p9.py`. Check
  `run.json` for the snapshot, age, stations and actual memory method.
  Scheduled mode 3 uses `preprocessing/ozone_start.py` and
  `fis/ozone_memory.py`. Unavailable observations restore mode 1.
  Compare `raw_fis/` with `parquets/`, including `ozone_offset_ppb`.
- Trace native solar separately from the `solar_3h` display estimates.
  [Scenario Q&A](docs/SCENARIOS.md) covers `utils/scenario_tree.py`,
  group 0 and counts. Preserve the established Ffion assignment contract
  in `utils/scenario_clustering.py`.
- `scripts/push_clyfar_products.py` publishes from the dated archive.
  `scripts/run_llm_stage.sh` builds the CASE and runs bundled Ffion.
  Use `scripts/run_llm_outlook.sh` for a retained CASE. Check the separate
  Ffion tabs schedule against the same initialization.

## Scientific controls

Read [experiments](docs/EXPERIMENTS.md) and [release methods](docs/RELEASES.md)
before changing forecasts. Keep the December 1 benchmark for the v1 paper
and five-winter evaluation. Test added complexity against it for v2.
Run the 1.1.0 seasonal ppb pilot only on `exp/background/dev-pilot` in
another worktree using archived inputs. Send its paired file only to
www.basinwx.dev. Keep it out of cron, CASE, Ffion and operational prefixes.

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
