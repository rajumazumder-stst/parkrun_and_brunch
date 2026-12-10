# Target methods

**Question (2 Nov 2026).** The head-to-head target is each runner's median
time over the 91 days before the race, per mode (regular or buggy). Would a
different target change who wins? Four candidates were tested against it
(M5 added 9 Dec 2026):

| | Target | Too few runs |
|---|---|---|
| **M0** (current) | median of the same-mode runs in the 91 days before | — |
| **M1** | same 91 days; midpoint of the best and 3rd-best time | 2 runs: their midpoint · 1 run: that run |
| **M2** | the latest 13 same-mode runs in the 182 days before; midpoint of best and 3rd-best | as M1, applied to that set |
| **M4** | the latest 13 same-mode runs in the 182 days before; their median | — |
| **M5** | the latest 13 same-mode runs in the 182 days before; midpoint of 2nd and 4th-best | 3 runs: 2nd and 3rd · 2: the slower · 1: that run |

M4 is the current method with a fixed number of runs instead of a fixed number
of weeks. **M3** (asymmetric smoothing: the target moves ½ of the way to a
faster run and ⅒ of the way to a slower one) was tried and dropped on
2 Nov 2026. It changed 41 winners, all in the same direction as M1 and M2.

## Judgement calls

- **Only the target changes.** The handicap bridge (from the other mode when
  this one has no runs, with each method's own window), the demote rule, the
  rounding of `pct_diff` and the standard competition ranking are the app's.
  M0 is reproduced row for row against `v_head_to_head` before anything is
  compared (`check_m0`). The script stops if that fails.
- **Verdicts** use `method_impact.py`'s ladder against M0. First match wins:
  winner changed, places changed, roster changed, gained / lost, margin only
  (≥ 0.01 pts), unchanged.
- **Spread chart.** For each Saturday from the first head-to-head on, per runner
  and mode, it takes every run in that method's window as a % from that
  Saturday's target and shows the best, Q1, median, Q3 and worst. There is no
  bridge, as in `v_saturday_targets`.
- **Each run against its target.** The head-to-head target (bridge
  included) worked out for every run from the first head-to-head on, not
  only head-to-head runs, so a method can be read against a runner's whole
  record. On head-to-head runs it equals `pct_diff`; the script asserts so.
- **Working tables.** Every target that decided a result says how it was
  worked out:
  - A median of an odd number of runs is one run, given by its date.
  - A median of an even number is the midpoint of the two middle times.
  - M1 and M2 list the best, 2nd and 3rd times; M5 the best to the 4th.
- **M5's fallbacks** take the nearest rank that exists: a rank past the
  slowest run falls back to the slowest. That is the same rule that gives M1
  its fallbacks, one function for both (`pair_mid`). It decides 9 of 459
  targets.
  - A bridged target shows the other kind's target, the handicap and the
    working behind it.

## Answer (data to 5 Dec 2026, 217 head-to-heads)

| | 1sts George | Raju | Duncan | Winner changed | Places changed | Margin only | Unchanged |
|---|---|---|---|---|---|---|---|
| M0 | 82 | 97 | 39 | | | | |
| M1 | 96 | 92 | 29 | 39 | 6 | 169 | 3 |
| M2 | 96 | 90 | 31 | 39 | 5 | 172 | 1 |
| M4 | 80 | 99 | 38 | 19 | 4 | 177 | 17 |
| M5 | 93 | 96 | 29 | 40 | 4 | 172 | 1 |

(1sts sum to more than 217: a dead heat credits both.) No head-to-head is
gained or lost: every method ranks the same occasions. The 3 head-to-heads
since 1 Nov changed no winner or places under M1, M2 or M4.

- **M1, M2 and M5 change about 1 in 5 winners (39–40), all the same way.**
  George gains 11–14 wins; Raju and Duncan lose them. All three set a faster
  target than the median, by more for runners whose times spread wider.
  Median drop in target against M0, per runner and mode:

  | | George | George 🛒 | Raju | Duncan | Duncan 🛒 |
  |---|---|---|---|---|---|
  | M1 | 3.0% | 1.6% | 3.4% | 4.4% | 0.0% |
  | M2 | 3.4% | 2.6% | 4.2% | 5.0% | 3.1% |
  | M4 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
  | M5 | 2.5% | 1.3% | 3.0% | 3.8% | 0.4% |

  A target near your best is harder to beat the further your best sits from
  your typical run, so the most consistent runner gains. That changes what a
  head-to-head means: "who came closest to their good days" instead of "who
  beat their typical run by most".
- **M5 softens M2 without changing its lean.** Stepping back from best/3rd to
  2nd/4th takes about a point off each drop (Duncan 5.0% → 3.8%), but its
  targets are still faster than today's in 95% of rows, and it changes one
  more winner than M2, not fewer: Raju keeps more of his wins (96 against 90),
  Duncan fewer (29 against 31). Moving down the ranks does not turn a
  good-day target into a typical-day one; the median (M4) is where that lean
  disappears.
- **M4 changes 19 winners, with no lean.** Its targets are no faster or slower
  than today's (median change 0.0% for everyone), and the wins tally barely
  moves: George −2, Raju +2, Duncan −1. What changes is how many runs a target
  rests on.

  | Median runs behind a target | George | George 🛒 | Raju | Duncan | Duncan 🛒 |
  |---|---|---|---|---|---|
  | M0 (91 days) | 10 | 4 | 10 | 12 | 3 |
  | M4, M5 (latest 13 in 182 days) | 13 | 7.5 | 13 | 13 | 5 |

  The buggy targets gain most: they rest on 5–7.5 runs instead of 3–4.
  So M4 keeps today's question and answers it from more evidence.

## Rerun

```bash
source ~/Documents/Python\ scripts/env/bin/activate
python adhoc/target_methods/scripts/build_report.py
```

It writes `output/target_methods.html` (about 9 MB, gitignored; open it
directly or through `python -m http.server`) and `results/summary.csv`. Run
time is about 20 s. It reads the database `parkrun_core.resolve_db()` picks
(`PARKRUN_DB`, else the local source of truth, else the snapshot), read-only,
so it takes whatever the latest refresh loaded; the page and the console
both say the date of the latest run. The page loads plotly.js from jsDelivr, so viewing it needs a
network connection.
