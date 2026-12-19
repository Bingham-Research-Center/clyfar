# Testing Clyfar

Run on Slurm from a separate worktree in the [README environment](../README.md#test-on-chpc).
Use [external paths](STORAGE-GUIDE.md#non-repo-output-rule) for all artifacts
and caches. Keep unit tests offline. Use `tmp_path` for file fixtures and
replace transport and observation requests with test doubles.

## Release checks

Start with the relevant regressions and then run the full suite. The
worker-loss test deliberately terminates a child process.

```bash
export PYTHONDONTWRITEBYTECODE=1
export PYTEST_ADDOPTS="-p no:cacheprovider"
env PYTHONPATH=. pytest -q tests/test_solar_time_logic.py tests/test_snow_initialization.py \
  tests/test_member_inference.py tests/test_ozone_memory.py tests/test_winter_replay.py \
  tests/test_fetch_deadline.py tests/test_forecast_completeness.py
env PYTHONPATH=. pytest -q tests/test_scenario_clustering.py tests/test_push_gefs_weather.py \
  tests/test_forecast_publication.py tests/test_unsent_figures.py
env PYTHONPATH=. pytest -q
```

## Paired smoke tests

Use the two [README submissions](../README.md#test-on-chpc). Check terminal
Slurm states and both logs. Match each `run.json` to the tested revision,
initialization, two members and memory setting. Verify empty
`gefs_input_gaps`, two native and daily tables, nine local forecast JSON
files and disabled uploads. Compare the memory-on `raw_fis/` tables with
the memory-off `parquets/` on identical inputs.

The smoke job disables station anchoring and uses six-hour steps throughout.
It writes metadata under `data/baseline_0_9/<init>_smoke/run.json` and
tables under `data/<init>_run/`. To test station anchoring separately,
set `CLYFAR_INITIALISE_SNOW=1` on a fresh standard run. Verify the
[grid change and late solar](../HIBERNATION.md#check-the-weather-charts)
on that run, which starts with three-hour steps.

## Full retained cycle

Use separate external roots for memory off and on. Run all 31 members
with `--no-gefs` on the same retained representative inputs. Disable uploads
and set `CLYFAR_SKIP_INTERNAL_EXPORT=1` to test the scheduled export path.
Use the chosen initialization in `YYYYMMDDHH` form.

```bash
python scripts/push_clyfar_products.py --init "$INIT" --no-upload --require-ensemble \
  --data-root "$DATA_ROOT" --fig-root "$FIG_ROOT" --export-dir "$EXPORT_DIR" \
  --json-tests-root "$JSON_TESTS_ROOT"
python scripts/sync_case_from_local.py --init "$INIT" --history 1 \
  --source "$EXPORT_DIR" --target-root "$JSON_TESTS_ROOT"
```

Match the raw tables to the control. Recompute native ppb from effective
category heights, both daily products and exact member counts over each
threshold. Verify identical weather values, 96 files in the current CASE
and a complete run in the site reader. For scenario changes compare group
membership separately from labels and independently calculate the means
on dates 1–5, 6–10 and 11–15. Check short, missing and 17-date inputs.
