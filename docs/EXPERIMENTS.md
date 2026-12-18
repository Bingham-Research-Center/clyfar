# What does extra forecast complexity buy the Uinta Basin?

**Keep Clyfar as an auditable benchmark.** A forecaster can trace a forecast
to the snow depth, pressure, wind and sunlight that activated a rule. A
failure can suggest a specific experiment, such as correcting a spurious
snow increase at a grid change. The same small set of member series lets
Ffion explain disagreements without ingesting gridded model output.
Measure that advantage in bytes, latency, availability and forecaster use.
Compact inputs and a clear explanation alone establish no ozone skill.

The important test is whether more detailed physics, extra predictors or a
learned model improve decisions enough to justify their cost. A clear win
for a more complex system would justify that complexity for the cases where
it wins. A well constrained null result can rule out a useful improvement
and favour the simpler system. A wide interval leaves the choice unresolved.
Report all three outcomes. Keep the compact interface even if a different
model ultimately supplies better ppb guidance.

## Three papers, three questions

1. **How did the December 1, 2026 system work?** Describe the scientific
   choices, four-input FIS, operational GEFS reduction, display and Ffion
   handoff in the v1 system preprint. All four December 1 initializations
   identify [75b840b](https://github.com/Bingham-Research-Center/clyfar/commit/75b840ba4747c9b39540ac1152356c93be65f3d4).
   Use that source and retained inputs. Distinguish its producer version
   1.0.7 from the earlier tag, FIS `v0p9` and later [patches](RELEASES.md).
   The system paper belongs in `../preprint-clyfar-v0p9`.
2. **When did the frozen system help?** In the separate
   `../preprint-clyfar-v0p9-five-winter` worktree, cover 2021–22 through
   2025–26. Reproduce the declared control before scoring. Record the real
   producer and data coverage of archived cases. Compare persistence,
   training-only climatology, a regression and a tree model with the same
   inputs, and independent operational guidance where issue times match.
   Distinguish a replay of a fixed system from forecasts actually issued.
   The current one-winter inspection and input inventory leave the full
   five-winter replay outstanding.
3. **Which changes earn their place in v2?** Start controlled experiments
   from January 2027, keeping the v1 description fixed. Measure the solar,
   snow and numerical fixes separately, then the 1.1 background projection,
   then a fifth predictor such as inversion strength or a pseudo-lapse rate.
   Compare each increment and the full system against the same dates and
   baselines. Leave membership tuning and rule changes in separate treatments.
   Report what failed as well as what improved. A stronger competitor can
   justify retiring a particular product while retaining the benchmark.

Before scoring, agree what improvement matters for episode onset, peak,
clearance, missed events and false alarms by lead. Check a range of snow and
inversion regimes. Pair on information available at issue time, hold out
whole winters and resample physical days or episodes together. Many members
and starts verifying the same day supply dependent evidence. Report
exclusions, uncertainty and the cost of missed or late forecasts. Follow the
[verification contract](../verif/README.md) for possibility scores. Separate
category support, member threshold shares and ppb errors. The operational
daily maximum and the study's observed MDA8 target require an explicit
mapping.

## 1.1.0 candidate and release decision

**Experimental only.** When background is the only active category, the
symmetric 20/30/40/50 ppb trapezoid has an area median near 35 ppb even
when clipped below full activation. A value of one is a possibility,
not an observation of atmospheric background. Training only on the
forecast's preferred days would let its errors select the sample.

The [reviewed candidate](https://github.com/Bingham-Research-Center/clyfar/blob/5894a27/fis/seasonal.py)
uses observed wind or pressure sufficient to force background throughout
both stations' peak windows. Complete observed four-input peak windows
were unavailable. The candidate shifts only the background contribution
in the **ppb calculation** before recomputing the aggregate area percentiles.
All four category activations and heatmaps must match exactly. Threshold
shares and clustering can change. Keep zero-support rows undefined.
Do not impose a hard ozone floor.

The [held-out 2025–26 comparison](https://github.com/Bingham-Research-Center/clyfar-v1-preprint/blob/82fdaa3f47f88b2872300eea08fc7ff4be9196b6/docs/fis-background-spatial-review.md)
used 4,212 paired initialization-days on 119 dates, excluding 1,725 cases
with incomplete native coverage. Member p50 mean absolute errors in ppb were

| Mapping | Overall | 16 observed background days |
| --- | ---: | ---: |
| Frozen control | 7.92 | 9.36 |
| Constant learned on earlier background days | 8.62 | 4.38 |
| Seasonal estimate using certified peak windows | 6.73 | 5.15 |

The overall seasonal change was −1.19 ppb with a 95% block interval from
−3.95 to +2.10. The learned constant won on the small background subset.
Keep the pilot experimental. The pilot uses the existing 31-day window,
then 61 days, with ≥20 qualifying days across ≥3 winters or a 35 ppb
fallback. It uses fixed MST for the lookup. For the next evaluation, test
a smooth date curve starting with a fortnight and shrink sparse windows
towards the training-only constant. Refit within each training fold.
Promote to 1.1.0 only with a repeatable advantage over the control and
learned constant, preserved category outputs and no material episode loss.

### Running and reading the comparison

[The pilot branch](https://github.com/Bingham-Research-Center/clyfar/tree/exp/background/dev-pilot)
contains the CHPC command and delivery safeguards. Use a separate worktree,
Slurm and external scratch. Read a completed operational cycle's 31 archived
Parquets and its ozone export. Reuse its native activations, including the
actual snow adjustment and grid transition. Avoid a second GEFS download
or a later observation query. Pair UTC initialization, member and date,
retain input, lookup and projection hashes and mark the training cutoff.

The proposed [Experimental view](https://www.basinwx.dev/forecast_air_quality?view=experimental)
is the fourth tab on the dev ozone page after its website deployment. One
ad hoc file named `experiment_clyfar_background_YYYYMMDD_HHMMZ.json`
carries both sides. Only the dev host receives it. Do not use the operational
upload list, normal forecast prefixes, CASE paths, Ffion or cron. Inspect
paired ppb differences and threshold-share changes against that archived
control even as newer forecasts arrive. Differences describe sensitivity.
Evaluating skill requires independent observations.
