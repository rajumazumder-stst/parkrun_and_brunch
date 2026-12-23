# Changelog

## 2026-12-23
- **The app now uses M5** (agreed by George and Duncan). `v_head_to_head`
  reproduces M5 with its handicaps, so `check_m0` became `check_app` and checks
  M5 (463 rows, 219 head-to-heads, row for row). The database now holds M5's
  handicaps, so M0 gets the pre-switch ones as an override (George 13%,
  Duncan 15%) and still means the old method: 82 / 97 / 39 to 5 Dec, as before.
  `build_proposal.py` pins the old handicaps the same way. Its handicap section
  reads the database's `method`, now `agreed` for Duncan, so a rebuilt page would
  drop his "(placeholder)" note; the published page is not rebuilt.

## 2026-12-13
- **Target tree page rebuilt** around beat or missed the target, then harder,
  same or easier, then when each change occurs, for 1 to 13 runs. M0's changes
  are places moved; M5's say whether the 2nd and 4th best got faster or slower.
- **Every real run is sorted into those groups**, per runner and mode, with a
  reason for each one that fits none (18 of 886 under M0, 13 under M5).
- **The 390-scenario count is gone.** It gave extra weight to landing between
  2nd and 4th, which made harder look likelier than easier. On steady form the
  two are equally likely under both methods.
- `target_changes.py` added: the arithmetic, with its checks.

## 2026-12-12
- **`build_target_tree.py` added**: "What moves next week's target" redrawn as
  a tree diagram on its own page, for review, with the proposal's stacked bars
  recounted on its 390 scenarios and opening to the formulas, existing and new
  method side by side. Each method has its own tree: 8 branches for the
  existing median, 30 for the new method. The proposal is unchanged.

## 2026-12-11
- **Proposal: Raju's decisions enacted** (`PROPOSAL_REVIEW.md` § Status).
  Scenario shares now count the 182 cases with no two times equal plus a
  real-runs row (795 weeks), not every tie pattern; the tie count stays on
  the scenario tree page as a completeness check. A "What this means for
  Duncan" box, with the cause computed (his good days sit 3.7% ahead of his
  middle run, against 3.0% and 2.5%). The ask says what yes and no mean and
  ends "Happy to talk it over at brunch." Handicap after trade-offs. A
  collapsed "For checking" appendix holds 2nd and 3rd places, each run against its target and the working; the trend
  chart's typed axis controls fold away, and its reason for a move shows
  in a line under the chart on hover or tap.
- **Proposal: every review fix that needed no decision** (`PROPOSAL_REVIEW.md`
  § Status). Claims about short windows now say "5 or more runs"; the
  handicap set 1 target, not 4, and changes 1 of the 42 winners on its own;
  a trade-offs row for each runner's built-in edge (George +4.5 to +4.7
  wins); buggy win rates carry their 18 and 8 head-to-heads and a caveat;
  every simulated figure is a range over three seeds; ranked counts (459
  targets, 215 for Raju); next week's targets and the reason for the change
  open the page; who took whose 1sts; plainer wording; seconds beside
  percentages; charts say how many runs sit off them. Page fixes: stuck
  empty-state text, the axis drag after an empty view, a nav that now
  sticks, the picker and calendars on a phone, redraws on scroll, contrast,
  tap targets, labels for screen readers, one date format and one minus
  sign, year ranges that cannot invert. Data 0.62 → 0.43 MB.
- **`fairness_seed2.json`, `fairness_seed3.json`**: seeds 20261211 and
  20261212, read by `build_proposal.py` with `fairness.json`.

## 2026-12-10
- **Proposal page** (`build_proposal.py`, `proposal_template.html`): the case
  for M5, written for George and Duncan. Every head-to-head recalculated, with
  the target-change histogram, flows of 1st/2nd/3rd places, the two calendars,
  target trends with the reason for each M5 move, runs against targets, the
  working, a calculator and the scenario counts.
  Revised the same day: "current method" and "proposed method" throughout;
  runs behind each target as a table (median and interquartile range); the
  calculator offers George, Raju or Duncan; the results section filters by
  runner and mode and by years, and shows any head-to-head as lollipops,
  current against proposed; the target trend's y-axis can be set; trend and
  runs default to 2026. `scenario_tree.html` (copied to `output/`) lays out
  every case for any pattern of equal times and recomputes the page's
  percentages independently; they match.
  Then rebuilt as one equal-probability count, ties always included: 4,096
  tie patterns x every place the new run can land x 13 runs leaving =
  798,720 scenarios per method, as a tree (place -> run leaving -> the ties
  that decide it -> one outcome) with counts and shares at every branch. The
  page's table uses the same scenarios; the target is no longer nudged either
  side of the 3rd-best, which moved its percentages slightly.
  Later the same day: any head-to-head shows as two cards side by side,
  current and proposed, each with the app's scoreline, victory lollipop
  (shared axis, winning-margin bracket), table and working; the target trend
  drops its "new Nth-best" labels (the reasons stay in the hover); the
  working table merges the two place columns into one, highlighted where the
  place changes; the scenario section drops its ties toggle and always uses
  the tree's equal-probability counts, with an "All 798,720 scenarios" row.
