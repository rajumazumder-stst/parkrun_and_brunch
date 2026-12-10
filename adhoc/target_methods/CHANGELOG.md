# Changelog

## 2026-12-10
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
