"""What one new run does to the next target, existing method (M0) against new (M5),
at any run count, and every real run sorted into those groups.

    python adhoc/target_methods/scripts/target_changes.py    # checks, then the real counts

The existing target is the median, so its groups are places moved. The new one is
halfway between the 2nd and 4th best, so its groups say whether each of those two
times got faster or slower. build_target_tree.py draws the page from this.
"""
from __future__ import annotations

from collections import defaultdict, namedtuple
from fractions import Fraction

import numpy as np
import pandas as pd

import build_report as b

T13 = [1260, 1280, 1294, 1300, 1310, 1318, 1325, 1333, 1340, 1349, 1358, 1370, 1385]   # the worked example


Effect = namedtuple("Effect", "beat direction places fast slow seconds")


def slots(method: str, n: int) -> tuple:
    """The two ranks (1-based) the target sits halfway between; an odd median is one run twice."""
    if method == "M0":
        return (n + 1) // 2, n // 2 + 1
    i, j = b.pair_ranks(n, *b.PAIR[method])
    return i + 1, j + 1


def _moved(old, new):
    return "faster" if new < old else "slower" if new > old else "same"


def effect(method: str, old: list, x: float, out: tuple) -> Effect:
    """One run of time x joins `old` (sorted, fastest first) and the ranks in `out` leave.
    places: how far the target moves in the ranking of old runs plus the new one, negative for up.
    The new run ranks behind any equal time, and equal to the target counts as missed."""
    pooled = sorted([(t, i) for i, t in enumerate(old, 1)] + [(x, len(old) + 1)])
    (a, c), (a2, c2) = ([rs[k - 1] for k in slots(method, len(rs))]
                        for rs in ([r for r in pooled if r[1] <= len(old)], [r for r in pooled if r[1] not in out]))
    target, after = (a[0] + c[0]) / 2, (a2[0] + c2[0]) / 2
    at = pooled.index
    return Effect(bool(x < target), "H" if after < target else "E" if after > target else "S",
                  (at(a2) + at(c2) - at(a) - at(c)) / 2, _moved(a[0], a2[0]), _moved(c[0], c2[0]), after - target)


def group(method: str, e: Effect) -> tuple:
    return (e.beat, e.direction, e.places) if method == "M0" else (e.beat, e.direction, e.fast, e.slow)


def _cases(method: str, n: int, leaving: int):
    """Every scenario with no two times equal: (group, old runs faster than the new one, rank
    leaving, share). Each landing gap and each run leaving is equally likely. The gap holding
    the target counts half as beating it, half as missing it. Where a run sits between the two
    the target uses, the target is taken before it and after it, half each."""
    i, j = slots(method, n)
    shifts = (2, -2) if j - i > 1 else (0,)
    for shift in shifts:
        old = [10 * k + (shift if i < k < j else 0) for k in range(1, n + 1)]
        target, edge = (old[i - 1] + old[j - 1]) / 2, [0, *old, 10 * n + 10]
        for p in range(n + 1):
            lo, hi = edge[p], edge[p + 1]
            xs = [(lo + target) / 2, (target + hi) / 2] if lo < target < hi else [(lo + hi) / 2]
            outs = [(k,) for k in range(1, n + 1)] if leaving else [()]
            for x in xs:
                for out in outs:
                    yield (group(method, effect(method, old, x, out)), p, out,
                           Fraction(1, (n + 1) * len(shifts) * len(xs) * len(outs)))


def shares(method: str, n: int, leaving: int) -> dict:
    """{group: share of all scenarios} with n runs before and 0 or 1 leaving."""
    tot = defaultdict(Fraction)
    for g, _, _, share in _cases(method, n, leaving):
        tot[g] += share
    return dict(tot)


def occurs(method: str, n: int, leaving: int) -> dict:
    """{group: {old runs faster than the new one: ranks whose leaving gives that group}}"""
    when = defaultdict(lambda: defaultdict(set))
    for g, p, out, _ in _cases(method, n, leaving):
        when[g][p].update(out)
    return {g: {p: tuple(sorted(r)) for p, r in by.items()} for g, by in when.items()}


def catalogue(method: str) -> set:
    """Every group one run can cause, at any run count in the data. M5 is capped at 13 runs."""
    return {g for n in range(1, 17 if method == "M0" else 14) for k in (0, 1)
            if not (method == "M5" and n == 13 and k == 0) for g in shares(method, n, k)}


COLUMNS = ["athlete_name", "mode", "run_date", "short_name", "time_seconds", "method", "n_before", "n_after", "n_out",
           "target_before", "target_after", "equals_target", "group", "places", "status", "reason", "why"]


