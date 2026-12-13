# Target Changes, Existing vs New Method: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show what beating or missing the target does to the next target under each method, at any run count, then place every real run by George, Raju and Duncan in one of those groups.

**Architecture:** A new module works out the effect of one run on either method's target, lists every possible group, and sorts the real histories into them. `build_target_tree.py` is rewritten as the page over that module and still writes `output/target_tree.html`.

**Tech Stack:** Python 3.14, pandas, numpy, DuckDB (read-only), hand-written HTML. No new dependencies.

**Spec:** Part A of this file. There is no separate spec.

All paths are relative to `adhoc/target_methods/`.

---

# Part A: what will be shown

## Three choices made for you (say if any is wrong)

1. **"Next target" means the target for that runner's next run in the same mode, supposing it takes place in a week's time** (Raju, 13 Dec 2026). It uses the runs up to and including the day in question, whatever was really run afterwards, so exactly one run joins, except on a day with two parkruns.
2. **A run exactly equal to the target counts as missed**, as the current page and the proposal do. This affects 5 runs under the existing method and 3 under the new one. They are flagged.
3. **The current tree page is replaced, not added to.** Its 390-scenario count makes "harder" look more likely than "easier", which is wrong. The new count gives each place the new run can land, and each run that can leave, equal weight. Where a target sits inside a gap, half the gap counts as beating it and half as missing it.

## Reading order on the page

Beat or missed the target, then harder / same / easier, then the group, then when it occurs. Both methods sit side by side.

## Existing method: how far the target moves from the median

The target is the middle run, so each group is a number of **places** up (harder) or down (easier).

**13 runs, one in, one out**

| Result | Next target | Move | When it occurs | Share of all |
|---|---|---|---|---|
| Beat (50%) | Harder | **One place up**: old 6th, or the new run if it landed between 6th and 7th | Any of 7th to 13th leaves | 26.9% |
| Beat | Same | None | Any of best to 6th leaves | 23.1% |
| Missed (50%) | Easier | **One place down**: old 8th, or the new run if it landed between 7th and 8th | Any of best to 7th leaves | 26.9% |
| Missed | Same | None | Any of 8th to 13th leaves | 23.1% |

Any odd number of runs from 3 works this way. With 1 run the new run simply replaces it, so "same" cannot happen.

**Even number of runs, one in, one out.** The target is halfway between the two middle runs, so a half-place move is possible. For 12 runs (6th and 7th in the middle):

| Result | Next target | Move | When it occurs | Share of all |
|---|---|---|---|---|
| Beat | Harder | One place up | Lands ahead of 6th, and 7th or slower leaves | 23.1% |
| Beat | Harder | Half a place up | Lands ahead of 6th and 6th leaves, or lands between 6th and the target and 7th or slower leaves | 5.8% |
| Beat | Same | None | Lands ahead of 6th, and best to 5th leaves | 19.2% |
| Beat | **Easier** | Half a place down | Lands between 6th and the target, and 6th or faster leaves | 1.9% |

Missing the target is the exact mirror, including 1.9% where it is missed and still gets **harder**. The current page says this never happens. That is true only for an odd number of runs.

**One in, none out (the run count grows).** "Same" cannot happen.

| Runs before | Beat | Missed |
|---|---|---|
| Odd | Half a place up, always | Half a place down, always |
| Even | Half a place up (the faster middle run), or **the new run becomes the target** if it landed between that run and the target | Mirror image |

## New method: what happens to the 2nd and 4th best times

The target sits halfway between the 2nd and 4th best times, so each change is described by whether each of those two times gets faster or slower. With one run in and at most one out they never move in opposite directions. Formulas are not used as labels; the seconds are worked through in each group's example.

| Tier, by average size | Harder | Easier | Share of all, harder / easier |
|---|---|---|---|
| 1. Biggest | 2nd and 4th both faster | 2nd and 4th both slower | 11% / 11% |
| 2. Middle | Only 2nd faster | Only 2nd slower | 2% / 2% |
| 3. Smallest | Only 4th faster | Only 4th slower | 11% / 11% |
| No change | Neither changes | Neither changes | 52% |

