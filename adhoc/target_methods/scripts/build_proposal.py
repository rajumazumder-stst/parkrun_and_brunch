"""Build the M5 proposal page for George and Duncan: the current method (M0)
against M5, every head-to-head recalculated.

    python build_proposal.py        # writes ../output/proposal.html

Reuses build_report.py's arithmetic, so the two pages cannot disagree. The
page itself is proposal_template.html with the data dropped in. It also
copies scenario_tree.html, the case-by-case working behind "what moves next
week's target", to ../output/.
"""
from __future__ import annotations

import bisect
import json
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

import build_report as b
from build_report import FACETS, ATHLETE_COLORS, MEDAL, _day, fmt_time, ordinal

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "proposal_template.html"
OUTPUT = b.TOPIC / "output" / "proposal.html"
# fairness.json (default seed) plus fairness_seed*.json: every simulated figure is shown as a range over seeds.
FAIRNESS = sorted((b.TOPIC / "results").glob("fairness*.json"))
TREE = HERE / "scenario_tree.html"                 # standalone: works it all out in the page
TREE_OUT = b.TOPIC / "output" / "scenario_tree.html"
OLD, NEW = "M0", "M5"
K = ["event_id", "run_date", "athlete_id"]


def best(k: int) -> str:
    return "best" if k == 1 else f"{ordinal(k)}-best"


def fkey(name, mode):
    return f"{name}|{mode}"


def flabel(name, mode):
    return name + (" 🛒" if mode == "buggy" else "")


# --------------------------------------------------------------------------- #
# Scenarios: what one new run does to next week's M5 target
# --------------------------------------------------------------------------- #
# The target of 13 sorted times: M5's 2nd/4th midpoint, or today's median (the 7th).
TARGET = {NEW: lambda t: (t[1] + t[3]) / 2, OLD: lambda t: t[6]}


def _outcome(t, d, x, T, tf):
    new = t[:d] + t[d + 1:]
    bisect.insort(new, x)
    T2 = tf(new)
    return "harder" if T2 < T else "same" if T2 == T else "easier"


# Ranks (0-based) whose ties can change the outcome: the new top four comes from
# the old top five and the new run; the new 7th from the old 6th-8th and the new run.
TIE_RANKS = {NEW: range(0, 5), OLD: range(5, 8)}


def _cases(ties: bool, method: str):
    """Every scenario, each equally likely: an ordering of 13 times (each
    neighbour equal or not: 4,096 patterns with ties, 1 without) x every place
    the new run can land (in a gap, or with ties also equal to a time) x each
    of the 13 runs leaving. Yields (place k, leaving rank, tie key, equal-to
    rank, beat target, outcome)."""
    tf = TARGET[method]
    for mask in range(1 << 12) if ties else [0]:
        t = [0.0]
        for k in range(12):
            t.append(t[-1] + (0 if mask >> k & 1 else 10))
        T = tf(t)
        key = "".join("=" if t[i] == t[i + 1] else "<" for i in list(TIE_RANKS[method])[:-1])
        u = sorted(set(t))
        xs = [u[0] - 5] + (u if ties else []) + [(a + c) / 2 for a, c in zip(u, u[1:])] + [u[-1] + 5]
        for x in xs:
            k = next((i + 1 for i, v in enumerate(t) if x < v), 14)
            eq = next((i + 1 for i, v in enumerate(t) if v == x), 0)
            for d in range(13):
                o = _outcome(t, d, x, T, tf)
                # The rule the page states: in faster than out -> harder or same, never easier.
                assert not (x < t[d] and o == "easier") and not (x > t[d] and o == "harder")
                yield k, d + 1, key, eq, x < T, o


def place_label(k, ties: bool = True) -> str:
    if not ties and isinstance(k, int):           # no two times equal: the new run sits in a gap
        return ("Faster than your best" if k == 1 else "Slower than all 13" if k == 14 else
                f"Between your {best(k - 1)} and {best(k)}")
    return (f"Beat your {ordinal(k)} time" if k == 1 else
            f"Beat your {ordinal(k)}-best time; level with or slower than your {ordinal(k - 1)}" if isinstance(k, int) and k <= 13 else
            "Slower than (or equal to) all 13" if k == 14 else
            "Beat your target time" if k == "target" else "Did not beat your target time")


