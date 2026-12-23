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


def mmss(s):
    """m:ss, to a tenth of a second where there is one (a midpoint, or a target through the handicap)."""
    m, sec = divmod(round(float(s), 1), 60)
    return f"{int(m)}:{sec:04.1f}".removesuffix(".0")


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


def _several_left(method: str, e: Effect, n: int, out: tuple) -> str:
    """Why a change with two or more runs leaving matches no one-run group."""
    result = "beat" if e.beat else "miss"
    turn = {"H": "got harder", "S": "stayed the same", "E": "got easier"}[e.direction]
    text = f"{len(out)} of the {n} earlier runs left in the same week: the {_list(map(b.ordinal, out))}. "
    if method == "M5":
        one, two = ("2nd best", "4th best") if n > 3 else ("faster run behind the target", "slower one")
        if e.fast == e.slow:
            return text + f"After a {result}, the {one} and the {two} both got {e.fast}. With one run leaving that can't happen."
        moves = [f"the {nm} {'stayed the same' if m == 'same' else f'got {m}'}" for nm, m in ((one, e.fast), (two, e.slow))]
        return text + f"After a {result}, {' and '.join(moves)}. With one run leaving that can't happen."
    if abs(e.places) > 1:
        return text + f"The target moved {abs(e.places):g} places {'up' if e.places < 0 else 'down'}. With one run leaving it can move one place at most."
    if abs(e.places) == 1:
        return text + f"After a {result}, the target {turn} by a whole place. With one run leaving that can be half a place at most."
    moved = f"moved half a place {'up' if e.places < 0 else 'down'}" if e.places else "kept its place, between other runs than before,"
    return text + f"After a {result}, the target {moved} and {turn}. With one run leaving that can't happen."