- **Proposal reviewed** by four agents: `PROPOSAL_REVIEW.md` records every
  recommendation, none enacted yet. The scenario counts were verified
  independently, but weighting ties equally overstates "same" (real windows:
  M5 24 / 52 / 24, M0 27 / 47 / 26), three short-window claims are false
  for 4 or fewer runs, and the handicap set 1 target, not 4.
- **Decline test** in `fairness.py`, the mirror of the improver test: a runner
  3% slower from week 60. Over 3 seeds M5's target takes 7–8 weeks to ease
  halfway against M0's 6–7, and 11–12 weeks to ease 90% under both; the
  decliner's win rate in the next 12 weeks is about the same (34–39% / 37%).
- **M5 takes M8's handicaps**, George 12% and Duncan 5%, so M8 differs from
  M5 by the buggy floor alone. M5 bridges only 4 targets (no runs of that kind
  in the window), so one winner changed: Lordship Recreation Ground, 7 Mar 2026.
  M8 now differs from M5 on 2 winners. Fairness figures are unchanged to the
  decimal place shown.
- **M5 and M8 with 2 runs: the midpoint of both**, not the slower one
  (`pair_ranks`). 3 runs stay 2nd and 3rd, 1 run that run. (Briefly best and
  3rd for 3 runs, then reverted.) One winner changed under each, Osterley on
  21 Aug 2021; M8 differs from M5 on 3 winners. Fairness with form unchanged,
  3 seeds: M5 built-in edges +4.7 / −3.3 / −1.3 wins (George / Raju / Duncan;
  was +5.0 / −3.7 / −1.3), M8 +4.4 / −2.6 / −1.7 (was +4.7 / −2.9 / −1.7).
  Buggy win rates, the frequency edge and the steadiness edge are unchanged.
- **Target trend: the floor now shows on the buggy lines.** Under M6, M7 and
  M8, a Saturday with 1–4 buggy runs in the window drew the raw buggy target,
  not the bridged one (regular target × (1 + handicap)) that the head-to-head
  actually uses. `trend_lines` now bridges those points, and their hover
  says so. A Saturday with no buggy runs at all still breaks the line, as in
  `v_saturday_targets`. The spread chart is unchanged: it still shows the
  method's own buggy target.
- **M8 added**: M5 plus the buggy floor, bridged with its own handicaps,
  George 12% and Duncan 5% (`HANDICAP_OVERRIDE`). Those were measured from each
  runner's first buggy run to 5 Dec 2026, against the database's 13% and 15%.
  The other methods keep the database's. M8 changes 3 winners against M5.
  It only partly mends M5: buggy runs win 53–55% (M5 55–62%, fair 45–46%), and
  the weekly runner still beats a 3-weekly one only 38–41%.
- **Fairness review.** The owner set the framework: a win means "closest to
  your good days"; the tests are equal win odds, rewarding real improvement and
  stability with few runs; buggy is judged separately; the steadiness edge is
  weighed. `scripts/fairness.py` (new) measures every method the same way. One
  reviewer per method judged M0, M1, M2, M4 and M5 against the framework
  (`results/reviews/`). Finding: fixed ranks make a short window, which means
  every buggy target, easier.
- **M6 and M7 added**: the latest 13 runs in 182 days, then a point that scales
  with the run count (Weibull position 3/14 and 1/4: the 3rd-best, and halfway
  between the 3rd and 4th, of 13). Both have a **buggy floor**: under 5 buggy
  runs, the target is the regular one × (1 + handicap). Over 3 seeds, no runner
  has more than 2 wins of built-in edge, and the frequency edge is gone. The
  steadiness edge is 67% and 65%. They change 41 and 40 winners against M0.
- **M1, M2 and M4 removed** from the report (M3 was dropped on 2 Nov 2026). At their
  removal, against M0 on data to 5 Dec 2026:
  - M2: 1sts George 96, Raju 90, Duncan 31; 39 winners changed.
  - M4: 1sts 80, 99, 38; 19 winners changed.
  - M1: 1sts 96, 92, 29; 39 winners changed.
  - Fairness: M2's steady runner won 74% and its buggy runs 53–61%. M4 had no
    edge, but a median target and stale buggy windows.
  - M1's built-in edges were George +6.2, Raju −2.9 and Duncan −3.3 wins. Its
    buggy runs won 63–67%, and its weekly runner beat a 3-weekly one 28%.
- **One year filter** for the four charts (how each target moves, target time
  over time, spread, each run against its target): a from–to range in the
  pinned bar at the top. It replaces the scatter's year boxes and the spread
  and lollipop charts' own ranges; target time over time had none.