def real_moves(series, method: str) -> dict:
    """The same question on real runs: every week from 13 consecutive regular
    runs to the next (the oldest leaves, the next run comes in), per method."""
    c = Counter()
    for (_, mode), s in series.items():
        if mode != "nonbuggy":
            continue
        t = list(s["times"])
        for i in range(len(t) - 13):
            T, T2 = (TARGET[method](sorted(w)) for w in (t[i:i + 13], t[i + 1:i + 14]))
            c["harder" if T2 < T else "same" if T2 == T else "easier"] += 1
    n = sum(c.values())
    return {"k": "real", "label": f"Your real runs: {n:,} weeks, oldest run leaving", "n": n,
            **{o: round(100 * c[o] / n, 1) for o in ("harder", "same", "easier")}}


def scenarios(ties: bool, method: str) -> list:
    """One row per place the new run can land (faster than the Nth ranked time
    and not the one before), plus rows for beating the target or not: % of
    scenarios where next week's target gets harder / stays / gets easier."""
    rows = defaultdict(Counter)
    for k, _, _, _, beat, o in _cases(ties, method):
        rows[k][o] += 1
        rows["all"][o] += 1
        rows["target" if beat else "missed"][o] += 1
    out = []
    for k in ["all", *range(1, 15), "target", "missed"]:
        c = rows[k]
        n = sum(c.values())
        if n:
            out.append({"k": str(k), "label": f"All {n:,} scenarios" if k == "all" else place_label(k, ties), "n": n,
                        **{o: round(100 * c[o] / n, 1) for o in ("harder", "same", "easier")}})
    return out


def tie_label(key: str, method: str) -> str:
    r = list(TIE_RANKS[method])
    groups, cur = [], [r[0]]
    for i, ch in enumerate(key):
        if ch == "=":
            cur.append(r[i + 1])
        else:
            groups.append(cur); cur = [r[i + 1]]
    groups.append(cur)
    nth = lambda k: f"{k}{'st' if k == 1 else 'nd' if k == 2 else 'rd' if k == 3 else 'th'}"  # noqa: E731
    eqs = [" = ".join(nth(i + 1) for i in g) for g in groups if len(g) > 1]
    span = f"{nth(r[0] + 1)} to {nth(r[-1] + 1)}"
    return ", ".join(eqs) if eqs else f"{span} all different"


def scenario_tree(method: str) -> dict:
    """The tree behind the table, ties included: new run's place -> run leaving
    -> ties that can matter (and whether the new run equals a time) -> one
    outcome. Counts at every node; every leaf has exactly one outcome."""
    tree = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    for k, d, key, eq, _, o in _cases(True, method):
        tree[k][d][(key, eq)][o] += 1
    tot = Counter()
    kids = []
    for k in sorted(tree):
        dk = []
        for d in sorted(tree[k]):
            leaves = []
            for (key, eq), c in sorted(tree[k][d].items(), key=lambda kv: -sum(kv[1].values())):
                assert len(c) == 1, (method, k, d, key, eq, c)     # one outcome per leaf
                (o, n), = c.items()
                lab = tie_label(key, method) + (f" · new run equals your {'best' if eq == 1 else ordinal(eq) + '-best'} time" if eq else "")
                leaves.append([lab, n, o[0].upper()])
            dk.append({"label": f"Your {ordinal(d)}{'' if d == 1 else '-best'} leaves", "leaves": leaves})
        kids.append({"label": place_label(k), "kids": dk})
    return {"kids": kids}


def scenario_grid(method: str) -> list:
    """All times different: new run's place (1-14) x run leaving (1-13) -> H/S/E."""
    t = [10.0 * i for i in range(1, 14)]
    tf = TARGET[method]
    xs = [5.0] + [(a + c) / 2 for a, c in zip(t, t[1:])] + [200.0]
    return [[_outcome(t, d, x, tf(t), tf)[0].upper() for d in range(13)] for x in xs]


# --------------------------------------------------------------------------- #
def m5_reasons(s, sats):
    """For each Saturday the M5 target moved: what entered or left the window
    to move it, in words (long for hover, short for a note on the chart)."""
    out = {}
    prev = None
    for i, sat in enumerate(sats):
        d = np.datetime64(sat, "D")
        dates, times = b.window_runs(NEW, s, d)
        cur = list(zip(dates, times))
        t_cur = b.RULES[NEW](s, d)[0] if len(cur) else None
        if prev is not None and t_cur is not None and prev[1] is not None and t_cur != prev[1]:
            pw = prev[0]
            entered = [r for r in cur if r not in pw]
            left = [r for r in pw if r not in cur]
            ps, cs = sorted(x[1] for x in pw), sorted(x[1] for x in cur)
            bits = []
            for dt, tm in sorted(entered, key=lambda r: r[1]):
                rk = cs.index(tm) + 1
                if rk <= 4:
                    bits.append(f"new {best(rk)} run, {fmt_time(tm)} on {_day(dt)}")
            for dt, tm in sorted(left, key=lambda r: r[1]):
                rk = ps.index(tm) + 1
                if rk <= 4:
                    bits.append(f"{best(rk)} run, {fmt_time(tm)} from {_day(dt)}, dropped off")
            if not bits:
                bits = [f"window now {len(cur)} runs"]
            word = "Harder" if t_cur < prev[1] else "Easier"
            out[i] = {"dir": word.lower(), "text": f"{word}: " + "; ".join(bits)
                      + f". {fmt_time(prev[1])} → {fmt_time(t_cur)} ({abs(t_cur - prev[1]):g} s "
                      f"{'faster' if t_cur < prev[1] else 'slower'})"}
        prev = (cur, t_cur)
    return out