The order holds on average. In a single week tier 3 can beat tier 2. Within harder and easier, groups are listed in tier order.

**Beat the target (21.4% of all; 13 runs, one in, one out)**

| Next target | 2nd and 4th times | When it occurs | Share of all |
|---|---|---|---|
| Harder | Both faster | Faster than 2nd; 4th or slower leaves | 11.0% |
| Harder | Only 2nd faster | Faster than 2nd; 2nd or 3rd leaves | 2.2% |
| Harder | Only 4th faster | Between 2nd and target; 4th or slower leaves | 5.5% |
| Same | Neither changes | Faster than 2nd and best leaves, or between 2nd and target and 3rd leaves | 1.6% |
| **Easier** | Only 2nd slower | Between 2nd and target; best or 2nd leaves | 1.1% |

**Missed the target (78.6% of all)**

| Next target | 2nd and 4th times | When it occurs | Share of all |
|---|---|---|---|
| **Harder** | Only 4th faster | Between target and 4th; 4th or slower leaves | 5.5% |
| Same | Neither changes | Slower than 4th and 5th or slower leaves, or between target and 4th and 3rd leaves | 50.0% |
| Easier | Both slower | Slower than 4th; best or 2nd leaves | 11.0% |
| Easier | Only 2nd slower | Between target and 4th; best or 2nd leaves | 1.1% |
| Easier | Only 4th slower | Slower than 4th; 3rd or 4th leaves | 11.0% |

## Fewer than 13 runs

Two things change: how many runs there are, and whether one leaves at all.

| | Existing: harder / same / easier | New: harder / same / easier | New: chance of beating it |
|---|---|---|---|
| 13, one out | 27 / 46 / 27 | 24 / 52 / 24 | 21% |
| 8, one out | 33 / 33 / 33 | 33 / 33 / 33 | 33% |
| 5, one out | 30 / 40 / 30 | 40 / 20 / 40 | 50% |
| 12, none out | 50 / 0 / 50 | **31 / 69 / 0** | 23% |
| 8, none out | 50 / 0 / 50 | **44 / 56 / 0** | 33% |
| 5, none out | 50 / 0 / 50 | **67 / 33 / 0** | 50% |

- **From 4 runs up, the new target can never get easier while the run count is growing.** Nothing leaves, so a slower run cannot move up. This is a real bias in the new method: building up runs makes the target harder without any change in form.
- **At 4 or more runs** the new method's groups are the ten above. With none out, only "both faster", "only 4th faster" and "neither changes" can happen.
- **At 1 to 3 runs** there is no 4th best, so the target uses 2nd and 3rd, best and 2nd, or the one run. The same labels then describe the faster and the slower of the two runs used.

With 1 or 2 runs the two methods give the same target from the same runs.

## Real histories: what to expect

Measured on 13 Dec 2026, on 886 runs: George 328 regular and 36 🛒, Raju 332, Duncan 177 and 13 🛒. The methods look back different lengths (91 days, or the latest 13 runs in 182 days), so the same run can be an exception in one and not in the other. Because the next target is always a week on, long breaks between runs do not show up as several runs leaving at once.

| | Existing | New | Could it belong to a group? |
|---|---|---|---|
| **In a group** | 842 | 873 | Yes |
| **Two or more runs leave in the same week**, when an earlier week had two runs | 14 | 0 | **Sometimes.** Yes if the net effect matches a group: 11. No if it does not, such as 1.5 places at once: 3 |
| **Equal times**: the target passes to another run with the same time | 15 | 0 | **Yes by position, no by time.** It moved a place, but the target did not change as that group expects. The new method's groups go by the times, so equal times simply mean no change |
| **No target before**: first run in that mode, or first after a long break | 11 | 9 | **No.** There was nothing to beat. A head-to-head would borrow the other mode's target |
| **Two parkruns in one day** | 4 | 4 | **No.** The first changes nothing that day, and both then join together |

Each run gets one label per method: *in a group*, *exception, fits [group]* or *exception, fits none*, with the reason. The checks are applied in this order: no target before, two in a day, two or more leaving, equal times.

