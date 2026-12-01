# Clyfar

Clyfar forecasts winter ozone in Utah’s Uinta Basin. For each GEFS ensemble
member, it reduces snow, pressure, wind and sunlight to basin values, then
applies fuzzy rules to estimate which ozone categories are possible. The
frozen producer release is **Clyfar 1.0.7**. Its accepted Basin-wide ozone rules
live in `fis/v0p9.py`. The filename comes from the 0.9 series and the same
module ships in 1.0.7. On the FIS review branch, `--fis-version v0p9`
selects those rules by default and records their identity in the output.
The opt-in `1.1.0-rc.1` treatment uses the same rules and shifts the
background contribution to ppb percentiles using a seasonal lookup. It missed
the held-out release criterion. Use the control for season-start preparation.
[FIS selection and provenance](fis/README.md) · [Held-out comparison](https://github.com/Bingham-Research-Center/preprint-clyfar-v0p9/blob/82fdaa3f47f88b2872300eea08fc7ff4be9196b6/docs/fis-background-spatial-review.md)

## Follow one forecast

| Step | Where to look | What comes out |
| --- | --- | --- |
| Forecast on CHPC | `scripts/submit_clyfar.sh` calls `run_gefs_clyfar.py` | Member-level parquet and figures for one initialization |
| Publish the forecast | `scripts/push_clyfar_products.py` | BasinWx JSON, images and local CASE inputs for Ffion |
| Generate the outlook | `scripts/run_llm_stage.sh` | Ffion text and PDF linked from BasinWx |

The plots-only job, `scripts/submit_gefs_plots.sh`, can run while winter
ozone forecasting is paused. Observations, HRRR and road feeds have their
own schedules. A fresh map on the website tells you about that feed only.

## First steps on CHPC

From this checkout, activate the maintained Python environment and run a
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

## Write the official forecaster outlook

Use the BasinWx website's `scripts/new-outlook.cjs` on a laptop or CHPC. The
template and validator live together in `public/js/outlookTemplate.js`.
Website revision `475b352` has this workflow. In an older checkout, use a
separate worktree at that revision or a successor with the same helper.
[Website authoring SOP](https://github.com/Bingham-Research-Center/ubair-website/blob/475b35209737fe12f6e7ed2397e0799d74406677/docs/SOP-outlook-upload.md)

1. From that website checkout, run `node scripts/new-outlook.cjs --out ~/outlooks`.
   It prints the path to `draft_YYYYMMDD_HHMM.md`. The stamp is the Mountain
   issue time. To set it explicitly, pass `YYYYMMDD HHMM` before `--out`.
2. Edit that file. Write the two-week overview, then give the risk, confidence
   and discussion for days 1–5, 6–10 and 11–15. Use one allowed uppercase risk
   line and one confidence line per window. Fill the extended discussion and
   forecaster names. Keep the generated issue time aligned with the filename.
3. Set `draft` to the full path printed in step 1. Run
   `node scripts/new-outlook.cjs --validate "$draft"`. After forecaster review,
   `node scripts/new-outlook.cjs --publish "$draft"` validates again, renames
   it locally to `outlook_YYYYMMDD_HHMM.md`, and prints the upload command.
4. To issue the approved outlook, run the printed
   `python -m brc_tools.download.push_outlook` command from CHPC with the
   approved hosts configured in `BASINWX_API_URLS`. Verify the receipt and
   the issue time on each site's `/forecast_outlooks` page and homepage.

## Generate the automated Ffion outlook

Clyfar exports the CASE for one GEFS initialization. The maintained narrative
template is `../brc-ffion/templates/llm/prompt_body.md`. The active bundle
manifest `templates/llm/ffion/ffion_v1.1.4.json` in that repository selects
the template, bias guidance and QA file. Ffion renders the prompt from the
CASE, generates and validates Markdown, and builds the PDF. The prompt and
outlook files live under `CASE_YYYYMMDD_HHMMZ/llm_text/` in the external CASE
root. Check the narrative numbers against the CASE and open the PDF.

The FIS review branch uses the bundled generator. For the standalone adapter,
follow the pinned-checkout instructions in the sibling CHPC runbook at
`../brc-ffion/docs/MIGRATION.md`. It identifies the CASE-sync fix, the
validated renderer and the evidence from the dev site. The runtime release
and prompt bundle have separate versions. Before production cutover, integrate
the approved FIS and adapter changes in an isolated checkout. Run the producer
smoke on Slurm, then stage one recent complete CASE for the upload-disabled
Ffion canary. Match the export, backend, generation, PDF and upload-skip
markers to that CASE's initialization. After rollout
approval, follow two scheduled cycles through per-host receipts and actual
Markdown/PDF downloads. Check winter and plots-only cron ownership using the
[seasonal runbook](HIBERNATION.md).

## Find the right workflow

- **Historical replay** uses `scripts/run_winter_replay.py`. Resume from the
  validated ledger. Paths, retention and cache policy are in the
  [storage guide](docs/STORAGE-GUIDE.md).
- **Ffion for an existing case** uses `scripts/run_llm_outlook.sh YYYYMMDDHH`.
  Set `CLYFAR_JSON_TESTS_ROOT` to the CASE root. Upload is opt-in for this wrapper.
- **Forecast verification** starts with the [producer field map and scorecard handoff](verif/README.md).
- **Development** starts with [AGENTS.md](AGENTS.md), the [test guide](docs/TESTING.md)
  and the [maintained references](docs/README.md).