def trend_data(runs, series, lolf, start, until):
    sats = [d.date() for d in pd.date_range(start, until, freq="W-SAT")]
    ids = dict(zip(runs["athlete_name"], runs["athlete_id"]))
    out = {}
    for name, mode in FACETS:
        s = series.get((ids[name], mode))
        if s is None:
            continue
        line = {}
        for m in (OLD, NEW):
            vals = [b.RULES[m](s, np.datetime64(d, "D")) for d in sats]
            line[m] = [float(t) if n else None for t, n, _ in vals]
        r = runs[(runs["athlete_name"] == name) & (runs["mode"] == mode) & (runs["run_date"] >= start)]
        x = r[K + ["short_name", "time_seconds"]]
        for m in (OLD, NEW):
            lf = lolf[m][K + ["target_seconds", "n_window", "pct", "bridged"]]
            x = x.merge(lf.rename(columns=lambda c: c if c in K else f"{c}_{m}"), on=K, how="left")
        out[fkey(name, mode)] = {
            "label": flabel(name, mode), "ath": name, "mode": mode,
            **line, "why": m5_reasons(s, sats),
            "runs": [{"d": f"{q.run_date:%Y-%m-%d}", "ev": q.short_name or "", "t": float(q.time_seconds),
                      **{f"t{m[1]}": (None if pd.isna(getattr(q, f"target_seconds_{m}")) else
                                      float(getattr(q, f"target_seconds_{m}"))) for m in (OLD, NEW)},
                      **{f"p{m[1]}": (None if pd.isna(getattr(q, f"pct_{m}")) else
                                      float(getattr(q, f"pct_{m}"))) for m in (OLD, NEW)},
                      **{f"n{m[1]}": (None if pd.isna(getattr(q, f"n_window_{m}")) else
                                      int(getattr(q, f"n_window_{m}"))) for m in (OLD, NEW)},
                      "b5": bool(getattr(q, f"bridged_{NEW}") == True)}
                     for q in x.itertuples()],
        }
    return [str(d) for d in sats], out


def fair_ranges(files):
    """Every simulated or null-test figure as [low, high] over the seeds run."""
    res = [json.loads(f.read_text())["methods"] for f in files]
    lohi = lambda v: [min(v), max(v)]  # noqa: E731
    out = {}
    for m in (OLD, NEW):
        syn = [r[m]["synthetic"] for r in res]
        edge = [{x["athlete"]: x["null_edge_wins"] for x in r[m]["null_vs_fair_vs_actual_wins"]} for r in res]
        bug = [{x["athlete"]: x for x in r[m]["by_athlete_mode"] if x["mode"] == "buggy"} for r in res]
        out[m] = {"syn": {k: lohi([s[k] for s in syn]) for k in syn[0]},
                  "edge": {n: lohi([e[n] for e in edge]) for n in edge[0]},
                  "buggy": {n: {"null": lohi([g[n]["null_win_rate"] for g in bug]), "fair": bug[0][n]["fair_rate"],
                                "n": int(bug[0][n]["contests"])} for n in bug[0]}}
    return {"seeds": len(files), **out}


def good_day_gap(h2h, series, ids) -> dict:
    """Why a runner's target tightens: over their ranked regular head-to-heads
    with a full 13 runs, how far the 2nd/4th-best midpoint sits ahead of the
    middle of the same 13 (the spread), and how far the middle of those 13 sits
    from the middle of the 91-day window (the longer window). Medians, in %."""
    out = {}
    for n, aid in ids.items():
        s, gap, win = series[(aid, "nonbuggy")], [], []
        for d in h2h.loc[(h2h["athlete_name"] == n) & (h2h["mode"] == "nonbuggy"), "run_date"]:
            d = np.datetime64(d.date(), "D")
            t = sorted(b.window_runs(NEW, s, d)[1])
            if len(t) < 13:
                continue
            t0 = b.window_runs(OLD, s, d)[1]
            gap.append(100 * (t[6] - TARGET[NEW](t)) / t[6])
            win.append(100 * (t[6] - np.median(t0)) / np.median(t0))
        out[n] = {"gap": round(float(np.median(gap)), 1), "win": round(float(np.median(win)), 1), "n": len(gap)}
    return out


