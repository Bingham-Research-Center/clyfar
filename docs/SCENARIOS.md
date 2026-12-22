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

## Can the same peak tell two different stories?

Yes. Suppose one example supports moderate ozone on days 2 and 3,
and another on days 13 and 14. Both may peak at 55 ppb. Comparing
the actual dates can separate **moderate early only** from **moderate
late only**. Compare their members before treating either example as
representative of the timing across the whole branch.

The example caption uses the higher category with the greatest support
over all its dates. A tie favours the higher category. It lists every
date that category clears the group 0 tolerance. Other categories may
also have support. Early covers displayed dates 1–5, middle 6–10, late
the remainder. With missing dates, the caption avoids claiming “only”.
The match count uses just the dates shared by the tree. It checks the
same category in the same windows, even if the precise dates differ.
The tree still compares individual dates.

## How many branches does the tree suggest?

Try **two through five** branches after setting aside group 0. Each
possible horizontal cut is halfway between successive join heights.
The gap is the difference between those heights divided by the full
height of the tree. A wide gap means a range of cuts yields the same
membership. Tied joins cannot justify a separate cut.

1. Require a gap of at least 10% of the tree height and an upper join
   at or above 0.20 support or 5 ppb. These are trial settings.
2. Require at least two branches with multiple runs. An isolated run
   counts toward the number of branches and stays labelled as isolated.
3. Remove each run in turn and rebuild on the same dates. At the
   original cut height, every remaining pair must stay together or
   apart as before. This checks the proposed partition. A future
   forecast can still choose a different cut.
4. Take the widest qualifying gap. Prefer fewer branches on a tie.
   If none qualifies, start from one branch beyond group 0 when any
   members remain. In that view isolated labels use the absolute
   reference separation from step 1.

Use **Automatic split** to inspect an alternative cut. The dashed line
marks its height. The display reports the fraction of the tree height
between joins and the number of successful deletions. A manual preview
does not change the recommendation, forecast values or dated counts.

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
peaks visible. Use average linkage and optimal leaf ordering. Deletion
agreement is null for a two-member comparison since deleting either
member leaves no pair.

The Ffion clustering summary reports measured silhouettes by candidate
cluster count in `method.stage_2.silhouette_scores`. From 1.2.1, look in
`silhouette_unavailable` for candidates with a singleton or an undefined
score. An unscored cut gives no evidence about separation. In older files
−1 can be the selection fallback. The assignment and tie rules are unchanged.

Leaf ids index `members`. Merge i has id `len(members) + i`. Each merge
names left and right children, height and example. Each entry in `cuts`
identifies the nodes present at that height, its relative gap, deletion
agreement and eligibility. `selected_k` counts branches beyond group 0,
including isolates, and is zero for an empty tree. The two trees share
dates, group 0, unplaced members and dated counts. Validate the initialization,
date axis, member identities, reporting counts and child references before
display. Older products keep their member picker.

## What would justify changing the operational groups?

Compare equal numbers of real examples against the current groups and
uncompressed dated counts. Measure peak dates, threshold counts, singleton
frequency and stability across member deletions and successive starts on
common dates. Use held-out winters and blind the forecaster review.
Keep the simpler summary where grouping adds factual errors.