def history(runs: pd.DataFrame, series: dict, handicap: dict | None = None) -> pd.DataFrame:
    """One row per run and method: the target it was judged against, the next target, and its group or
    why not. The next target supposes the runner's next run in the same mode is a week later, so it
    uses the runs up to and including that day, whatever they really ran afterwards.
    handicap: the database's, by athlete_id. A run with none of its own mode in the look-back then borrows
    the other mode's target through the method's handicap, as the head-to-head does (reason "borrowed")."""
    rows, known = [], {m: catalogue(m) for m in ("M0", "M5")}
    hcap = {m: b.method_handicap(m, handicap, runs) for m in known} if handicap is not None else None
    for (athlete, mode), own in runs.groupby(["athlete_id", "mode"]):      # rows in the order of `series`
        s, kind = series[athlete, mode], b.KIND[mode]
        dates, times, names = s["dates"], s["times"], own["short_name"].tolist()
        for method in known:
            days = b.LATEST_DAYS if method in b.LATEST else b.TARGET_WINDOW_DAYS
            for i, day in enumerate(dates):
                later = int(np.searchsorted(dates, day, "right"))
                first, week_on = int(np.searchsorted(dates, day)), day + np.timedelta64(7, "D")
                so_far = {"dates": dates[:later], "times": times[:later]}
                before = list(range(first - len(b.window_runs(method, s, day)[0]), first))
                after = list(range(later - len(b.window_runs(method, so_far, week_on)[0]), later))
                same_day = [j for j in range(first, later) if j != i]
                old = sorted(before, key=lambda j: (times[j], j))
                out = tuple(k for k, j in enumerate(old, 1) if j not in after)
                t0, t1 = (b.target_of(method, times[w]) if w else np.nan for w in (before, after))   # this run is always in `after`
                assert (t0, len(before)) == b.RULES[method](s, day)[:2] or not before
                assert (t1, len(after)) == b.RULES[method](so_far, week_on)[:2]
                g, places, status, reason, why = None, np.nan, "none", "", ""
                other = "nonbuggy" if mode == "buggy" else "buggy"
                ot = b.RULES[method](series[athlete, other], day) if not before and hcap and (athlete, other) in series else (np.nan, 0, "")
                if not before and ot[1]:
                    h = 1 + hcap[method].get(athlete, b.HANDICAP_DEFAULT)
                    t0 = ot[0] * h if mode == "buggy" else ot[0] / h
                    reason = "borrowed"
                    why = (f"No earlier {kind} run in the {days}-day look-back, so the target was set from the {b.KIND[other]} target and the buggy handicap: "
                           f"{mmss(ot[0])} {'×' if mode == 'buggy' else '÷'} {h:.2f} = {mmss(t0)}. "
                           f"The next {kind} target is based on {kind} runs alone, so the change can't be put down to one run joining or leaving.")
                elif not before:
                    reason = "no target before"
                    last = first - 1
                    why = (f"First {kind} run, so there was no earlier one to base a target on." if last < 0 else
                           f"The previous {kind} run was on {b._day(dates[last])}, {int((day - dates[last]).astype(int)):,} days earlier. "
                           f"That is outside the {days}-day look-back, so there was no run to base a target on.")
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
                    # "New run becomes the target" keeps its place: several leaving can do that without the new run.
                    fits = g in known[method] and not (method == "M0" and g[1] != "S" and not places and t1 != times[i])
                    status = "none" if not fits else "fits" if reason else "in"
                    assert fits or len(out) > 1, (method, g, day)
                    if status == "none":
                        why, g = _several_left(method, e, len(old), out), None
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
        assert tags(made_up([0, 7, 207], m)) == [("none", "no target before"), ("in", ""), ("none", "no target before")]
        assert tags(made_up([0, 7, 14, 21, 28, 35, 35, 42], m))[5:7] == [("none", "two in a day")] * 2
        h = made_up([7 * i for i in range(15)], m)
        assert h["target_after"].iloc[-1] == b.RULES[m]({"dates": np.datetime64("2026-01-03") + 7 * np.arange(15),
                                                         "times": h["time_seconds"].to_numpy()}, np.datetime64("2026-04-18"))[0]
        assert (h["n_out"].iloc[-1], set(h["status"].iloc[1:])) == (1, {"in"})
        assert all(bool(w) == (s == "none") for w, s in zip(h["why"], h["status"]))
        assert made_up([0, 7, 9], m)["n_after"].tolist() == [1, 2, 3]            # a run two days later is not in the week-on target
        assert made_up([7 * i for i in range(10)] + [119], m)["n_out"].iloc[9] == 0   # the real gap afterwards does not matter
    h = made_up([0, 3, 14, 21, 91], "M0")                                        # a midweek run: two expire in one week
    assert h["n_out"].iloc[4] == 2 and h["reason"].iloc[4] == "two or more left"
    # Two runs leaving can do what one cannot; the sentence must say what really happened.
    left = lambda m, old, x, out: _several_left(m, effect(m, old, x, out), len(old), out)  # noqa: E731
    assert "2nd best got faster and the 4th best got slower" in left("M5", [1300, 1310, 1330, 1340, 1350, 1380], 1305, (3, 4))
    assert "2nd best got faster and the 4th best got slower" in left("M5", [1303, 1353, 1380, 1410, 1460], 1230, (3, 4))   # target unchanged
    assert "both got slower" in left("M5", [1300, 1310, 1330, 1340, 1350, 1380], 1315, (1, 2))
    h = made_up([0, 3, 14, 21, 28, 35, 91], "M0", [1250, 1280, 1290, 1300, 1310, 1320, 1295])   # target passes between runs, not to 1295
    assert h["n_out"].iloc[6] == 2
    rng = np.random.default_rng(1)
    for _ in range(150):                                                         # busy made-up weeks: never a crash, never a wrong label
        days = np.sort(rng.choice(200, 45, replace=False))
        for m in ("M0", "M5"):
            h = made_up(days, m, (1300 + rng.integers(0, 60, 45)).tolist())
            new = h[[g is not None and m == "M0" and g[1] != "S" and not g[2] for g in h["group"]]]
            assert (new["target_after"] == new["time_seconds"]).all()            # "New run becomes the target"
    h = made_up([0, 7, 14, 91], "M0", [1300, 1310, 1310, 1320])                  # 1300 expires, 1310 hands over to 1310
    assert tags(h)[3] == ("fits", "equal times") and h["group"].iloc[3] == (False, "E", 1)
    # A first buggy run takes the regular target through the method's handicap; a first-ever run has none.
    d = np.datetime64("2026-01-03") + np.array([0, 7, 14, 21])
    runs = pd.DataFrame({"athlete_id": 1, "athlete_name": "George", "mode": ["nonbuggy"] * 3 + ["buggy"], "run_date": pd.to_datetime(d),
                         "short_name": "Bushy Park", "time_seconds": [1300.0, 1260.0, 1330.0, 1500.0]})
    days = d.astype("datetime64[D]")
    series = {(1, "nonbuggy"): {"dates": days[:3], "times": np.array([1300.0, 1260.0, 1330.0])},
              (1, "buggy"): {"dates": days[3:], "times": np.array([1500.0])}}
    h = history(runs, series, {1: 0.10})
    for m, hc in (("M0", 1.13), ("M5", 1.12)):                                   # each method's own George handicap (M0: pre-switch)
        r = h[(h["method"] == m) & (h["mode"] == "buggy")].iloc[0]
        assert (r["status"], r["reason"]) == ("none", "borrowed") and np.isclose(r["target_before"], b.RULES[m](series[1, "nonbuggy"], days[3])[0] * hc)
        assert h[(h["method"] == m) & (h["mode"] == "nonbuggy")]["reason"].iloc[0] == "no target before"
    assert history(runs, series)["reason"].eq("borrowed").sum() == 0             # no handicaps given: nothing borrowed
    assert [mmss(x) for x in (1290, 1290.5, 1667.88, 1505.175, 59.96)] == ["21:30", "21:30.5", "27:47.9", "25:05.2", "1:00"]


if __name__ == "__main__":
    self_check()
    runs, series, *_ = b.load(b.resolve_db())
    h = history(runs, series)
    assert (h.groupby("method").size() == len(runs)).all()
    print(h.groupby(["method", "status", "reason"]).size().to_string())