def unchanged_share(trend):
    """Share of Saturdays (with a target both weeks) on which the target did not move."""
    res = {}
    for k, f in trend.items():
        res[k] = {}
        for m in (OLD, NEW):
            v = f[m]
            pairs = [(a, c) for a, c in zip(v, v[1:]) if a is not None and c is not None]
            res[k][m] = round(100 * sum(a == c for a, c in pairs) / len(pairs)) if pairs else None
    return res


def main() -> None:
    b.self_check()
    runs, series, parts, app, handicap = b.load(b.resolve_db())
    hc = {OLD: handicap, NEW: b.method_handicap(NEW, handicap, runs)}
    tg = {m: b.targets(parts, series, hc[m], b.RULES[m]) for m in (OLD, NEW)}
    h2h = {m: b.rank(t) for m, t in tg.items()}
    b.check_m0(h2h[OLD], app)
    occ = {m: b._occ(h) for m, h in h2h.items()}
    assert occ[OLD].keys() == occ[NEW].keys()          # every head-to-head ranked under both
    vs = b.verdicts(occ[OLD], occ[NEW])
    start = app["run_date"].min()
    last = runs["run_date"].max()
    next_sat = last + pd.Timedelta(days=7)
    lolf = {m: b.lolli_frame(runs, series, hc[m], m, start) for m in (OLD, NEW)}
    ids = dict(zip(runs["athlete_name"], runs["athlete_id"]))

    # Places per runner under each method (a dead heat credits both).
    places = {m: {n: [int(((h["athlete_name"] == n) & (h["place_rank"] == p)).sum()) for p in (1, 2, 3)]
                  for n in ATHLETE_COLORS} for m, h in h2h.items()}

    # Today's targets, for next Saturday, with the head-to-head's bridge.
    now = []
    for name, mode in FACETS:
        p = pd.DataFrame({"athlete_id": [ids[name]], "mode": [mode], "run_date": [next_sat]})
        row = {"label": flabel(name, mode), "ath": name}
        for m in (OLD, NEW):
            t = b.targets(p, series, hc[m], b.RULES[m]).iloc[0]
            row[m] = {"t": float(t.target_seconds) if t.n_window else None, "n": int(t.n_window),
                      "bridged": t.target_basis != mode}
        now.append(row)

    # Runs behind each ranked head-to-head target, own mode only (a bridged target borrows the other's).
    nwin = {}
    for name, mode in FACETS:
        nwin[fkey(name, mode)] = {"label": flabel(name, mode), "ath": name}
        for m in (OLD, NEW):
            t = h2h[m]
            v = t.loc[(t["athlete_name"] == name) & (t["mode"] == mode) & (t["target_basis"] == mode), "n_window"]
            nwin[fkey(name, mode)][m] = {"med": float(v.median()), "q1": float(v.quantile(.25)),
                                         "q3": float(v.quantile(.75)), "le5": round(100 * (v <= 5).mean()),
                                         "n": int(len(v))}

    # Targets the handicap set: ranked runners whose own mode had no runs in the window.
    bridged = {m: [{"d": _day(r.run_date), "ev": r.short_name, "who": flabel(r.athlete_name, r.mode)}
                   for r in h[h["target_basis"] != h["mode"]].itertuples()] for m, h in h2h.items()}
    # Winners that change from the new handicaps alone: the proposed rule with today's handicaps.
    occ_oldhc = b._occ(b.rank(b.targets(parts, series, hc[OLD], b.RULES[NEW])))
    hcflip = sum(v == "Winner changed" for v in b.verdicts(occ_oldhc, occ[NEW]).values())

    # Each buggy runner's runs since their first buggy run, the handicap's evidence.
    con = duckdb.connect(b.resolve_db(), read_only=True)
    hmethod = dict(con.execute("SELECT athlete_id, method FROM parkrun.buggy_handicap").fetchall())
    con.close()
    hcev = {}
    for n in ("George", "Duncan"):
        r = runs[runs["athlete_name"] == n]
        since = r[r["run_date"] >= r.loc[r["is_buggy"] == True, "run_date"].min()]  # noqa: E712
        hcev[n] = {"from": _day(since["run_date"].min()), "buggy": int((since["mode"] == "buggy").sum()),
                   "regular": int((since["mode"] == "nonbuggy").sum()), "method": hmethod.get(ids[n])}
    # Runs in the last 12 months, for "who runs most often".
    recent = runs[runs["run_date"] > last - pd.Timedelta(days=365)]
    nrecent = {n: int((recent["athlete_name"] == n).sum()) for n in ATHLETE_COLORS}

    # One row per head-to-head: the calendar, the side-by-side cards, the working table and the histogram.
    cal = []
    for k in sorted(occ[OLD], key=lambda k: k[1]):
        g0, g5 = occ[OLD][k], occ[NEW][k]
        m = g0.merge(g5, on=K, suffixes=("0", "5"))
        win = lambda g: [n for n in ATHLETE_COLORS if n in set(g.loc[g["place_rank"] == 1, "athlete_name"])]  # noqa: E731
        cal.append({"d": f"{k[1]:%Y-%m-%d}", "ev": g0["short_name"].iloc[0], "cls": g0["classification"].iloc[0],
                    "w0": win(g0), "w5": win(g5), "v": vs[k],
                    "p": [{"a": r.athlete_name0, "m": r.mode0, "t": float(r.actual_seconds0),
                           "t0": float(r.target_seconds0), "p0": float(r.pct_diff0), "l0": int(r.place_rank0),
                           "n0": int(r.n_window0), "b0": r.target_basis0,
                           "t5": float(r.target_seconds5), "p5": float(r.pct_diff5), "l5": int(r.place_rank5),
                           "n5": int(r.n_window5), "b5": r.target_basis5, "h0": r.how0, "h5": r.how5}
                          for r in m.itertuples()]})

    sats, trend = trend_data(runs, series, lolf, start, next_sat)

    # Calculator: each runner's latest regular runs as of next Saturday, oldest first.
    calcu = {}
    for n in ATHLETE_COLORS:
        cd, ct = b.window_runs(NEW, series[(ids[n], "nonbuggy")], np.datetime64(next_sat.date(), "D"))
        calcu[n] = [{"d": _day(d), "t": float(t)} for d, t in zip(cd, ct)]

    data = {
        "colors": ATHLETE_COLORS, "dataTo": _day(last), "nextSat": _day(next_sat), "firstH2H": _day(start),
        "nOcc": len(occ[OLD]), "verdicts": dict(Counter(vs.values())), "places": places, "now": now,
        "nwin": nwin, "bridged": bridged, "hcflip": hcflip, "hcev": hcev, "nrecent": nrecent,
        "cal": cal, "sats": sats, "trend": trend, "unchanged": unchanged_share(trend),
        "calcu": calcu,
        # No two times equal (two runs in a 13-run window share a time 0.3-0.6% of the time), plus the real runs.
        "scen": {m: scenarios(False, m) + [real_moves(series, m)] for m in (OLD, NEW)},
        "spread": good_day_gap(h2h[OLD], series, ids),
        "grid": {m: scenario_grid(m) for m in (OLD, NEW)},
        "fair": fair_ranges(FAIRNESS),
        "handicap": {"George": [hc[OLD][ids["George"]], hc[NEW][ids["George"]]],
                     "Duncan": [hc[OLD][ids["Duncan"]], hc[NEW][ids["Duncan"]]]},
    }
    blob = json.dumps(data, separators=(",", ":"), default=float).replace("</", "<\\/")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(TEMPLATE.read_text().replace("/*__DATA__*/null", blob))
    tree = {"P": scenario_tree(NEW), "C": scenario_tree(OLD)}
    for m, key in ((NEW, "P"), (OLD, "C")):          # the tree and the table count the same scenarios
        n = sum(lf[1] for k in tree[key]["kids"] for d in k["kids"] for lf in d["leaves"])
        assert n == sum(r["n"] for r in scenarios(True, m) if r["k"] not in ("all", "target", "missed")), m
    # The real-runs row counts every week from 13 regular runs to the next.
    nreal = sum(len(s["times"]) - 13 for (_, mode), s in series.items() if mode == "nonbuggy" and len(s["times"]) > 13)
    assert all(data["scen"][m][-1]["n"] == nreal for m in (OLD, NEW)), nreal
    TREE_OUT.write_text(TREE.read_text().replace("/*__DATA__*/null",
                                                  json.dumps(tree, separators=(",", ":")).replace("</", "<\\/")))
    print(f"wrote {OUTPUT} ({OUTPUT.stat().st_size / 1e6:.2f} MB) and {TREE_OUT}; verdicts {data['verdicts']}")


if __name__ == "__main__":
    main()
