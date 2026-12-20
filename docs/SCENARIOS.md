# Which runs tell the same ozone story?

## What does the forecaster see first?

One real forecast per folded branch. Group 0 comes first. Use **+** to
open a branch, select a fork to fold it, or show every run. A fork farther
left joins less similar forecasts. The example minimizes the total distance
to the runs below that fork. A single example can miss peaks in other runs.
Read the counts above the grid before drawing conclusions about the whole
ensemble. They include folded members and group 0.

## How should we group the runs?

These are the choices in order of preference for explaining the model's
reasoning. Use the ppb comparison to check whether the order holds for
a particular decision.

| Choice | What it preserves | What it can miss |
| --- | --- | --- |
| Higher-category support by date | A switch from moderate to extreme, even at similar medians | A change in the area median from background alone |
| Daily peak p50 by date | Which day crosses a ppb threshold | Different support patterns with the same median |
| Both together | The established 60% possibility and 40% percentile comparison | Percentiles reuse the same evidence and standardization can amplify tiny differences |
| Permit a one-day shift | Similar sequences with slightly different timing | A consequential Friday versus Saturday disagreement |
| Average within five days or across the forecast | Broad duration and severity | A sharp spike can look like a mild, prolonged event |

The two date-aligned choices are available on the trial tree. Changing
the heatmap layer leaves the ordering alone. Select a category to see its
support from 0 to 1. It need not peak at the same hour as another category
or the daily ppb estimate. The established groups remain in the published
scenario summary and Ffion. A simpler alternative is to read the counts
and individual trajectories without naming any groups.

## Why reserve group 0?

It removes the strictly background-only runs from the comparison. On
every usable date they have full background support and zero higher
support within the existing tolerance. A run with background 0.80 and
nothing higher is outside group 0 and still quiet. Membership outside
group 0 cannot answer how many members show higher ozone.

## What earns a label?

A **quiet** member has no higher support above the group 0 tolerance
(0.000001) on usable dates. Dated counts use the same cutoff.
**Brief** means its longest stretch of higher support lasts one or two
consecutive dates. **Sustained** requires three or more. A gap breaks
a stretch. No supported date means unavailable. Weak support above
that cutoff can count, including values that round to zero for display.
These are descriptions of individual members. They do not imply
threshold crossings or atmospheric persistence. Inspect the dates and
the strength of the signal.

Two or more multi-member groups earn separate examples only if removing
each member in turn preserves every remaining pair's assignment on
the same dates. Otherwise start from one branch beyond group 0.
Isolated members are visible individually on expansion. One isolated
member provides little evidence of a separate scenario.

## How are dates and distances calculated?

The optional `scenario_tree` in the clustering summary uses the complete
forecast axis, including dates 16–17. The older five-day statistics stop
at 15. Missing data, all-zero support and zero ppb are distinct. Count a
threshold only for a supported, finite daily p50 strictly above it.
Denominators are per date. A missing denominator gives no share.

Require 80% coverage of dates with a reporting member and at least 80%
common dates among retained rows. Insufficient overlap leaves rows outside
the tree. On each common day take the largest absolute difference across
corresponding moderate, elevated and extreme strengths. In the ppb view
use absolute p50 difference instead. Distance is half the root mean square
daily difference plus half the largest daily difference. This keeps brief
peaks visible. Use average linkage, optimal leaf ordering and trial cuts
of 0.20 support or 5 ppb. Deletion agreement is null without a candidate
split. For the legacy summary a silhouette of −1 can mean undefined.
Neither is evidence for a weak split by itself.

Leaf ids index `members`. Merge i has id `len(members) + i`. Each merge
names left and right children, height and example. The two trees share
dates, group 0, unplaced members and dated counts. Validate the initialization,
date axis, member identities, reporting counts and child references before
display. Older products keep their member picker.

## What would justify changing the operational groups?

Compare equal numbers of real examples against the current groups and
uncompressed dated counts. Measure peak dates, threshold counts, singleton
frequency and stability across member deletions and successive starts on
common dates. Use held-out winters and blind the forecaster review.
Keep the simpler summary where grouping adds factual errors.