def _list(words) -> str:
    words = list(words)
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _several_left(method: str, g: tuple, places: float, n: int, out: tuple, gap: int) -> str:
    """Why a change with two or more runs leaving matches no one-run group."""
    beat, direction = g[:2]
    verb, turn = ("beat" if beat else "missed"), {"H": "harder", "E": "easier"}[direction]
    text = f"By the next run, {gap} days later, " + (f"all {n} earlier runs had left. " if len(out) == n else
                                                    f"{len(out)} of the {n} earlier runs had left: the {_list(map(b.ordinal, out))}. ")
    if method == "M5":
        return (text + f"The run {verb} the target, yet the 2nd and 4th best both got {'slower' if direction == 'E' else 'faster'}. "
                f"With one run leaving, only {'the 2nd can get slower after a beat' if beat else 'the 4th can get faster after a miss'}.")
    if abs(places) > 1:
        return text + f"The target moved {abs(places):g} places {'up' if places < 0 else 'down'}. With one run leaving it can move one place at most."
    if places:
        return text + f"The run {verb} the target, yet the target got {turn} by a whole place. With one run leaving that can be half a place at most."
    return text + f"The run {verb} the target, yet the target got {turn} without moving a place. With one run leaving, a {'beat' if beat else 'miss'} that keeps the place can't do that."


def history(runs: pd.DataFrame, series: dict) -> pd.DataFrame:
    """One row per run and method: the target it was judged against, the target for that runner's
    next run in the same mode (the following Saturday after the latest one), and its group or why not."""
    rows, known = [], {m: catalogue(m) for m in ("M0", "M5")}
    for (athlete, mode), own in runs.groupby(["athlete_id", "mode"]):      # rows in the order of `series`
        s, kind = series[athlete, mode], b.KIND[mode]
        dates, times, names = s["dates"], s["times"], own["short_name"].tolist()
        for method in known:
            def window(day):
                k, end = len(b.window_runs(method, s, day)[0]), int(np.searchsorted(dates, day))
                return list(range(end - k, end))

            days = b.LATEST_DAYS if method in b.LATEST else b.TARGET_WINDOW_DAYS
            for i, day in enumerate(dates):
                later = int(np.searchsorted(dates, day, "right"))
                nxt = dates[later] if later < len(dates) else np.busday_offset(day + 1, 0, "forward", "Sat")
                before, after = window(day), window(nxt)
                gap, same_day = int((nxt - day).astype(int)), [j for j in range(len(dates)) if dates[j] == day and j != i]
                old = sorted(before, key=lambda j: (times[j], j))
                out = tuple(k for k, j in enumerate(old, 1) if j not in after)
                t0, t1 = (b.target_of(method, times[w]) if w else np.nan for w in (before, after))
                assert (t0, len(before)) == b.RULES[method](s, day)[:2] or not before
                assert (t1, len(after)) == b.RULES[method](s, nxt)[:2] or not after
                g, places, status, reason, why = None, np.nan, "none", "", ""
                if not before:
                    reason = "no target before"
                    last = int(np.searchsorted(dates, day)) - 1
                    why = (f"First {kind} run, so there was no target to beat." if last < 0 else
                           f"The previous {kind} run was on {b._day(dates[last])}, {int((day - dates[last]).astype(int))} days earlier. "
                           f"That is outside the {days}-day look-back, so there was no target to beat.")
                elif not after:
                    reason = "no target after"
                    why = (f"The next {kind} run was on {b._day(nxt)}, {gap} days later. Every run in the {days}-day look-back, "
                           "this one included, had expired by then, so there was no next target.")
                elif same_day:
                    reason = "two in a day"
                    why = (f"One of two parkruns that day, with {_list(names[j] for j in same_day)}. A day's own runs don't count towards its target, "
                           "so both faced the same target and then joined the look-back together. The change can't be put down to either one.")
                else:
                    e = effect(method, [times[j] for j in old], times[i], out)
                    g, places = group(method, e), e.places
                    if method == "M0" and e.direction == "S" and places:      # equal times: the group for the same place move
                        g = (e.beat, "H" if places < 0 else "E", places)
                        reason = "equal times"
                    if len(out) > 1:
                        reason = "two or more left"
                    status = "in" if not reason else "fits" if g in known[method] else "none"
                    assert g in known[method] or len(out) > 1, (method, g, day)
                    if status == "none":
                        why, g = _several_left(method, g, places, len(old), out, gap), None
                rows.append((own["athlete_name"].iloc[0], mode, pd.Timestamp(day), names[i], times[i], method, len(before), len(after), len(out),
                             t0, t1, bool(before) and times[i] == t0, g, places, status, reason, why))
    return pd.DataFrame(rows, columns=COLUMNS)


