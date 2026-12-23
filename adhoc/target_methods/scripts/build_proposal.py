"""Build the M5 proposal page for George and Duncan: the current method (M0)
against M5, every head-to-head recalculated.

    python build_proposal.py        # writes ../output/proposal.html

Reuses build_report.py's arithmetic, so the two pages cannot disagree. The
page itself is proposal_template.html with the data dropped in.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

import build_report as b
import build_target_tree as tt
from build_report import FACETS, ATHLETE_COLORS, _day, fmt_time, ordinal

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "proposal_template.html"
OUTPUT = b.TOPIC / "output" / "proposal.html"
# fairness.json (default seed) plus fairness_seed*.json: every simulated figure is shown as a range over seeds.
FAIRNESS = sorted((b.TOPIC / "results").glob("fairness*.json"))
OLD, NEW = "M0", "M5"
K = ["event_id", "run_date", "athlete_id"]


def best(k: int) -> str:
    return "best" if k == 1 else f"{ordinal(k)}-best"


def fkey(name, mode):
    return f"{name}|{mode}"


def flabel(name, mode):
    return name + (" 🛒" if mode == "buggy" else "")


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
        out[m] = {"syn": {k: lohi([s[k] for s in syn]) for k in syn[0]},
                  "edge": {n: lohi([e[n] for e in edge]) for n in edge[0]}}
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
            gap.append(100 * (t[6] - (t[1] + t[3]) / 2) / t[6])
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
    # Each method's own (M0 pins the pre-switch values); `handicap` stays the DB's,
    # since history() and handicaps() apply the overrides themselves.
    hc = {m: b.method_handicap(m, handicap, runs) for m in (OLD, NEW)}
    tg = {m: b.targets(parts, series, hc[m], b.RULES[m]) for m in (OLD, NEW)}
    h2h = {m: b.rank(t) for m, t in tg.items()}
    b.check_app(h2h[NEW], app)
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

    # Every run's next target a week on, under both methods (the "What moves" section's history): the theoretical targets.
    moves_h = tt.tc.history(runs, series, handicap)
    nxt = (moves_h.drop_duplicates(["athlete_name", "mode", "run_date", "method"])      # two runs in a day share one next target
           .pivot(index=["athlete_name", "mode", "run_date"], columns="method", values="target_after").reset_index())
    theo = [{"a": r.athlete_name, "m": r.mode, "y": str(r.run_date.year), "c": round((r.M5 - r.M0) / r.M0 * 100, 2)} for r in nxt.itertuples()]
    assert len(theo) == len(moves_h.drop_duplicates(["athlete_name", "mode", "run_date"])) and all(np.isfinite(t["c"]) for t in theo)

    data = {
        "colors": ATHLETE_COLORS, "dataTo": _day(last), "nextSat": _day(next_sat), "firstH2H": _day(start),
        "nOcc": len(occ[OLD]), "verdicts": dict(Counter(vs.values())), "places": places, "now": now,
        "nwin": nwin, "bridged": bridged, "hcflip": hcflip, "hcev": hcev,
        "cal": cal, "theo": theo, "sats": sats, "trend": trend, "unchanged": unchanged_share(trend),
        "calcu": calcu,
        "spread": good_day_gap(h2h[OLD], series, ids),
        "fair": fair_ranges(FAIRNESS),
        "handicap": {"George": [hc[OLD][ids["George"]], hc[NEW][ids["George"]]],
                     "Duncan": [hc[OLD][ids["Duncan"]], hc[NEW][ids["Duncan"]]]},
    }
    blob = json.dumps(data, separators=(",", ":"), default=float).replace("</", "<\\/")
    OUTPUT.parent.mkdir(exist_ok=True)
    # "What moves next week's target" is the target tree page's content, built by its own module.
    moves = tt.embed(moves_h, tt.handicaps(handicap, runs))
    OUTPUT.write_text(TEMPLATE.read_text().replace("/*__DATA__*/null", blob).replace("<!--__MOVES__-->", moves))
    print(f"wrote {OUTPUT} ({OUTPUT.stat().st_size / 1e6:.2f} MB); verdicts {data['verdicts']}")


if __name__ == "__main__":
    main()
