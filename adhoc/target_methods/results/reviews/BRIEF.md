# Brief: review one head-to-head target method for fairness

## Context
Three parkrunners (George, Raju, Duncan) differ hugely in pace, so a shared
parkrun is ranked **form-adjusted**: each runner gets a *target* time from their
own recent runs of the same mode (regular, or pushing a buggy), and
`pct_diff = (actual − target) / target × 100`; lowest pct_diff wins (standard
competition ranking). A runner with no same-mode runs in the window gets a
target bridged from the other mode via a buggy handicap. Only the target rule is
under review; everything else is fixed.

Five candidate rules (`adhoc/target_methods/README.md` has the full table):
- **M0** (current): median of same-mode runs in the 91 days before.
- **M1**: same 91 days; midpoint of best and 3rd-best (2 runs: midpoint; 1: that run).
- **M2**: latest 13 same-mode runs within 182 days; best/3rd-best midpoint.
- **M4**: latest 13 within 182 days; median.
- **M5**: latest 13 within 182 days; midpoint of 2nd and 4th-best (fallbacks: nearest existing rank).

## The owner's framework (decided, do not re-litigate)
1. **Meaning of a win: "closest to your good days".** The target should
   represent a good day, not a typical one. Median methods (M0, M4) do not
   match this meaning by design; weigh that honestly, but a method that matches
   the meaning and fails fairness badly is not automatically better.
2. **Fairness tests that count:**
   - **Equal win odds** — with nobody's form changing, each runner should win
     about equally often; no built-in advantage from pace or how often they run.
   - **Rewards real improvement** — a runner genuinely getting fitter should win
     more, soon; the target should not lag months behind.
   - **Stable with few runs** — targets on 1–7 runs (buggy runs, quiet spells)
     should not swing wildly or decide results by luck.
3. **Look-back (91 days vs latest 13 in 182 days): the review decides.**
4. **Buggy judged separately** from regular — a method may suit one mode and not the other.
5. **The steadiness edge: weigh it.** Good-day targets are harder to hit the more
   spread out a runner's times are, so a steady runner wins more. The owner has not
   ruled this fair or unfair — report its size and give a view.

## Evidence
- `/private/tmp/claude-501/s/143830356835/scratchpad/fairness.json` and
  `fairness.py` beside it: shared metrics for **all** methods, computed the same way
  (data to 5 Dec 2026, 217 head-to-heads). Read `fairness.py` to know exactly what
  each number means. Key parts:
  - `null_vs_fair_vs_actual_wins` / `by_athlete_mode`: real head-to-heads re-run
    10⁴-ish times with each runner's time replaced by a random run from the method's
    own window (form unchanged). `exp_win` vs `fair` (1/n per contest) = built-in edge.
    Caveat: draws come from the same runs that set the target (in-sample).
  - `target_noise`: bootstrap CV of each target (% luck from which runs fell in the window).
  - `weekly_jitter`: week-to-week movement of the Saturday target.
  - `synthetic`: simulated runners — steady 2% vs streaky 5% spread; weekly vs
    every-3-weeks; weekly vs a runner who turns up 1 week in 4 (buggy-like);
    a runner improving 3% at week 0 vs a stable rival (P(win) in later windows);
    weeks for the target to absorb 50%/90% of a 3% step.
- `adhoc/target_methods/scripts/build_report.py` (repo root
  `/Users/raju/Documents/repos/parkrun_and_brunch`): the rules (`make_rule`,
  `pair_mid`, `window_runs`), `targets`, `rank`, `load`. Import it to run your own
  probes (see how `fairness.py` does). The database is read **read-only** via
  `parkrun_core.resolve_db()`; never write to it. Python venv:
  `source ~/Documents/Python\ scripts/env/bin/activate`.
- `adhoc/target_methods/README.md`: results so far (winners changed, target drops).

## Your job
Review **only your assigned method**, as a critical reviewer, not an advocate.
Compare against the other methods' numbers where that sharpens the judgement.
You may run extra probes (put scripts in
`/private/tmp/claude-501/s/143830356835/scratchpad/reviews/`), e.g. sensitivity to
outliers such as George's walked runs (54:20, 58:45), how the target depends on the
number of runs in the window, or how it behaves at the buggy fallbacks. Do not edit
anything in the repo.

If you see a small change to your method that would fix its main weakness while
keeping the "good day" meaning, describe it and, if cheap, measure it with the same
harness. Keep it to one variant.

## Output
Write `/private/tmp/claude-501/s/143830356835/scratchpad/reviews/<METHOD>.md`:
1. **Verdict** in two sentences.
2. **Scores 1–5**, separately for regular and buggy, on: meaning fit, equal win
   odds, rewards improvement, stable with few runs. One line of evidence each (numbers).
3. **Steadiness edge**: size, and whether you judge it acceptable here.
4. **Look-back**: what this method's window choice does well or badly.
5. **Biggest risk** in practice, with a concrete example from the data if you can find one.
6. **Variant** (optional): one change, and measured effect if you measured it.
Keep it under ~500 words. Then reply with the same content as your final message.
Plain UK English; dates like "5 Dec 2026"; percentages to 1 dp.