def self_check() -> None:
    t13, F = T13, Fraction
    assert effect("M0", t13, 1270, (13,)) == (True, "H", -1, "faster", "faster", -7)
    assert effect("M0", t13, 1345, (1,))[:3] == (False, "E", 1)
    assert effect("M5", t13, 1250, (13,)) == (True, "H", -1, "faster", "faster", -13)
    assert group("M5", effect("M5", t13, 1284, (1,))) == (True, "E", "slower", "same")  # beat it, yet easier
    assert effect("M0", t13[:12], 1320, (1,))[:3] == (True, "E", .5)   # even count only
    assert effect("M0", t13[:12], 1320, ())[:3] == (True, "H", 0)      # the new run becomes the target
    assert effect("M5", [1300, 1320], 1305, ())[:2] == (True, "E")     # 2 runs growing to 3
    assert effect("M0", [1300, 1310, 1310], 1320, (1,))[1:3] == ("S", 1)  # equal times
    assert not effect("M0", t13, 1325, (1,)).beat                      # equal to the target: missed

    def tot(m, n, k):
        return {(beat, d): sum(v for g, v in shares(m, n, k).items() if g[:2] == (beat, d)) for beat in (True, False) for d in "HSE"}

    assert tot("M0", 13, 1) == {(True, "H"): F(49, 182), (True, "S"): F(42, 182), (True, "E"): 0,
                                (False, "H"): 0, (False, "S"): F(42, 182), (False, "E"): F(49, 182)}
    assert tot("M5", 13, 1) == {(True, "H"): F(34, 182), (True, "S"): F(3, 182), (True, "E"): F(2, 182),
                                (False, "H"): F(10, 182), (False, "S"): F(91, 182), (False, "E"): F(42, 182)}
    for m in ("M0", "M5"):
        for n in range(1, 14):
            s = tot(m, n, 1)
            assert sum(s.values()) == sum(tot(m, n, 0).values()) == 1
            assert s[True, "H"] + s[False, "H"] == s[True, "E"] + s[False, "E"]   # steady form: no drift
    for n in range(4, 13):
        s = tot("M5", n, 0)
        assert s[True, "E"] == s[False, "E"] == 0                                 # growing: never easier
    assert len(catalogue("M0")) == len(catalogue("M5")) == 10
    assert not any({"faster", "slower"} <= set(g[2:]) for g in catalogue("M5"))   # never opposite ways
    assert occurs("M5", 13, 1)[True, "H", "faster", "same"] == {0: (2, 3), 1: (2, 3)}
    assert occurs("M0", 13, 1)[False, "E", 1] == {p: tuple(range(1, 8)) for p in range(7, 14)}

    # A made-up runner, by day offsets from Saturday 3 Jan 2026: (status, reason) per run, in date order.
    def made_up(days, method, times=None):
        d = np.datetime64("2026-01-03") + np.array(days)
        runs = pd.DataFrame({"athlete_id": 1, "athlete_name": "Test", "mode": "nonbuggy", "run_date": pd.to_datetime(d), "short_name": "Bushy Park",
                             "time_seconds": [float(x) for x in times or [1300 + 7 * i % 50 for i in range(len(days))]]})
        h = history(runs, {(1, "nonbuggy"): {"dates": d.astype("datetime64[D]"), "times": runs["time_seconds"].to_numpy()}})
        assert h.groupby("method").size().to_dict() == {"M0": len(days), "M5": len(days)}   # each run once per method
        return h[h["method"] == method].reset_index(drop=True)

    tags = lambda h: list(zip(h["status"], h["reason"]))  # noqa: E731
    for m in ("M0", "M5"):
        assert tags(made_up([0, 7, 207], m)) == [("none", "no target before"), ("none", "no target after"), ("none", "no target before")]
        assert tags(made_up([0, 7, 14, 21, 28, 35, 35, 42], m))[5:7] == [("none", "two in a day")] * 2
        h = made_up([7 * i for i in range(15)], m)
        assert h["target_after"].iloc[-1] == b.RULES[m]({"dates": np.datetime64("2026-01-03") + 7 * np.arange(15),
                                                         "times": h["time_seconds"].to_numpy()}, np.datetime64("2026-04-18"))[0]
        assert (h["n_out"].iloc[-1], set(h["status"].iloc[1:])) == (1, {"in"})
        assert all(bool(w) == (s == "none") for w, s in zip(h["why"], h["status"]))
    h = made_up([7 * i for i in range(10)] + [7 * 17], "M0")
    assert h["n_out"].iloc[9] == 4 and h["reason"].iloc[9] == "two or more left"
    h = made_up([0, 7, 14, 21, 92], "M0", [1300, 1310, 1310, 1320, 1300])              # 1300 expires, 1310 hands over to 1310
    assert tags(h)[3] == ("fits", "equal times") and h["group"].iloc[3] == (False, "E", 1)


if __name__ == "__main__":
    self_check()
    runs, series, *_ = b.load(b.resolve_db())
    h = history(runs, series)
    assert (h.groupby("method").size() == len(runs)).all()
    print(h.groupby(["method", "status", "reason"]).size().to_string())
