"""Fairness metrics for every head-to-head target method in build_report.METHODS.

    python adhoc/target_methods/scripts/fairness.py [seed [out.json]]

Every method measured the same way, so the per-method reviews (results/reviews/)
compare like with like. Real data through build_report (read-only DB); synthetic
runners for the tests real data cannot isolate. Default seed writes
results/fairness.json; pass other seeds to check the numbers are not luck.
The synthetic runners have one mode, so the buggy floor shows only in the real data.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2]))
import build_report as b  # noqa: E402
from parkrun_core import resolve_db  # noqa: E402

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 20261210
RNG = np.random.default_rng(SEED)
K = 4000                      # null draws per occasion
METHODS = list(b.METHODS)
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE.parent / "results" / "fairness.json"


# --------------------------------------------------------------------------- #
# 1. Equal win odds, real data: "nobody's form changed" null
# --------------------------------------------------------------------------- #
def null_wins(h2h: pd.DataFrame, series, handicap, method) -> pd.DataFrame:
    """For each ranked head-to-head, replace every participant's time with a
    random run from the same window the method's target came from (scaled
    through the handicap when bridged), re-rank, and credit wins (ties split).
    Fair = each runner wins 1/n of their contests on average."""
    rows = []
    empty = {"dates": np.array([], "datetime64[D]"), "times": np.array([])}
    for _, g in h2h.groupby(["event_id", "run_date"]):
        n = len(g)
        draws = np.empty((K, n))
        for j, r in enumerate(g.itertuples()):
            d = np.datetime64(r.run_date, "D")
            mode = r.target_basis if r.target_basis in ("buggy", "nonbuggy") else (
                "nonbuggy" if r.mode == "buggy" else "buggy")
            w = b.window_runs(method, series.get((r.athlete_id, mode), empty), d)[1]
            scale = 1.0
            if mode != r.mode:
                h = 1 + handicap.get(r.athlete_id, b.HANDICAP_DEFAULT)
                scale = h if r.mode == "buggy" else 1 / h
            draws[:, j] = (RNG.choice(w, K) * scale - r.target_seconds) / r.target_seconds
        best = draws.min(axis=1, keepdims=True)
        win = (draws == best)
        credit = (win / win.sum(axis=1, keepdims=True)).mean(axis=0)
        for j, r in enumerate(g.itertuples()):
            rows.append({"athlete": r.athlete_name, "mode": r.mode, "n": n,
                         "exp_win": credit[j], "fair": 1 / n,
                         "won": float(r.place_rank == 1)})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# 2. Stability with few runs, real data
# --------------------------------------------------------------------------- #
def target_noise(h2h, series, method, B=300) -> pd.DataFrame:
    """Bootstrap each head-to-head target's own window: the target's coefficient
    of variation (%), i.e. how much of pct_diff is luck of which runs fell in."""
    empty = {"dates": np.array([], "datetime64[D]"), "times": np.array([])}
    rows = []
    for r in h2h.itertuples():
        if r.target_basis not in ("buggy", "nonbuggy"):
            continue
        w = b.window_runs(method, series.get((r.athlete_id, r.mode), empty), np.datetime64(r.run_date, "D"))[1]
        t = np.array([b.target_of(method, x) for x in RNG.choice(w, (B, len(w)))])
        rows.append({"athlete": r.athlete_name, "mode": r.mode, "n_window": len(w),
                     "cv_pct": t.std() / t.mean() * 100})
    return pd.DataFrame(rows)


def weekly_jitter(frame: pd.DataFrame) -> pd.DataFrame:
    """Median absolute week-to-week change of the Saturday target, % of target."""
    out = []
    for (a, m), g in frame.groupby(["athlete", "mode"]):
        t = g.sort_values("sat")["target"]
        ch = (t.diff().abs() / t.shift() * 100).dropna()
        out.append({"athlete": a, "mode": m, "median_weekly_move_pct": ch.median(),
                    "p90_weekly_move_pct": ch.quantile(0.9)})
    return pd.DataFrame(out)


# --------------------------------------------------------------------------- #
# 3. Synthetic runners
# --------------------------------------------------------------------------- #
WEEKS = 120
SAT0 = np.datetime64("2020-01-04")


def synth(sd, every=1, step_at=None, step=0.0, base=1500.0, miss=0.0):
    """One runner: a run every `every` weeks (and each missed with prob `miss`),
    lognormal-ish noise sd (fraction), times drop by `step` from week step_at on."""
    wk = np.arange(0, WEEKS, every)
    wk = wk[RNG.random(len(wk)) >= miss]
    level = np.where((step_at is not None) & (wk >= (step_at or 0)), base * (1 - step), base)
    t = level * np.exp(RNG.normal(0, sd, len(wk)))
    return {"dates": SAT0 + wk * 7, "times": t, "wk": wk}


def race(method, a, b_, weeks):
    """Weeks both ran and both have a target: P(a beats b) by pct_diff."""
    rule = b.RULES[method]
    res = []
    for w in weeks:
        if w not in a["wk"] or w not in b_["wk"]:
            continue
        d = SAT0 + w * 7
        ta, na, _ = rule(a, d)
        tb, nb, _ = rule(b_, d)
        if not (na and nb):
            continue
        pa = (a["times"][a["wk"] == w][0] - ta) / ta
        pb = (b_["times"][b_["wk"] == w][0] - tb) / tb
        res.append(1.0 if pa < pb else 0.5 if pa == pb else 0.0)
    return res


def synthetic(method, sims=150):
    out = {}
    late = range(40, WEEKS)
    # (a) spread edge: steady (2%) vs streaky (5%), both weekly, no form change
    out["steady_vs_streaky_P_steady_wins"] = np.mean(sum(
        (race(method, synth(0.02), synth(0.05), late) for _ in range(sims)), []))
    # (b) frequency edge: weekly vs every-3-weeks runner, same spread
    out["weekly_vs_3weekly_P_weekly_wins"] = np.mean(sum(
        (race(method, synth(0.03), synth(0.03, every=3), late) for _ in range(sims)), []))
    # (c) sparse buggy-like edge: weekly vs 1-in-4 chance each week
    out["weekly_vs_sparse25pct_P_weekly_wins"] = np.mean(sum(
        (race(method, synth(0.03), synth(0.03, miss=0.75), late) for _ in range(sims)), []))
    # (d) reward for real improvement, and (f) its mirror, a real decline: A gets 3% faster
    # (or slower) at week 60, B stable; P(A wins) by window. A decliner who wins less for
    # longer means a target that eases slowly.
    for who, step in (("improver", 0.03), ("decliner", -0.03)):
        for lo, hi in ((60, 73), (73, 86), (86, 99), (99, 120)):
            out[f"{who}_P_win_wk{lo - 60}-{hi - 61}_after"] = np.mean(sum(
                (race(method, synth(0.03, step_at=60, step=step), synth(0.03), range(lo, hi))
                 for _ in range(sims)), []))
        out[f"{who}_P_win_before"] = np.mean(sum(
            (race(method, synth(0.03, step_at=60, step=step), synth(0.03), range(40, 60))
             for _ in range(sims)), []))
    # (e) target lag: weeks after a 3% step until the target has moved 50% / 90% of it
    rule = b.RULES[method]
    for who, step in (("", 0.03), ("decline_", -0.03)):
        lags50, lags90 = [], []
        for _ in range(sims):
            s = synth(0.03, step_at=60, step=step)
            tg = np.array([rule(s, SAT0 + w * 7)[0] for w in range(50, 110)])
            pre, post = np.nanmedian(tg[:10]), np.nanmedian(tg[-10:])
            moved = (pre - tg[10:]) / (pre - post)
            for thr, acc in ((0.5, lags50), (0.9, lags90)):
                hit = np.nonzero(moved >= thr)[0]
                acc.append(hit[0] if len(hit) else np.nan)
        out[f"{who}lag_weeks_50pct"] = float(np.nanmedian(lags50))
        out[f"{who}lag_weeks_90pct"] = float(np.nanmedian(lags90))
    return {k: round(float(v), 3) for k, v in out.items()}


# --------------------------------------------------------------------------- #
def main():
    runs, series, parts, app, handicap = b.load(resolve_db())
    hc = {m: b.method_handicap(m, handicap, runs) for m in METHODS}
    tg = {m: b.targets(parts, series, hc[m], r, b.FLOOR.get(m, 0)) for m, r in b.RULES.items()}
    h2h = {m: b.rank(t) for m, t in tg.items()}
    b.check_app(h2h["M5"], app)
    start = app["run_date"].min()
    result = {"data_to": str(runs["run_date"].max().date()), "seed": SEED, "methods": {}}
    for m in METHODS:
        nw = null_wins(h2h[m], series, hc[m], m)
        per = nw.groupby("athlete")[["exp_win", "fair", "won"]].sum().round(1)
        per["null_edge_wins"] = (per["exp_win"] - per["fair"]).round(1)
        by_mode = nw.groupby(["athlete", "mode"]).apply(
            lambda g: pd.Series({"contests": len(g), "null_win_rate": g["exp_win"].mean(),
                                 "fair_rate": g["fair"].mean(), "actual_win_rate": g["won"].mean()}),
            include_groups=False).round(3)
        noise = target_noise(h2h[m], series, m).groupby(["athlete", "mode"]).agg(
            median_n_window=("n_window", "median"), median_target_cv_pct=("cv_pct", "median"),
            p90_target_cv_pct=("cv_pct", lambda s: s.quantile(0.9))).round(2)
        jit = weekly_jitter(b.spread_frame(runs, series, m, start)).round(2)
        result["methods"][m] = {
            "name": b.METHODS[m],
            "null_vs_fair_vs_actual_wins": per.reset_index().to_dict("records"),
            "by_athlete_mode": by_mode.reset_index().to_dict("records"),
            "target_noise": noise.reset_index().to_dict("records"),
            "weekly_jitter": jit.to_dict("records"),
            "synthetic": synthetic(m),
        }
        print(f"\n=== {m}: {b.METHODS[m]}")
        print(per.to_string()); print(by_mode.to_string()); print(noise.to_string())
        print(jit.to_string(index=False)); print(result["methods"][m]["synthetic"])
    OUT.write_text(json.dumps(result, indent=1, default=float))
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
