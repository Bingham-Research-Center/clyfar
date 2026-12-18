# One archived seasonal background comparison

Run this branch in a separate CHPC worktree. It carries the 1.0.8 control
and the 1.1.0-rc.1 background projection. Keep it out of the cron checkout.
See [the research plan](https://github.com/Bingham-Research-Center/clyfar/blob/main/docs/EXPERIMENTS.md)
for the scientific motivation, prior evidence and decision on promotion.

## Setup

From the Clyfar checkout, once per separate installation, run

```bash
git fetch origin exp/background/dev-pilot
git worktree add --detach ../clyfar-wt/background-pilot origin/exp/background/dev-pilot
```

In a Slurm job or allocation with access to the operational archives, run

```bash
set -eo pipefail
cd "$HOME/gits/clyfar-wt/background-pilot"
source "$HOME/software/pkg/miniforge3/etc/profile.d/conda.sh"
conda activate clyfar-nov2025
export RUN_ROOT=/scratch/general/vast/$USER/background-$SLURM_JOB_ID
export PYTHONPATH=. MPLCONFIGDIR=$RUN_ROOT/mpl CLYFAR_ENABLE_UPLOAD=0
export CLYFAR_PERFORMANCE_LOG=$RUN_ROOT/performance.txt
mkdir -p "$MPLCONFIGDIR"
export LOOKUP=/uufs/chpc.utah.edu/common/home/lawson-group6/clyfar/replay/fis-background-spatial-review-20261130/fit2/certified-lookup.json
env PYTHONPATH=. pytest -q tests/test_background_pilot.py
python -u scripts/background_pilot.py 2026121718 --root "$HOME/basinwx-data/clyfar" --lookup "$LOOKUP" --output "$RUN_ROOT/data"
```

The default is local output only. For a deliberately selected dev issue
load the usual CHPC upload credential and add `--upload-dev` to the build.
It sends the single comparison to www.basinwx.dev, refuses redirects and
reads back the exact bytes. Never run the scheduled exporter, mirror to
production, generate a CASE or refresh a forecast as part of this test.

## What is paired

Use the operational `run.json`, 31 full native Parquets and matching
`basinwx_export` files while all are present. The archived values capture
what the producer actually knew at issue time. No new weather or station
request is made. The lookup cutoff must precede initialization. The daily
lookup uses fixed MST, with 31 then 61 calendar days and a 35 ppb fallback.
Use winter dates here. A future DST experiment needs an explicit decision
about aggregation and lookup days.

Keep the four activations. Shift the background trapezoid before aggregation
and recompute area percentiles at each supported time. Rebuild daily products,
threshold shares and scenarios. Require unchanged heatmaps and matching
members, dates and cycle. Preserve rows with no rule support as missing.
The file records control version and commit, lookup cutoff and SHA-256
digests of inputs, lookup and projection code.

The December 17, 2026 18Z pair, `experiment_clyfar_background_20261217_1800Z.json`,
spans 17 local dates including partial endpoints. Of 527 member-days,
526 have a ppb pair. Member 023 has zero support for all January 2 MST
times available. The median changed on 522 comparable member-days, by
up to +8 ppb. These are sensitivities, with no verification against ozone
observations. See the [dev comparison](https://www.basinwx.dev/forecast_air_quality?view=experimental)
once the website code is deployed.
