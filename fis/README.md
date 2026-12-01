# Fuzzy Inference System Boundary

`fis/v0p9.py` is the accepted production control. `run_gefs_clyfar.py` imports
its `Clyfar` class and forecast/geographic metadata directly. `fis/fis.py`
contains the generic fuzzy-inference helpers.

The control contract is:

- inputs named `snow`, `mslp`, `wind`, and `solar`, with declared units and
  universes in `fis/v0p9.py`;
- `compute_ozone(...)` returning percentile values plus an unnormalised
  possibility value for each ozone category;
- stable category names and member/time output columns consumed by plotting,
  export, replay, and future verification.

Do not edit `v0p9.py` in place for optimisation. On an `exp/<factor>/<name>`
branch, add one treatment implementation or configuration, keep `v0p9` as the
control, and make selection explicit in run provenance. Optimizer output only
becomes source after its parameters and constraints are frozen and reviewable.

Rule search, membership-function tuning, a fifth pseudo-lapse-rate antecedent,
and upstream bias correction are separate treatments. Preserve raw predictors
beside any corrected predictors and require every treatment to emit the same
forecast/evaluation contract. Historical FIS modules remain available from Git
history rather than as selectable-looking files in the frozen tree.

## Release selection

The annotated software baseline is `v1.0.7`. Select its historical FIS with
`--fis-version v0p9`. A release changes the FIS minor version for a validated
scientific treatment, its patch version for a compatible correction, and its
major version for the optimised model family. Ffion releases are independent.

Member and daily parquet metadata bind the run initialisation, source release,
FIS identity, source hashes, lookup hash and Git state. Ozone JSON re-exports
use this original provenance. Unlabelled historical tables report an unknown
producer release. A runtime banner override cannot change a FIS identity.

## Seasonal background candidate

Run `--fis-version 1.1.0-rc.1 --background-lookup PATH` with a table frozen
before initialisation. The table carries a training cutoff and 366 month-day
entries with a center in ppb, the supporting day and winter counts, and the
selected 31- or 61-day window. An unsupported date uses 35 ppb and a zero
window. Valid time is interpreted in fixed MST. The operational default is
`v0p9` until a seasonal treatment passes held-out verification.

Only the background contribution moves during numerical defuzzification.
The four category possibility values are computed by the frozen control.
A lookup hash identifies the fit for replay. The candidate accepts an
explicit review table; publish the accepted lookup with its software release.