Every run that fits no group also gets its own sentence saying why, in a separate section: the dates, what expired, and which limit it breaks (added 13 Dec 2026 at Raju's request).

The page shows, per method, a table of groups by the five runner-modes, with counts, percentages and the median change in seconds, then the exceptions. A cross-table then shows how the same run moved each target, and a filterable list holds every run. Duncan 🛒 has 13 runs, so its percentages are shown with the count and no conclusion is drawn.

**Not included:** methods M6 to M8, changes to the proposal page or the app, publishing, and any comparison of real shares with the theoretical ones.

---

# Part B: how it will be built

## Global Constraints

- Methods are `"M0"` (existing) and `"M5"` (new), as in `build_report.py`. Reuse its `window_runs`, `pair_ranks`, `load`, `resolve_db`, `fmt_time`, `FACETS`. Do not write a second copy.
- Databases are opened read-only. Nothing outside `adhoc/target_methods/` changes.
- Real counts are never asserted, as they move every week. Assert totals instead.
- Page text: "harder" = the target time gets faster; "easier" = slower. "Existing method", "New method", 🛒 for buggy. Runner order George, Raju, Duncan. Dates like 3 Oct 2026. No horizontal page scroll at 390 px; wide tables scroll inside their own box.
- Work on `dev`. Do not push or publish. `build_target_tree.py`, `README.md` and `CHANGELOG.md` already hold uncommitted work (the existing-method tree, 13 Dec 2026). Commit it on its own before Task 1.

## Review Focus

- Two runs with equal times at the edge of the target: the label must say the target did not move, not "harder".
- Two parkruns on one day: both runs listed once each, neither counted in a group.
- A break longer than the look-back: "no target before" for the first run back, never a crash or a zero target.
- A second run within the same week, such as Christmas Day then Saturday: it must not count towards the first run's next target.
- 1 to 3 runs under the new method: uses the fallback runs, and no label mentions a 4th best that does not exist.

### Task 1: The arithmetic and the list of groups

**Files:** Create `scripts/target_changes.py`. Its tests are `self_check()` in the same file, this folder's convention.

**Interfaces, produces:**
- `slots(method: str, n: int) -> tuple[int, int]`: 1-based ranks whose midpoint is the target. M0 is `((n + 1) // 2, n // 2 + 1)`; M5 is `pair_ranks(n, 1, 3)` plus one.
- `Effect = namedtuple("Effect", "beat direction places fast slow seconds")`: `direction` is `"H"`, `"S"` or `"E"` from the target times; `places` is negative for up; `fast` and `slow` say whether the faster and the slower run behind the target got `"faster"`, `"same"` or `"slower"`, by time.
- `effect(method: str, old: list[float], x: float, out: tuple[int, ...]) -> Effect`: `old` is sorted fastest first, `out` the 1-based ranks leaving.
- `group(method: str, e: Effect) -> tuple`: `(beat, direction, places)` for M0, `(beat, direction, fast, slow)` for M5.
- `shares(method: str, n: int, leaving: int) -> dict[tuple, Fraction]` for `leaving` 0 or 1, and `occurs(method: str, n: int, leaving: int) -> dict[tuple, dict[int, tuple[int, ...]]]`, mapping a group to {number of old runs faster than the new one: ranks leaving}.
- `catalogue(method: str) -> set[tuple]`: every group over n = 1 to 16 (M0) or 1 to 13 (M5), leaving 0 or 1. M5 at 13 always has one leaving.

`places` is the mean rank of the new target's runs minus that of the old target's runs, both ranked among the old runs plus the new one. For `shares`, each landing gap weighs 1/(n + 1) and each leaving rank 1/n. A gap holding the target is split in half. For M5 at n ≥ 4, average the cases with the target before and after the 3rd best.

- [ ] **Step 1: Write `self_check()`** with these assertions, and an `if __name__ == "__main__"` that runs it:

```python
t13 = [1260, 1280, 1294, 1300, 1310, 1318, 1325, 1333, 1340, 1349, 1358, 1370, 1385]
assert effect("M0", t13, 1270, (13,)) == (True, "H", -1, "faster", "faster", -7)
assert effect("M0", t13, 1345, (1,))[:3] == (False, "E", 1)
assert effect("M5", t13, 1250, (13,)) == (True, "H", -1, "faster", "faster", -13)
assert group("M5", effect("M5", t13, 1284, (1,))) == (True, "E", "slower", "same")  # beat it, yet easier
assert effect("M0", t13[:12], 1320, (1,))[:3] == (True, "E", .5)   # even count only
assert effect("M0", t13[:12], 1320, ())[:3] == (True, "H", 0)      # the new run becomes the target
assert effect("M5", [1300, 1320], 1305, ())[:2] == (True, "E")     # 2 runs growing to 3
assert effect("M0", [1300, 1310, 1310], 1320, (1,))[1:3] == ("S", 1)  # equal times
tot = lambda m, n, k: {(b, d): sum(v for g, v in shares(m, n, k).items() if g[:2] == (b, d)) for b in (True, False) for d in "HSE"}
F = Fraction
assert tot("M0", 13, 1) == {(True, "H"): F(49, 182), (True, "S"): F(42, 182), (True, "E"): 0,
                            (False, "H"): 0, (False, "S"): F(42, 182), (False, "E"): F(49, 182)}
assert tot("M5", 13, 1) == {(True, "H"): F(34, 182), (True, "S"): F(3, 182), (True, "E"): F(2, 182),
                            (False, "H"): F(10, 182), (False, "S"): F(91, 182), (False, "E"): F(42, 182)}
for m in ("M0", "M5"):
    for n in range(1, 14):
        s = tot(m, n, 1)
        assert s[True, "H"] + s[False, "H"] == s[True, "E"] + s[False, "E"]   # steady form: no drift
for n in range(4, 13):
    s = tot("M5", n, 0)
    assert s[True, "E"] == s[False, "E"] == 0                                 # growing: never easier
assert len(catalogue("M0")) == 10
assert len(catalogue("M5")) == 10
assert not any({"faster", "slower"} <= set(g[2:]) for g in catalogue("M5"))   # never opposite ways
```

- [ ] **Step 2: Run** `python scripts/target_changes.py`. Expected: fails with `NameError`.
- [ ] **Step 3: Implement the functions above.** Rank ties in list order, so equal times give a place move with direction `"S"`.
- [ ] **Step 4: Run it again.** Expected: exits 0.
- [ ] **Step 5: Commit** `adhoc(target_methods): target change groups for both methods at any run count`.

### Task 2: Sort the real histories

**Files:** Modify `scripts/target_changes.py`.

**Interfaces:**
- Consumes: Task 1, and `window_runs`, `load`, `resolve_db`, `FACETS` from `build_report`.
- Produces: `history(runs: pd.DataFrame, series: dict) -> pd.DataFrame`, one row per run and method, with columns `athlete_name, mode, run_date, short_name, time_seconds, method, n_before, n_after, n_out, target_before, target_after, equals_target, group, places, status, reason, why`. `why` is a full sentence for every row with `status == "none"`, else `""`.
- `status` is `"in"`, `"fits"` or `"none"`. `group` is `None` when `status` is `"none"`. `reason` is `""` or one of `"no target before"`, `"two in a day"`, `"two or more left"`, `"equal times"`.

Under M5, groups go by the times, so `"equal times"` never applies.

Windows are compared by position in the series, not by time, so equal times stay distinct. `"two or more left"` is `"fits"` when its group (for equal times, the group for the same position) is in `catalogue(method)`, else `"none"`. `"equal times"` applies when at most one run left and the group is still not in the catalogue, which only equal times can cause. It is always `"fits"`, and `group` holds the group for the same position with no equal times.

- [ ] **Step 1: Extend `self_check()`** with a made-up runner, weekly Saturdays from 3 Jan 2026 unless stated, checking `status` and `reason`:
  - the first run: `("none", "no target before")` under both methods;
  - two weekly runs, then one 200 days later: the second is `"in"`, the third `("none", "no target before")`;
  - two runs on one date, after five weekly ones: both `("none", "two in a day")`;
  - runs on days 0, 3, 14, 21 and 91: the last has `n_out == 2` and reason `"two or more left"` under M0; a run two days after another does not count in the first one's `n_after`;
  - the final run has a `target_after` equal to `RULES[method]` a week later;
  - every run appears exactly once per method.
- [ ] **Step 2: Run** `python scripts/target_changes.py`. Expected: fails on `history`.
- [ ] **Step 3: Implement `history`.** After building it, assert for every row that `target_before` and `target_after` equal `RULES[method]` on the day and a week on, the second from the runs up to and including that day, and that rows per method equal `len(runs)`.
- [ ] **Step 4: Run it on the real database** and print status and reason counts per method. Expected: 886 rows per method if no new runs have arrived, with counts matching the table in Part A. Explain any difference before going on.
- [ ] **Step 5: Commit** `adhoc(target_methods): real runs sorted into target change groups`.

### Task 3: The page, what can happen

**Files:** Rewrite `scripts/build_target_tree.py` (keep its colours, pills, stacked bars and tree connectors). Output stays `output/target_tree.html`.

**Interfaces:** Consumes `shares`, `occurs`, `effect`, `group`. Produces `group_label(method: str, key: tuple) -> str`, used again in Task 4, for example `"One place up"`, `"New run becomes the target"`, `"Both faster"`, `"Only 4th faster"`, `"Neither changes"`.

- [ ] **Step 1: Write the page's checks**: every percentage comes from `shares`; each method's shares add up to 1 at every run count; every group has a label, and no two groups with the same result and direction share one.
- [ ] **Step 2: Build the sections**, in this order:
  1. A summary: one stacked harder / same / easier bar per method, split by beat and missed.
  2. **If you beat the target** and **If you miss it**, the two methods side by side. Each opens in the order direction, group, when it occurs, with a worked example from `t13`. For the new method the example shows both times before and after, then the target, for example "2nd 21:20 to 21:10, 4th 21:40 to 21:34, so the target goes from 21:30 to 21:22". Show the size tier beside each new-method group.
  3. **With fewer than 13 runs**: a run-count selector (1 to 13) and a "one leaves / none leaves" switch that redraw section 2. Every state is built in advance and shown or hidden. Below it sits the summary table from Part A, all run counts included. "None leaves" is disabled at 13 for the new method, with the reason beside it.
- [ ] **Step 3: Run** `python scripts/build_target_tree.py`. Expected: the file is written and the 13-run figures match Part A.
- [ ] **Step 4: Look at it** in Chrome at 1470 and 390 px, in light and dark themes: no page overflow, no script errors, selector usable by keyboard.
- [ ] **Step 5: Commit** `adhoc(target_methods): target page starts from beat or missed, at any run count`.

### Task 4: The page, what did happen

**Files:** Modify `scripts/build_target_tree.py`, `README.md`, `CHANGELOG.md`.

**Interfaces:** Consumes `history` and `group_label`.

- [ ] **Step 1: Write the checks**: for each method and runner-mode, groups plus exceptions add up to that runner-mode's runs; the cross-table total equals the runs with a direction under both methods.
- [ ] **Step 2: Build the sections**:
  1. Per method, groups down the side and the five runner-modes across, count then percentage, in beat and missed blocks.
  2. Exceptions, the same columns, one row per reason, split into "fits a group" and "fits none", each with the plain explanation from Part A.
  3. **Runs that fit no group**: per method, every such run with its `why`, grouped by reason.
  4. Cross-table: existing harder / same / easier against new harder / same / easier, for all runs or one runner-mode.
  5. Every run, filterable by runner-mode, method status and group: date, parkrun, time, and per method the target before and after, the margin and the group or the reason.
- [ ] **Step 3: Run the build and look at it** as in Task 3. Check three runs by hand against the database, one of them an exception.
- [ ] **Step 4: Update `README.md` and `CHANGELOG.md`**, replacing the text on 390 scenarios.
- [ ] **Step 5: Commit** `adhoc(target_methods): every real run placed in a target change group`.
