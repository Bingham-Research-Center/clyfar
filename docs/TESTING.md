# Testing Primer (pytest)

This repo uses pytest for lightweight, fast tests. Start small and keep tests deterministic (no network, no large downloads).

## CHPC operational checks

Use a Slurm allocation, the README environment and an external scratch root.
Run `env PYTHONPATH=. pytest -q tests/test_solar_time_logic.py tests/test_snow_initialization.py tests/test_member_inference.py`
before the full suite. For a dated forecast with observations enabled set
`CLYFAR_INITIALISE_SNOW=1` explicitly. The README smoke uses a six-hour
step. Also check a normal three-hour run across +240 and compare native
solar windows, snow offsets and the exported weather JSON. For a local
export use `scripts/push_clyfar_products.py` with `--no-upload` and the
matching isolated data and figure roots.

### Ozone memory

Include `tests/test_ozone_memory.py` and `tests/test_winter_replay.py`.
Repeat the README smoke with `CLYFAR_OZONE_MEMORY=1`. Use a separate
output root. On retained operational inputs also run all 31 members with
`--no-gefs` and memory off and on. Match the new `raw_fis/` tables to
the control. Recompute native ppb from the effective category heights,
compare both daily products, confirm weather values are identical and
check the exact counts above each ppb threshold. Check the locally
exported CASE and site reader before publication.

## Setup & Running
- Install: `pip install pytest`
- Run all tests: `pytest`
- Quiet mode / subset: `pytest -q`, `pytest -k utils`
- Test layout: place files under `tests/` named `test_*.py`; write functions `def test_*():`.

## Writing Good Tests
- Keep them focused (one behavior per test) and fast (<100ms where possible).
- Use pure, in-memory data. Avoid network, file I/O, and global state.
- Prefer explicit assertions (`assert result == expected`).
- Skip heavy dependencies when absent: `pytest.importorskip("xarray")`.
- Use built-in fixtures like `tmp_path` for temporary files/dirs.

## Examples
- Utilities: see `tests/test_utils.py` for date/time helpers and selectors.
- Lookups: see `tests/test_lookups.py` for synonym resolution.
- DataFrame shaping: see `tests/test_preprocessing_dataframe.py` for `create_forecast_dataframe`.

## Conventions
- One-liner docstring or comment per non-obvious test.
- Name tests by behavior: `test_<function>_<case>()`.
- Group related tests in the same file; split when the file grows too large.

## Working With Codex Agents
- Be explicit about goals: “Add pytest for utils and lookups; no network.”
- Ask for a plan first (files to add, targets to test, any skips/mocks).
- Request minimal, fast tests with clear assertions and example commands to run.
- Share failures verbatim; ask for focused fixes (don’t refactor unrelated code).
- Encourage agents to add `pytest.ini` and use `pytest -q` for quick iteration.

With this in place, you can iteratively grow coverage while keeping the feedback loop fast and reliable.

## GEFS recovery

Run `env PYTHONPATH=. pytest -q tests/test_fetch_deadline.py tests/test_forecast_completeness.py`
inside the CHPC allocation. This includes a deliberately terminated child
process. Compare the README smoke's member Parquets against the accepted
version on the same input cycle and verify the gaps in `run.json`. The
smoke alone does not cover the complete 31-member operational run.