- **Target time over time** shows **one runner and kind of run at a time**
  (five buttons, "George · regular" … "Duncan · buggy", outlined in the
  runner's colour and tinted when chosen, replace the runner and mode boxes), each with its own y-axis.
  Hovering a parkrun dot gives its time and, per method ticked, the target
  set that day, the runs it came from and the % against it: the head-to-head
  target, bridge included and flagged (the lollipop frames, so the two agree).
- **Target time over time** gets a dot per actual parkrun time (open for a
  buggy run), behind a "parkrun times" box. Its y-axis is **flipped**
  (faster up, as on the spread and lollipop charts) and stops 10% past the
  slowest target, so George's two walks (54:20, 58:45) are off the bottom.
- **How each target was worked out** gets a second layout, *Methods side by
  side*: one row per runner per head-to-head (459) with date, parkrun,
  runner, time, then each chosen method's target and % against it.
- Spread and lollipop charts: **y-axis flipped** (`range=[40, -20]`), so
  faster than the target reads up and slower down.
- **Each run against its target** gets the spread chart's from–to year range;
  both now cut their figures with one shared `byYears`.
- New section **Each run against its target**: one lollipop per run from the
  first head-to-head on, per runner and mode, from the target (0) to the
  time as a %, with a radio button for the method (it follows the master
  filter). The target is the head-to-head one, bridge included (open circle
  when bridged), run over every run; on the 459 head-to-head rows it is
  asserted equal to `pct_diff`. A run with no target under a method is left
  out (M0 856 runs, M5 858). `load` now carries the parkrun name on every run.
- **Spread of runs around the target**: a from–to year range, defaulting to
  every year. A range rather than ticked years because plotly fills a band
  straight across a hole: with 2019 and 2025 ticked, Raju's best–worst band
  ramped across 2020–24. Points outside the range are cut, and the x-axis
  fits what is left.

## 2026-12-09
- **M5 added**: the latest 13 same-mode runs within 182 days, midpoint of the
  2nd and 4th-best. Fewer than 4 runs take the nearest rank that exists
  (`pair_mid`, which now drives M1 and M2 too, unchanged). It changes 40
  winners, leaning George's way as M1 and M2 do, a little more gently
  (median target drop 0.4–3.8% against M2's 2.6–5.0%).
- The page header and the console give the **date of the latest run** and
  the head-to-head count, so a report says which data it covers.
- Rerun on data to 5 Dec 2026: 217 head-to-heads (was 214). The 3 new ones
  change no winner or places under M1, M2 or M4; README answer refreshed.

## 2026-11-03
- **Master method filter** at the top, pinned while scrolling. Every section
  follows it: method cards, summary rows, side-by-side columns (and "changed"
  counts only the methods shown), the scatter, trend and working-table method
  boxes (hidden when left out), and the spread chart's method list.
- The scatter shows **signed** change (proposed − current, as a % of current)
  instead of its size: below 0 the proposal sets a faster target. Section
  renamed "How each target moves". Medians: M1 −3.25%, M2 −3.80%, M4 0.00%;
  M1 and M2 are faster in 94% and 98% of rows, M4 in 36%.
- Lines of best fit are now **one per runner × mode × method** (was one per
  method), with the equations in a table under the chart. Line colour = method,
  line style = runner, thinner and paler = buggy. All 15 checked against numpy.
- **How far each target moves**: a year filter, and a least-squares line of
  best fit per method, refitted in the page to whatever the filters leave,
  with its equation, R² and point count under the chart (x = years since
  1 Jan of the first year). The chart is now built in the page from plain
  rows, so a filter can drop single points. Fits checked against numpy.
- Side-by-side panels: each runner's working moves from a column to a list
  under the table, and tighter cells, so no panel scrolls sideways.

## 2026-11-02 (M4)
- **M3 dropped** (asymmetric smoothing, and its speed grid). **M4 added**: the
  median of the latest 13 same-mode runs within 182 days. M4 changes 19
  winners with no lean; its targets match today's in level (median change
  0.0%) but rest on more runs, buggy ones most of all.
- Every rule now returns how its target was worked out. New section **How
  each target was worked out**: one row per runner per head-to-head per
  method, filterable by runner, mode and method. The side-by-side panels gain
  a **How** column. Bridged targets show the handicap step.
- Classifications in display order (George, Raju, Duncan), as the app now does.

## 2026-11-02 (later)
- Hover percentages on the spread and scatter charts are formatted in Python
  (`pct2`). Plotly's d3 format strings were not applied to those values in the
  browser, which showed up to 13 decimal places.
- **How far each target moves** gets the same runner / mode / method
  checkboxes: one trace per combination; colour = method, shape = runner,
  open shape = buggy. One `filterable()` drives both charts' filters.
- New section **Target time over time**: every method's target on each
  Saturday, per runner and mode (no bridge, as on the app's Form tab), with
  checkboxes for runner, mode and method. Colour is the runner, line style the
  method; buggy lines are thinner and lighter.
- Percentages are never shown to more than 2 dp: % axes use `.2~f`, and the
  spread hover is now 2 dp (was 1).

## 2026-11-02
- Topic created. `build_report.py` re-scores every head-to-head under M0
  (current, verified against `v_head_to_head`), M1, M2 and M3, then writes the
  HTML report and `results/summary.csv`. Run against the local source of
  truth (data to 1 Nov 2026): 214 head-to-heads, 39–41 winners change under
  each proposal, all in George's favour.
