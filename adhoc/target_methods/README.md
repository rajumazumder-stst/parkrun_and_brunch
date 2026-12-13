# Target methods

**Question (2 Nov 2026).** The head-to-head target is each runner's median
time over the 91 days before the race, per mode (regular or buggy). Would a
different target change who wins, and which is fairer? Four candidates are
tested against it:

| | Target | Too few runs |
|---|---|---|
| **M0** (current) | median of the same-mode runs in the 91 days before | — |
| **M5** | the latest 13 same-mode runs in the 182 days before; midpoint of 2nd and 4th-best | 3 runs: 2nd and 3rd · 2: best and 2nd · 1: that run · bridged with its own handicaps: **George 12%, Duncan 5%** (the database's 13% and 15%) |
| **M6** | the latest 13 same-mode runs in the 182 days before; the point 3/14 of the way along them (Weibull position): the 3rd-best of 13 | the point moves towards the best, and is the best below 4 runs · **buggy floor**: under 5 buggy runs, the regular target × (1 + handicap) |
| **M7** | as M6 at the 25% point: halfway between the 3rd and 4th-best of 13 | as M6 |
| **M8** | M5 | M5's, handicaps included, plus the **buggy floor** |

Dropped after the fairness review below, on 10 Dec 2026:
- **M1**: 91 days, best/3rd-best midpoint.
- **M2**: latest 13, best/3rd-best.
- **M4**: latest 13, median.

**M3** (asymmetric smoothing) was dropped on 2 Nov 2026. It changed 41 winners,
in the same direction as the good-day targets. Their
numbers are in `CHANGELOG.md` and `results/reviews/`.

## Fairness review (10 Dec 2026)

The owner set the framework first:
- a win means **"closest to your good days"**, so the target should be a good day, not a typical one;
- the tests that count are **equal win odds** (no edge from pace or how often you run), **rewards real improvement**, and **stable with few runs**;
- buggy contests are **judged separately**;
- the edge a good-day target gives a steady runner is **weighed**, not ruled out.

`scripts/fairness.py` measures every method the same way: real head-to-heads
re-run with each runner's time redrawn from their own target window (form
unchanged), bootstrap noise in each target, and synthetic runners. One reviewer
per method then judged it against the framework (`results/reviews/`, written
when the candidates were M0, M1, M2, M4 and M5).

What they found:
- **The medians (M0, M4) are fair but answer the other question**, "who beat
  their typical day". M0 sets some buggy targets from 1–3 runs; M4 reaches back to
  stale ones.
- **Fixed ranks (M1, M2, M5) make a short window easier.** Best/3rd of 3 runs is
  your best and worst, near a median; best/3rd of 13 is a good day. So a runner
  with few recent runs, which means every buggy runner, gets a softer target. With
  form unchanged, buggy runs would win 55–68% of their contests where 45–46% is
  fair.
- **Every good-day target gives a steady runner an edge.** It cannot be had
  without one. Its size depends on how near the best the target sits.

M6 and M7 were added on 10 Dec 2026 to fix the run-count problem. They use a
point that scales with the number of runs, plus the buggy floor. With form
unchanged, over 3 seeds:

| | M0 | M5 | M6 | M7 | M8 |
|---|---|---|---|---|---|
| Built-in edge in wins, George / Raju / Duncan | −1.7 / +1.6 / +0.2 | +4.7 / −3.3 / −1.3 | +2.1 / −0.2 / −1.9 | +1.0 / +0.6 / −1.6 | +4.4 / −2.6 / −1.7 |
| Buggy win rate, George / Duncan (fair 45% / 46%) | 46% / 42% | 55% / 62% | 42% / 39% | 42% / 41% | 53% / 55% |
| Weekly runner vs 3-weekly, weekly wins | 49–51% | 39–41% | 50–51% | 50–52% | 38–41% |
| Steady (2% spread) vs streaky (5%), steady wins | 50% | 67–68% | 67–68% | 65% | 68% |
| Improver wins in the 12 weeks after a 3% gain | 61–64% | 62–63% | 61–63% | 61–63% | 61–63% |

**M8 tests whether the floor alone mends M5.** It mends part of it. Buggy
targets on 1–4 runs are now bridged, but M5's fixed ranks still soften those on
5–8 runs, so buggy runs still win 53–55%. The frequency edge is untouched: it
comes from the fixed ranks, not from the floor.

**M6 and M7 remove the run-count edge and keep the good-day meaning.** What
separates them is only the steadiness edge (67% against 65%). The buggy floor
bridges 5 of 26 buggy targets (George 2, Duncan 3). Their buggy win rates sit
slightly *under* fair. That is 26 contests, so a win or two.

Caveats. The win-odds test redraws from the same runs that set each target,
which flatters small windows. The synthetic runners have one mode, so the floor
shows only in the real data. The buggy figures rest on 26 contests.

## Judgement calls

