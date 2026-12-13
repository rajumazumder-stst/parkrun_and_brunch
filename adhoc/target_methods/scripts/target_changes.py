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
    return Effect(x < target, "H" if after < target else "E" if after > target else "S",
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


if __name__ == "__main__":
    self_check()
