# Proposal page — review backlog

Four reviews of `output/proposal.html` (built from `scripts/build_proposal.py`
+ `scripts/proposal_template.html`) and `output/scenario_tree.html`, run on
10 Dec 2026 against data to 5 Dec 2026. **Nothing here is done yet.** The page
must not be published to George and Duncan until section 1 is resolved.

## Status, 11 Dec 2026

**Done** (everything that needed no decision): 1.2–1.8, 1.10; 2.1 (the
"why" sentence and next week's targets at the top, `*` footnote — not the
ask), 2.2 (the "1sts that change hands" table — not the Duncan box), 2.3,
2.4, 2.6 (streaks and the cumulative chart — not the option-(a) pointer),
2.7, 2.8, 2.9 (bold key words only), 2.10 (row labels; why beating your
target can still ease it; the tree page's wording), 2.11; 3.1–3.5, 3.7–3.18.
Simulated figures now come from three seeds (`results/fairness.json`,
`fairness_seed2.json`, `fairness_seed3.json`) and are shown as ranges.
Checked in headless Chrome at 500 and 1200 px: no overflow, nav sticks, no
script errors, empty states clear, the axis drag survives an empty view.

**Decisions, 11 Dec 2026** (asked one at a time, not yet enacted):
- A: lead with the realistic figures (the all-distinct grid) plus a real-runs
  row; the tie-weighted counts move to the tree page as a completeness check.
  Context given: two runs in one 13-run window share a time 0.3–0.6% of the
  time (Raju 0.31, George 0.42, Duncan 0.59); sorted neighbours 2.2%.
- B: option (b), the new method everywhere with history recalculated back
  to 2017 (as the page is written). 2.6's pointer to option (a) is dropped.
  A "no" means nothing changes: current method and current handicaps,
  Duncan's 15% placeholder included. A "yes" takes effect at the next refresh.
- C: add the Duncan box, and compute why his regular results drop before
  giving a cause; with no clear cause, numbers only.
- 1.9: keep the aims list as it is (consistency, declining and improvers
  stay as aims).
- 2.5: collapsed "For checking" appendix at the end of the same page (each run against its target, the working table, the
  trend chart's typed axis controls, the 2nd and 3rd-place flows).
  The scenario section stays on the main page, after the rule (Raju, 11 Dec).
- 2.9: end the ask with "Happy to talk it over at brunch."
- 2.10: follows A, so the "beat your best" oddity goes with the
  tie-weighted figures; no separate decision.
- 3.6: tapping or hovering a point on the trend chart writes its reason in
  one line beneath it (`aria-live`); bigger triangles on touch screens. No
  full list.

All decisions made, and all enacted on 11 Dec 2026 (rebuilt, script checked
in the stub DOM and in headless Chrome at 500 and 1200 px: no errors, no
overflow, the appendix opens from a link and redraws its charts, the reason
line fills on a tap). Duncan's cause, computed: within the same 13 runs his
2nd/4th-best midpoint sits a median 3.7% ahead of his middle run (Raju 3.0,
George 2.5); the 182-day window adds nothing (median difference 0.0%).
Real-runs row, current method: 26.8 / 47.7 / 25.5 (the review's 26.9 / 47.4 /
25.7 came from a slightly different count). Not checked: how it looks (the
headless screenshots came out blank), a real phone.

**Was waiting on Raju (now decided, above):** A / 1.1 (scenario figures), B (the ask, and
2.1's ask on the first screen, 2.6's pointer to option (a)), C (the Duncan
box), 1.9 (aims or side effects), 2.5 (trim to an appendix), 2.9's "happy to
talk it over at brunch", 2.10's "beat your best is less often harder than
beat your 2nd" (a tie-weighting artefact, so it follows A), and 3.6 (a tap
alternative to the hover-only "why the target moved").

Reviews: numbers and claims · the reader (George and Duncan) · page code and
UX (measured in headless Chrome, 500 px minimum width) · an independent
re-count of the scenario model.

Line numbers refer to `proposal_template.html` / `build_proposal.py` as
committed with this file; they drift as soon as either is edited.

## 0. Decisions needed from Raju before acting

- **A. Scenario figures.** Lead with the real-runs / all-distinct numbers and
  move the equal-probability tie count to the tree page as a check
  (recommended), or keep ties weighted equally as last instructed. See 1.1.
- **B. The ask.** Now all-or-nothing (new method + new handicaps + history
  recalculated back to 2017). Suggested options: (a) new method from a start
  date, history untouched; (b) new method with history recalculated; (c) a
  ~12-week trial showing both, then decide. Say what "no" means and when it
  would start.
- **C. A plain "Duncan" box.** 39 → 28 1sts, 9 of them to Raju (the
  proposer); his regular-run win rate 64% → 41%; in return his buggy runs win
  50% rather than 25%. Do **not** state a cause (e.g. "your runs are more
  spread") until it has been computed.

## 1. Factual errors and misleading framing (fix before sharing)

1. **Scenario shares assume a 50% tie rate.** Weighting all 4,096 tie
   patterns equally makes each adjacent pair equal half the time; real
   13-run windows: 2.2% of adjacent pairs, 24% of windows have any tie, the
   new run ties a window time 5% of the time. Harder / same / easier:

   | | Proposed | Current |
   |---|---|---|
   | Page now (ties equal-weighted) | 18.2 / 66.7 / 15.1 | 14.4 / 71.3 / 14.4 |
   | All-distinct grid (182 cases) | 24.2 / 51.6 / 24.2 | 26.9 / 46.2 / 26.9 |
   | Real runs (795 windows, oldest leaves, regular only) | 23.9 / 51.9 / 24.2 | 26.9 / 47.4 / 25.7 |

   The page reverses the realistic comparison (proposed is the steadier one)
   and invents a lean toward "harder". Under steady form, "oldest run leaves"
   *is* the all-distinct grid (leaving rank uniform, new-run gap uniform,
   independent). Fix (pending A): lead with all-distinct + a real-runs row;
   state the assumption beside it ("if you are improving, old runs are
   slower, so harder is more common"); keep the tie count in the tree as a
   worst case. The counts themselves were independently verified (798,720;
   145,408/532,480/120,832; 114,688/569,344/114,688; 44/94/44; 49/84/49;
   direction rule; tie ranks 1–5 / 6–8; one outcome per leaf; every
   `D.scen` row to 0.1%).
2. **Short-window claims are false for ≤ 4 runs.** template:195 ("fewer than
   13 runs … can only get harder or stay put"), :159 ("a walk never counts"),
   :348 (aims: "never sets the target alone"), :283 (FAQ: a walk is "never
   among your 2nd to 4th-best"). `pair_mid`: adding a slow run eases the
   target (1→2 runs 20:00→25:00; 3→4 20:15→25:05); dropping the slowest
   tightens it (4→3 25:05→20:15). Hits buggy windows: George 🛒 2 of 18,
   Duncan 🛒 2 of 7 head-to-heads had ≤ 4 runs. Fix: scope each claim to
   "4 or more runs" or state the exception.
3. **Handicap count is wrong.** `bridged` (build_proposal.py ~291,
   template:404) counts `target_basis != mode`, including 3 rows with
   `n_window = 0` (George and Raju 24 Jul 2021, Duncan 7 Jan 2023) that have
   no target at all. The handicap actually set **1** target under both
   methods: Duncan 🛒 at Lordship Rec, 7 Mar 2026, which flips that winner
   Duncan (−7.73%) → Raju (+3.78%) purely from 15% → 5%. Fix: count
   `n_window >= 1`, and say 1 of the 42 winner changes is the handicap, not
   the method.
4. **The method's built-in edge is missing.** `fairness.json`, form
   unchanged: M5 George **+4.5** wins, Raju −3.1, Duncan −1.3 (README, 3
   seeds: +4.7 / −3.3 / −1.3); M0 −1.7 / +1.6 / +0.2. So ~4–5 of George's +12
   is the method itself. Add a trade-offs row.
5. **"Their targets usually rest on fewer runs than Raju's"** (template:149)
   is false for regular targets (current medians George 10, Raju 10, Duncan
   12); true only for buggy. The heading "similar number of runs" overstates
   it too (Duncan 🛒 5 vs 13).
6. **Scenario comparison is not like-for-like** (template:184): M0 shown on
   13 coupled in/out runs; in practice ~10 runs dropped by age. Disclosed only
   in a parenthetical.
7. **Buggy win rates over-confident** (tradetab: 55% / 62% vs fair 45% /
   46%): 18 and 8 contests, and the null redraws from the same runs that set
   the target (README: "flatters small windows"). Add the counts and caveat.
8. **Stale hardcoded simulation figures** (template:346–347): improver
   "60–63% vs 63–64%" — README says M0 61–64 / M5 62–63; a re-run of 3 seeds
   gave M0 63–66 / M5 62–63; decline lag M5 8 wks vs M0 6–7. In weeks 13–25
   the improver wins *more* under M5 (51.8 vs 49.4). template:144 says
   "ranges show the spread" but the JS figures (steady 67%, weekly 41%) are
   single-seed. Fix: generate every figure from a multi-seed results file.
9. **Aims list side effects as goals.** "Reward consistency" (steady beats
   streaky 67%, fair 50%) and "slower change when declining" (a cost to the
   decliner) belong in Trade-offs; "more challenging for improvers" rests on a
   1–3 point gap. Keep as aims only: more runs behind every target; one odd
   run never sets it (for 5+ runs, per 1.2).
10. **Small corrections:** handicap prose (template:204) George 35 buggy / 48
    regular → 36 / 49; Duncan's "current 15%" is the placeholder default, not
    a measurement. "Head-to-heads" column (Raju 216) and histogram (460) are
    pre-demotion — ranked counts 215 / 459. "Change" column shows "+0:00" when
    equal. Trend axis caps at 1.08 × slowest target and the runs chart at
    +20% / −15% — say so or widen. "Targets get faster (437 of 460)" follows
    from the method's construction; add a line that it only changes results
    when uneven across runners. "Week off" bullet (template:196) should also
    cover 13 runs stretching close to 182 days. The calculator always removes
    one run even when fewer than 13 (nothing should leave).

## 2. For the reader

1. **First screen:** the problem in one sentence before the rule, e.g.
   "Right now a buggy target can rest on 3 or 4 runs, so one odd Saturday
   swings it. This sets every target from about 13 runs and your good days."
   Put the ask (options per B) there, and move "Your target for 12 Dec" up,
   with one line per person ("Duncan: 25:12 → 24:59, 13 s harder"). Explain
   the `*` (a target borrowed from the other mode via the handicap).
2. **Duncan box** (per C), plus a flow table in "Who wins instead"
   (Duncan → Raju 9, Duncan → George 6, Raju → Duncan 4); Raju's net −1 hides
   17 gained / 18 lost.
3. **Jargon:** "13 weeks" (91 days) beside "13 runs" → "the last 3 months";
   nav link "13 runs" ambiguous; calculator "pin A / pin B" → "2nd-best /
   4th-best"; FAQ "the window" (91 or 182 days?); "25th to 75th percentile" →
   "the middle half"; "150 runs of the simulation, three seeds" → "tested on
   made-up runners thousands of times"; define the "Fair" column; explain
   "Margin only" and "🛒 ÷ handicap"; "regular" everywhere, never "nonbuggy".
4. **Trade-offs in plain stakes:** "weekly beats every-3-weeks 40%" — name who
   runs most; the buggy rows favour George and Duncan — say so.
5. **Trim / appendix** ("For checking", collapsed or on a second page): the
   scenario section (can live on `scenario_tree.html`), each run against its
   target, the working table, the trend chart's typed axis controls, the 2nd
   and 3rd-place flows. Consider one calendar with changes outlined instead
   of two side by side. Main page: why → rule + calculator → your target next
   week → who wins and loses → trade-offs → handicap → options.
6. **FAQ** "Does every past result change?" — add that streaks and
   leaderboards move with it; point to option (a).
7. **Handicap section:** cut to one line — "George 13% → 12%, Duncan 15% →
   5%. Used once (per 1.3), when there were no same-kind runs in 6 months."
8. **Units on the fact tiles:** median change "~2.7% faster" → also "about
   10–15 s on a 25-minute run".
9. **Tone:** bold key words, not whole sentences; add "happy to talk it over
   at brunch."
10. **Scenario wording:** explain "beat your best" is *less* often harder
    than "beat your 2nd" (a new best that pushes out the old best leaves 2nd
    and 4th unchanged), and that "beat your target" can still ease (1.3%:
    best leaves, new run lands just behind the 2nd). "Beat your 3rd-best (not
    your 2nd)" silently includes equalling the 2nd — say "equal to or slower
    than". Tree page: "all equally likely" → "we count each case once; real
    ties are rarer".
11. **Link** the proposal to `scenario_tree.html` (it does not yet).

## 3. Page bugs and UX (template line numbers)

High:
1. **Empty-state text stuck under charts** (426, 440, 530, 553): `purge` then
   `textContent`; a later `Plotly.react` draws in front of the old text.
   Clear the div before each react, or use a sibling `<p>`.
2. **Trend axis drag dies after one empty view:** `purge('tfig')` removes
   `gd.on` listeners but `tbound` (546) stays true. Reset `tbound=false`
   beside each purge.
3. **Sticky nav doesn't stick** (134): it is inside `header .in`. Move
   `<nav>` to be a direct child of `body`.
4. **Head-to-head picker overflows on a phone** (229; right edge 599 px at
   500 px): `label.chk` is inline-flex. Drop the wrapper,
   `#h2hsel{display:block;width:100%}`.
5. **Full redraw on phone scroll** (591): address-bar show/hide fires
   `resize`. Redraw only when `innerWidth` changes.
6. **"Why the target moved" is hover-only** (237, 540–542). Keep it off the
   chart (Raju's call, 10 Dec), but add a `<p id="twhy" aria-live="polite">`
   under `#tfig` filled on `plotly_click`/hover; bigger triangles on
   `(hover:none)`; a `<details>` list of every move for the chosen years.

Medium:
7. **Contrast:** pressed buttons white on George green 3.39:1 / Raju orange
   3.76:1 (61) → `color:#000`; `.grid td` white on `--same` 2.69:1 light,
   harder 3.0 / easier 2.55 dark (77); runner colours as 14 px text (George
   on white 3.39, Duncan on dark 4.19) → separate text shades.
8. **Tap targets:** nav links 33 px (32); leave radios ~13 px (378); calendar
   cells 6.5 px on a phone (453) → fixed 11 px cells in a sideways strip below
   600 px, as the app does; scroll `#lttl` into view after a calendar tap.
9. **All 13 radios share one accessible name** (378): use a
   `<fieldset><legend>`.
10. **Document-wide MutationObserver** in `<head>` (114) runs on every Plotly
    hover; call a `labelStack(table)` after each `.stack` render instead.
11. **Working table 1,409 px wide on a phone** (571, two `min-width:22em`
    columns at 95): stack below 600 px or put the "how" texts on a second row.
12. **Charts have no accessible name:** `role="img"` + `aria-label` on
    `#hist`, `#sk1`–`#sk3`, `#tfig`, `#rfig`.

Low:
13. **Payload** (D ≈ 540 KB): unused `trend.*.M0n/M5n`, `runs[].b0`,
    `now[].M*.how`, most of `fair.*.synthetic`; `trend.*.sats` identical in
    all five keys; `hist` derivable from `cal.p`; `calc` repeats `cal.p` as
    strings (~80 KB).
14. **Mixed date formats:** `dmy` (305) gives 28/11/2026; elsewhere 28 Nov
    2026; Plotly `%d %b %Y` gives "05 Dec" → one UK formatter, `%-d`.
15. **Mixed minus signs:** U+2212 at 356, hyphen in `pc`, the hero (329) and
    `calc`.
16. **Year range can be inverted** (313) → "2026–2017: 0 head-to-heads".
17. **Smaller:** `.cols` `minmax(320px,1fr)` overflows at 320 px →
    `minmax(min(100%,320px),1fr)`; `.snum` overflows its 11.5em column by
    12 px; `aria-invalid` has no visible style (365); `#lf*` keeps its fixed
    height after purge (506); dead CSS `.caldet`, `.tag`, `.seg`,
    `.nrow`/`.ntrack`/`.nbar`/`.nmed`/`.nlab`.
18. **`scenario_tree.html`:** `--same` differs from the proposal's; white
    `.pill.S` text 3.6:1; `.split` is `nowrap` (~400 px) and likely clips at
    390 px; `build_proposal.py` ~344 skips the `</` escape applied at ~337.

Checked and fine: no listener bound twice; every chart redraws on a theme
change via `draws`; the calendar ResizeObserver doesn't loop; no
divide-by-zero; the direction rule, the tie-rank claim and the steadiness
share (65% vs 29%, George regular); the places tables and "42 of 217".

Not checked by any review: a real phone at 390 px with touch, the artifact's
CSP for jsdelivr / Google Fonts, the "10% to 15%" handicap agreement claim.