- **Only the target changes.** The handicap bridge (from the other mode when
  this one has no runs, with each method's own window), the demote rule, the
  rounding of `pct_diff` and the standard competition ranking are the app's.
  M0 is reproduced row for row against `v_head_to_head` before anything is
  compared (`check_m0`). The script stops if that fails.
- **The buggy floor** (M6, M7, M8) is the same bridge, also taken when a buggy
  run has fewer than 5 buggy runs in its window and some regular ones. With no
  regular runs, the buggy target stands. It applies to buggy runs only: a
  regular target on few runs (a comeback) has nothing to borrow from.
- **Verdicts** use `method_impact.py`'s ladder against M0. First match wins:
  winner changed, places changed, roster changed, gained / lost, margin only
  (≥ 0.01 pts), unchanged.
- **Spread chart.** For each Saturday from the first head-to-head on, per runner
  and mode, it takes every run in that method's window as a % from that
  Saturday's target and shows the best, Q1, median, Q3 and worst. There is no
  bridge and no floor, as in `v_saturday_targets`.
- **Each run against its target.** The head-to-head target (bridge and floor
  included) worked out for every run from the first head-to-head on, not
  only head-to-head runs, so a method can be read against a runner's whole
  record. On head-to-head runs it equals `pct_diff`; the script asserts so.
- **Working tables.** Every target that decided a result says how it was
  worked out:
  - A median of an odd number of runs is one run, given by its date.
  - A median of an even number is the midpoint of the two middle times.
  - M5 lists the best to the 4th-best times.
  - M6 and M7 name the run their point falls on, or the two runs it falls between.
  - A bridged target shows the other kind's target, the handicap, the
    working behind it, and why it was bridged.
- **M5's fallbacks** (and M8's): 2nd and 4th-best with 4 runs or more, 2nd
  and 3rd with 3, best and 2nd with 2, the one run with 1 (`pair_ranks`).
  Until 10 Dec 2026 two runs gave the slower one. That change moved one winner
  under each, Osterley on 21 Aug 2021.

## Answer (data to 5 Dec 2026, 217 head-to-heads)

| | 1sts George | Raju | Duncan | Winner changed | Places changed | Margin only | Unchanged |
|---|---|---|---|---|---|---|---|
| M0 | 82 | 97 | 39 | | | | |
| M5 | 94 | 96 | 28 | 42 | 4 | 169 | 2 |
| M6 | 91 | 98 | 28 | 41 | 3 | 172 | 1 |
| M7 | 89 | 100 | 28 | 40 | 3 | 172 | 2 |
| M8 | 95 | 96 | 27 | 42 | 4 | 169 | 2 |

(1sts sum to more than 217: a dead heat credits both.) No head-to-head is
gained or lost: every method ranks the same occasions.

Every good-day method changes about 1 in 5 winners against the median, mostly
to George, the steadiest runner. M6 and M7 take fewer wins from Raju than M5,
because they no longer soften the buggy targets George and Duncan
race him with.

Median drop in target against M0, per runner and mode:

| | George | George 🛒 | Raju | Duncan | Duncan 🛒 |
|---|---|---|---|---|---|
| M5 | 2.5% | 1.3% | 3.0% | 3.8% | 0.4% |
| M6 | 2.5% | 2.4% | 3.1% | 3.4% | 3.7% |
| M7 | 2.3% | 2.0% | 2.7% | 3.2% | 2.5% |
| M8 | 2.5% | 1.3% | 3.0% | 3.8% | 1.7% |

Under M5 and M8 the buggy targets barely drop, which is the run-count softness
at work. Under M6 and M7 they drop about as much as the regular ones.

## Rerun

```bash
source ~/Documents/Python\ scripts/env/bin/activate
python adhoc/target_methods/scripts/build_report.py
python adhoc/target_methods/scripts/fairness.py        # optional: [seed [out.json]]
python adhoc/target_methods/scripts/build_proposal.py  # the M5 proposal page for George and Duncan
```

`build_proposal.py` writes `output/proposal.html` (gitignored): M0 against M5
only, from `proposal_template.html` plus the same arithmetic as the report. It
also counts what one new run does to next week's target, for M5 and for today's
median over the same 13 runs, every tie pattern weighted equally (4,096 patterns,
798,720 scenarios per method), and asserts that a run faster than the one leaving
never makes the target easier. It also copies `scenario_tree.html` to `output/`:
the same scenarios as a tree, with counts and shares at every branch.

`build_target_tree.py` writes `output/target_tree.html` (gitignored), a separate
page for Raju's review that the proposal does not link to. It starts from
whether a run beat the target, then shows whether the next target gets harder,
stays or gets easier under M0 and M5, for 1 to 13 runs, and sorts every real run
into those groups. The arithmetic and its checks are in `target_changes.py`
(`python adhoc/target_methods/scripts/target_changes.py` runs them and prints
the real counts):
- **Next target** is the target a week after the run, supposing no other run in
  between, whatever was really run afterwards.
- **M0's groups** are places moved in the ranking (one, half, or the new run
  becoming the target). **M5's** say whether the 2nd and 4th best each got
  faster or slower, in three tiers by average size.
- **Shares** weigh every landing place and every run leaving equally. The earlier
  390-scenario count did not, which made harder look likelier than easier.
- **Runs that fit no group** (first runs, returns after a long break, two
  parkruns in a day, some weeks when two runs expire together) each carry a
  sentence saying why.

Simulated figures are read from every `results/fairness*.json` and shown as
ranges over the seeds: run `fairness.py <seed> results/fairness_seedN.json`
to add one.

**Not ready to share.** `PROPOSAL_REVIEW.md` lists what four reviews found on
10 Dec 2026. Everything that needed no decision was done on 11 Dec; its
Status section lists what still waits on Raju.

It writes `output/target_methods.html` (about 7 MB, gitignored; open it
directly or through `python -m http.server`) and `results/summary.csv`. Run
time is about 20 s. It reads the database `parkrun_core.resolve_db()` picks
(`PARKRUN_DB`, else the local source of truth, else the snapshot), read-only,
so it takes whatever the latest refresh loaded; the page and the console
both say the date of the latest run. The page loads plotly.js from jsDelivr, so viewing it needs a
network connection. `fairness.py` (about 10 s) writes `results/fairness.json`
from the same database; pass other seeds to check its numbers are not luck.
