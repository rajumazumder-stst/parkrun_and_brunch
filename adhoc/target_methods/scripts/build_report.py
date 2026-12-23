"""Compare head-to-head target methods: the current 91-day median against four
proposals, and write one standalone HTML report.

    python adhoc/target_methods/scripts/build_report.py

Reads the database `parkrun_core.resolve_db()` picks (local source of truth,
else the committed snapshot), read-only. Writes `output/target_methods.html`
(gitignored) and `results/summary.csv` (tracked). Changes nothing in the app.

Everything except the target is the app's own arithmetic, re-done in pandas so
each target can carry its working: the handicap bridge, the demote rule,
pct_diff rounded to 2 dp and standard competition ranking. Since the app moved
to M5 (23 Dec 2026), M5 must reproduce `v_head_to_head` row for row before any
comparison is trusted (`check_app`); M0 keeps the pre-switch handicaps
(George 13%, Duncan 15%) so it still means the old method.
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

TOPIC = Path(__file__).resolve().parents[1]
REPO = TOPIC.parents[1]
sys.path.insert(0, str(REPO))
from parkrun_core import TARGET_WINDOW_DAYS, resolve_db  # noqa: E402
import parkrun_ui  # noqa: E402
from parkrun_ui import (  # noqa: E402
    ATHLETE_COLORS, MEDAL, PLOTLY_CONFIG, _h2h_headline, _victory_fig,
    _winning_margin, fmt_time, lock_zoom,
)

# The page is light; skips st.context, which warns on every call outside a run.
parkrun_ui._surface_color = lambda: "#ffffff"

OUTPUT = TOPIC / "output" / "target_methods.html"
SUMMARY = TOPIC / "results" / "summary.csv"
PLOTLY_JS = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@3.6.0/plotly.min.js"
HANDICAP_DEFAULT = 0.15          # parkrun_pipeline.BUGGY_HANDICAP_DEFAULT
LATEST_DAYS, LATEST_RUNS = 182, 13   # M5-M8: the latest 13 runs within 26 weeks
LATEST = ("M5", "M6", "M7", "M8")
PAIR = {"M5": (1, 3), "M8": (1, 3)}   # 0-based ranks whose midpoint is the target
# Weibull position q·(n+1) among the runs, best first: 13 runs -> the 3rd-best (M6), 3.5th (M7).
# A position before the best is the best. The rank scales with the run count, so a short
# window is no easier than a full one (fixed ranks made it easier: reviews/M5.md).
QUANT = {"M6": 3 / 14, "M7": 0.25}
BUGGY_FLOOR = 5   # M6-M8: fewer buggy runs than this -> bridge from the regular target
# M8's own handicaps, measured 10 Dec 2026 from each runner's first buggy run on (README);
# every other method keeps the database's buggy_handicap.
HANDICAP_OVERRIDE = {m: {"George": 0.12, "Duncan": 0.05} for m in ("M5", "M8")}
# The app's handicaps before the M5 switch, so M0 stays the old method now the
# database holds M5's.
HANDICAP_OVERRIDE["M0"] = {"George": 0.13, "Duncan": 0.15}

METHODS = {
    "M0": "Current — 91-day median",
    "M5": "M5 — last 13 runs in 182 days, 2nd/4th-best midpoint, handicaps George 12%, Duncan 5%",
    "M6": "M6 — last 13 runs in 182 days, 21% point, buggy floor",
    "M7": "M7 — last 13 runs in 182 days, 25% point, buggy floor",
    "M8": "M8 — M5 + buggy floor",
}
_LATEST_TXT = ("Look back up to <b>26 weeks</b> (182 days), but only at your <b>latest 13 runs</b> "
               "of the same kind (regular or buggy): a weekly runner's 13 runs cover about the last "
               "three months; someone who runs less often reaches further back. ")
_POINT_TXT = ("The point moves with the number of runs, so a short window is no easier than a full "
              "one: with fewer runs it moves towards your best, and with very few it is your best. "
              "<b>Buggy floor:</b> with fewer than 5 buggy runs, a buggy target is your regular "
              "target through the buggy handicap instead.")
EXPLAIN = {
    "M0": "Your target is the <b>middle</b> of your times over the last 13 weeks "
          "(91 days): half your recent runs were faster than it, half slower. "
          "This is what the app uses today.",
    "M5": _LATEST_TXT + "The target is the midpoint of your <b>2nd and 4th-best</b> times: "
          "a good day, but a single standout run counts for less. With three runs, the "
          "midpoint of the 2nd and 3rd; with two, of the best and 2nd; with one, that run. "
          "A target bridged through the buggy handicap uses handicaps re-measured from each "
          "runner's first buggy run on: <b>George 12%, Duncan 5%</b> (today 13% and 15%).",
    "M6": _LATEST_TXT + "The target is the point <b>21%</b> of the way from your fastest to "
          "your slowest time: with 13 runs, your <b>3rd-best</b>. " + _POINT_TXT,
    "M7": _LATEST_TXT + "The target is the point <b>25%</b> of the way from your fastest to "
          "your slowest time: with 13 runs, halfway between your <b>3rd and 4th-best</b>. "
          "A gentler good day than M6. " + _POINT_TXT,
    "M8": "<b>M5</b> (the midpoint of your 2nd and 4th-best of your latest 13 runs within 26 "
          "weeks), plus the <b>buggy floor</b>: with fewer than 5 buggy runs, a buggy target is "
          "your regular target through the buggy handicap, with M5's handicaps: <b>George 12%, Duncan 5%</b>.",
}
def pct2(v) -> str:
    """A signed % to 2 dp for hover text; blank where there is no value."""
    return "" if pd.isna(v) else f"{v:+.2f}%"


PCT = ".2~f"      # every % on an axis: at most 2 dp, trailing zeros dropped
VERDICTS = ["Winner changed", "Places changed", "Roster changed", "Gained",
            "Lost", "Margin only", "Unchanged"]


# --------------------------------------------------------------------------- #
# Target rules — one per method, each (series, date) -> (target, n, how)
# --------------------------------------------------------------------------- #
def _window(s: dict, d: np.datetime64, days: int) -> slice:
    """Runs in [d - days, d - 1], the app's window (the event day excluded)."""
    lo = np.searchsorted(s["dates"], d - np.timedelta64(days, "D"), "left")
    return slice(lo, np.searchsorted(s["dates"], d, "left"))


def pair_ranks(n: int, i: int, j: int) -> tuple:
    """With too few runs, the slower rank falls back to the slowest run and the
    faster stays ahead of it: (1, 3) is 2nd/4th, then 2nd/3rd, best/2nd, the one run."""
    b = min(j, n - 1)
    return max(0, min(i, b - 1)), b


def pair_mid(times, i: int, j: int) -> float:
    """Midpoint of the (i+1)th and (j+1)th best, by pair_ranks."""
    t = np.sort(np.asarray(times, dtype=float))
    a, b = pair_ranks(len(t), i, j)
    return float((t[a] + t[b]) / 2)


def _day(d) -> str:
    return pd.Timestamp(d).strftime("%-d %b %Y")


def how_median(dates, times) -> str:
    """Odd count: the one run the median is (its date). Even: the two middle times."""
    n, o = len(times), np.argsort(times, kind="stable")
    if n % 2:
        return f"median of {n} run{'s' * (n > 1)}: the run on {_day(dates[o[n // 2]])}"
    a, b = times[o[n // 2 - 1]], times[o[n // 2]]
    return f"median of {n} runs: midpoint of {fmt_time(a)} and {fmt_time(b)}"


ORD = ["best", "2nd", "3rd", "4th"]


def how_pair(dates, times, i: int, j: int) -> str:
    n, t = len(times), np.sort(times)
    if n == 1:
        return f"1 run: the run on {_day(dates[0])}"
    a, b = pair_ranks(n, i, j)
    listed = " · ".join(f"{ORD[k]} {fmt_time(t[k])}" for k in range(b + 1))
    return f"of {n} runs: {listed} → midpoint of {ORD[a]} and {ORD[b]}"


def window_runs(method: str, s: dict, d) -> tuple:
    """(dates, times) the method's target is taken over."""
    w = _window(s, d, LATEST_DAYS if method in LATEST else TARGET_WINDOW_DAYS)
    dates, times = s["dates"][w], s["times"][w]
    if method in LATEST:                       # latest 13; dates ascending
        dates, times = dates[-LATEST_RUNS:], times[-LATEST_RUNS:]
    return dates, times


def ordinal(k: int) -> str:
    return {1: "best", 2: "2nd", 3: "3rd"}.get(k, f"{k}th")


def how_quant(dates, times, q: float) -> str:
    n, o, pos, pt = len(times), np.argsort(times, kind="stable"), q * (len(times) + 1), f"{q:.0%} point"
    if pos <= 1:
        return f"of {n} run{'s' * (n > 1)}: the {pt} is the best run, on {_day(dates[o[0]])}"
    k, f = int(pos), pos - int(pos)
    if f < 1e-9:
        return f"of {n} runs: the {pt} is the {ordinal(k)}, the run on {_day(dates[o[k - 1]])}"
    a, b = times[o[k - 1]], times[o[k]]
    return (f"of {n} runs: the {pt} is {f:.2f} of the way from the {ordinal(k)} ({fmt_time(a)}) "
            f"to the {ordinal(k + 1)} ({fmt_time(b)})")


def target_of(method: str, times) -> float:
    """The method's target from the window's times (any order)."""
    if method in QUANT:
        return float(np.quantile(times, QUANT[method], method="weibull"))
    if method in PAIR:
        return pair_mid(times, *PAIR[method])
    return float(np.median(times))


def make_rule(method: str):
    def rule(s, d):
        dates, times = window_runs(method, s, d)
        if not len(times):
            return np.nan, 0, ""
        if method in QUANT:
            how = how_quant(dates, times, QUANT[method])
        elif method in PAIR:
            how = how_pair(dates, times, *PAIR[method])
        else:
            how = how_median(dates, times)
        return target_of(method, times), len(times), how
    return rule


FLOOR = {m: BUGGY_FLOOR for m in ("M6", "M7", "M8")}


def method_handicap(method: str, handicap: dict, runs: pd.DataFrame) -> dict:
    """The database's handicaps (by athlete_id), with the method's overrides."""
    ids = dict(zip(runs["athlete_name"], runs["athlete_id"]))
    return handicap | {ids[n]: h for n, h in HANDICAP_OVERRIDE.get(method, {}).items() if n in ids}


RULES = {m: make_rule(m) for m in METHODS}


def self_check() -> None:
    assert pair_mid([1300, 1200, 1250, 1400], 0, 2) == 1250      # (1200+1300)/2
    days = np.array(["2026-01-03", "2026-01-10", "2026-01-17"], "datetime64[D]")
    s = {"dates": days, "times": np.array([1300.0, 1200.0, 1400.0])}
    d = np.datetime64("2026-01-24")
    assert RULES["M0"](s, np.datetime64("2026-01-10"))[:2] == (1300.0, 1)   # event day excluded
    assert RULES["M0"](s, d) == (1300.0, 3, "median of 3 runs: the run on 3 Jan 2026")
    assert RULES["M5"](s, np.datetime64("2026-01-10"))[2] == "1 run: the run on 3 Jan 2026"
    two = {"dates": days[:2], "times": np.array([1300.0, 1200.0])}
    assert RULES["M0"](two, d)[2] == "median of 2 runs: midpoint of 20:00 and 21:40"
    many = {"dates": np.arange(np.datetime64("2026-01-01"), np.datetime64("2026-01-21")),
            "times": np.arange(1000.0, 1020.0)}                    # 20 daily runs
    d21 = np.datetime64("2026-01-21")
    assert len(window_runs("M5", many, d21)[1]) == 13                     # 1007..1019
    assert RULES["M5"](many, d21)[0] == 1009                               # (1008+1010)/2
    assert RULES["M6"](many, d21)[:2] == (1009.0, 13)                      # the 3rd-best
    assert RULES["M7"](many, d21)[0] == 1009.5                             # 3rd/4th halfway
    assert RULES["M6"](s, d)[0] == 1200 and RULES["M7"](s, d)[0] == 1200   # 3 runs: the best
    assert RULES["M6"](many, d21)[2] == "of 13 runs: the 21% point is the 3rd, the run on 10 Jan 2026"
    assert RULES["M7"](many, d21)[2].endswith("0.50 of the way from the 3rd (16:49) to the 4th (16:50)")
    # Buggy floor: 2 buggy runs -> the regular target × (1 + h); M0 keeps its own buggy target.
    p = pd.DataFrame({"athlete_id": [1], "mode": ["buggy"], "run_date": [pd.Timestamp("2026-01-24")]})
    ser = {(1, "buggy"): two, (1, "nonbuggy"): s}
    f = targets(p, ser, {1: 0.1}, RULES["M6"], FLOOR["M6"]).iloc[0]
    assert f.target_basis == "nonbuggy+handicap" and np.isclose(f.target_seconds, 1200 * 1.1)
    assert f.how.startswith("only 2 buggy runs, under the floor of 5 → regular target 20:00")
    assert targets(p, ser, {1: 0.1}, RULES["M0"]).iloc[0].target_basis == "buggy"
    assert RULES["M8"](many, d21)[:2] == RULES["M5"](many, d21)[:2] and FLOOR["M8"] == BUGGY_FLOOR
    rn = pd.DataFrame({"athlete_name": ["George", "Raju", "Duncan"], "athlete_id": [7, 8, 9]})
    assert method_handicap("M8", {7: 0.13, 8: 0.15, 9: 0.15}, rn) == {7: 0.12, 8: 0.15, 9: 0.05}
    assert method_handicap("M0", {7: 0.12, 8: 0.15, 9: 0.05}, rn) == {7: 0.13, 8: 0.15, 9: 0.15}   # pre-M5 values
    assert method_handicap("M6", {7: 0.13}, rn) == {7: 0.13}
    assert HANDICAP_OVERRIDE["M5"] == HANDICAP_OVERRIDE["M8"]
    assert pair_mid([1300, 1200, 1250], 1, 3) == 1275                      # 3 runs: 2nd and 3rd
    assert pair_mid([1300, 1200], 1, 3) == 1250                            # 2 runs: best and 2nd
    assert pair_mid([1300], 1, 3) == 1300
    assert pair_mid([1300, 1200, 1250, 1400], 1, 3) == 1325                # 4 runs: 2nd and 4th
    assert RULES["M5"](s, d)[:2] == (1350.0, 3)                            # (21:40 + 23:20) / 2
    assert RULES["M5"](s, d)[2] == "of 3 runs: best 20:00 · 2nd 21:40 · 3rd 23:20 → midpoint of 2nd and 3rd"
    assert RULES["M5"](many, np.datetime64("2026-01-21"))[2].endswith("→ midpoint of 2nd and 4th")


# --------------------------------------------------------------------------- #
# Head-to-heads under a rule — the app's arithmetic from the target on
# --------------------------------------------------------------------------- #
KIND = {"buggy": "buggy", "nonbuggy": "regular"}


def round2(x):
    """DuckDB's round(): half away from zero."""
    return np.sign(x) * np.floor(np.abs(x) * 100 + 0.5) / 100


def targets(parts: pd.DataFrame, series: dict, handicap: dict, rule, floor: int = 0) -> pd.DataFrame:
    """Each participant's target, with the handicap bridge from the other mode
    when their own mode has no runs (× (1+h) for a buggy run, ÷ for regular),
    or, for a buggy run, fewer than `floor` buggy runs and some regular ones."""
    empty = {"dates": np.array([], "datetime64[D]"), "times": np.array([])}
    rows = []
    for r in parts.itertuples():
        d = np.datetime64(r.run_date, "D")
        other = "nonbuggy" if r.mode == "buggy" else "buggy"
        t, n, how = rule(series.get((r.athlete_id, r.mode), empty), d)
        basis = r.mode
        few = r.mode == "buggy" and 0 < n < floor
        ot, on, ohow = rule(series.get((r.athlete_id, other), empty), d) if n == 0 or few else (0, 0, "")
        if n == 0 or (few and on):
            why = f"only {n} buggy run{'s' * (n > 1)}, under the floor of {floor}" if few else f"no {KIND[r.mode]} runs"
            n = on
            h = 1 + handicap.get(r.athlete_id, HANDICAP_DEFAULT)
            t = ot * h if r.mode == "buggy" else ot / h
            basis = "nonbuggy+handicap" if r.mode == "buggy" else "buggy-handicap"
            if n:
                how = (f"{why} → {KIND[other]} target {fmt_time(ot)} "
                       f"{'×' if r.mode == 'buggy' else '÷'} {h:.2f} handicap = {fmt_time(t)}"
                       f"; {KIND[other]} target: {ohow}")
        rows.append((t, n, basis, how))
    out = parts.copy()
    out[["target_seconds", "n_window", "target_basis", "how"]] = pd.DataFrame(rows, index=parts.index)
    return out


def rank(tg: pd.DataFrame) -> pd.DataFrame:
    v = tg[tg["n_window"] >= 1].copy()                       # demote rule
    v = v[v.groupby(["event_id", "run_date"])["athlete_id"].transform("size") >= 2]
    v["pct_diff"] = round2((v["actual_seconds"] - v["target_seconds"])
                           / v["target_seconds"] * 100)
    g = v.groupby(["event_id", "run_date"])
    v["place_rank"] = g["pct_diff"].rank(method="min").astype(int)
    v["n_ranked"] = g["athlete_id"].transform("size")
    order = list(ATHLETE_COLORS).index
    v["classification"] = g["athlete_name"].transform(lambda s: " vs ".join(sorted(s, key=order)))
    return v


def check_app(m5_h2h: pd.DataFrame, app: pd.DataFrame) -> None:
    k = ["event_id", "run_date", "athlete_id"]
    m = m5_h2h.merge(app, on=k, how="outer", suffixes=("", "_app"), indicator=True)
    assert (m["_merge"] == "both").all(), m[m["_merge"] != "both"][k + ["_merge"]]
    # Since 24 Dec 2026 the app rounds every target UP to a whole second (a
    # bridged one after the handicap, from an already rounded base), so it
    # matches this unrounded M5 rounded up, and is never more than 2 s easier.
    same = ~m["target_basis"].str.contains("handicap")
    assert np.allclose(np.ceil(m.loc[same, "target_seconds"].round(6)),
                       m.loc[same, "target_seconds_app"])
    gap = m["target_seconds_app"] - m["target_seconds"]
    assert gap.between(0, 2).all()
    assert (m["pct_diff"] - m["pct_diff_app"]).abs().max() < 0.1
    # Places differ only where rounding made a dead heat (2 occasions at the switch).
    moved = m[m["place_rank"] != m["place_rank_app"]]
    assert moved.groupby(["event_id", "run_date"]).size().size <= 5, moved[k]
    assert (m["target_basis"] == m["target_basis_app"]).all()


def _occ(df):
    return {k: g for k, g in df.groupby(["event_id", "run_date"])}


def verdict(n, o) -> str:
    """method_impact's ladder: first match wins (o = current, n = proposed)."""
    if o is None:
        return "Gained"
    if n is None:
        return "Lost"
    win = lambda g: frozenset(g.loc[g["place_rank"] == 1, "athlete_id"])  # noqa: E731
    if win(n) != win(o):
        return "Winner changed"
    if dict(zip(n["athlete_id"], n["place_rank"])) != dict(zip(o["athlete_id"], o["place_rank"])):
        return "Places changed"
    if len(n) != len(o):
        return "Roster changed"
    nm, om = _winning_margin(n), _winning_margin(o)
    if nm is not None and om is not None and abs(nm - om) >= 0.01:
        return "Margin only"
    return "Unchanged"


def verdicts(base: dict, other: dict) -> dict:
    return {k: verdict(other.get(k), base.get(k)) for k in set(base) | set(other)}


# --------------------------------------------------------------------------- #
# Load
# --------------------------------------------------------------------------- #
def load(db: str):
    con = duckdb.connect(db, read_only=True)
    q = lambda sql: con.execute(sql).df()  # noqa: E731
    runs = q("""SELECT r.athlete_id, a.athlete_name, r.event_id, r.run_date,
                       r.time_seconds, r.is_buggy, r.mode
                FROM parkrun.v_results_moded r JOIN parkrun.athletes a USING (athlete_id)
                WHERE r.time_seconds IS NOT NULL""")
    app = q("SELECT * FROM parkrun.v_head_to_head")
    events = q("SELECT event_id, short_name FROM parkrun.events")
    handicap = dict(q("SELECT athlete_id, handicap FROM parkrun.buggy_handicap").values)
    con.close()
    runs = runs.merge(events, on="event_id", how="left")
    runs["run_date"] = pd.to_datetime(runs["run_date"])
    app["run_date"] = pd.to_datetime(app["run_date"])
    runs = runs.sort_values(["run_date", "time_seconds"], kind="stable")
    series = {k: {"dates": g["run_date"].values.astype("datetime64[D]"),
                  "times": g["time_seconds"].to_numpy(float)}
              for k, g in runs.groupby(["athlete_id", "mode"])}
    together = runs.groupby(["event_id", "run_date"])["athlete_id"].transform("size") >= 2
    parts = runs[together].rename(columns={"time_seconds": "actual_seconds"}).reset_index(drop=True)
    return runs, series, parts, app, handicap


# --------------------------------------------------------------------------- #
# Figures
# --------------------------------------------------------------------------- #
def fig_json(fig: go.Figure, lock: bool = True) -> dict:
    d = json.loads(pio.to_json(lock_zoom(fig) if lock else fig))
    d["layout"].pop("template", None)    # one shared template, set in the page
    return d


def bold(md: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(md, quote=False))


def table_html(rows: pd.DataFrame) -> str:
    d = rows.sort_values(["place_rank", "pct_diff"])
    basis = {"nonbuggy+handicap": "regular + handicap", "buggy-handicap": "🛒 ÷ handicap",
             "buggy": "🛒", "nonbuggy": "regular"}
    body = "".join(
        f"<tr><td>{MEDAL[int(r.place_rank)]}</td><td>{html.escape(r.athlete_name)}"
        f"{' 🛒' if r.is_buggy else ''}</td><td>{fmt_time(r.actual_seconds)}</td>"
        f"<td>{fmt_time(r.target_seconds)}</td><td>{r.pct_diff:+.2f}%</td>"
        f"<td>{basis.get(r.target_basis, '')}</td><td>{int(r.n_window)}</td></tr>"
        for r in d.itertuples())
    # The working goes under the table, not in a column: a 4-column panel is
    # too narrow for it, and a column made every panel scroll sideways.
    how = "".join(f"<li><b>{html.escape(r.athlete_name)}{' 🛒' if r.is_buggy else ''}</b>: "
                  f"{html.escape(r.how)}</li>" for r in d.itertuples())
    return ("<table class='res'><tr><th></th><th>Runner</th><th>Time</th><th>Target</th>"
            f"<th>vs form</th><th>Basis</th><th>Runs</th></tr>{body}</table>"
            f"<ul class='how'>{how}</ul>")


def occasion_panels(occ: dict, key) -> dict:
    """Per method: headline, victory chart and table, sharing one x-range."""
    present = {m: o[key] for m, o in occ.items() if key in o}
    pcts = pd.concat([g["pct_diff"] for g in present.values()])
    lo, hi = min(0.0, pcts.min()), max(0.0, pcts.max())
    pad = max(1.0, (hi - lo) * 0.30)
    out = {}
    for m, g in present.items():
        f = _victory_fig(g)
        f.update_xaxes(range=[hi + pad, lo - pad], tickformat=PCT)
        out[m] = {"head": bold(_h2h_headline(g)), "fig": fig_json(f), "table": table_html(g)}
    return out


def scatter_rows(tg: dict) -> list:
    """One point per runner per head-to-head per proposed method: how its
    target differs from the current one, as a signed % of it. Plain rows, not a figure:
    the page builds the chart itself so the year filter can drop points and the
    best-fit lines can be refitted to what is shown."""
    k = ["event_id", "run_date", "athlete_id"]
    base = tg["M0"][tg["M0"]["n_window"] >= 1]
    out = []
    for m in (m for m in METHODS if m != "M0"):
        x = base.merge(tg[m][tg[m]["n_window"] >= 1], on=k, suffixes=("", "_n"))
        # Signed: negative = the proposal sets a faster (harder) target than today.
        x["chg"] = (x["target_seconds_n"] - x["target_seconds"]) / x["target_seconds"] * 100
        for r in x.itertuples():
            out.append({"date": f"{r.run_date:%Y-%m-%d}", "chg": round(float(r.chg), 4),
                        "ath": r.athlete_name, "mode": r.mode, "meth": m,
                        "who": r.athlete_name + (" 🛒" if r.is_buggy else ""),
                        "parkrun": r.short_name, "cur": fmt_time(r.target_seconds),
                        "new": fmt_time(r.target_seconds_n), "txt": pct2(r.chg)})
    return out


FACETS = [("George", "nonbuggy"), ("George", "buggy"), ("Raju", "nonbuggy"),
          ("Duncan", "nonbuggy"), ("Duncan", "buggy")]


def spread_frame(runs: pd.DataFrame, series: dict, method: str, start) -> pd.DataFrame:
    """Every Saturday, per athlete × mode: each run in the method's window as a
    % from that Saturday's target -> min, Q1, median, Q3, max. No bridge, as in
    v_saturday_targets."""
    rule = RULES[method]
    sats = pd.date_range(start, runs["run_date"].max(), freq="W-SAT")
    ids = dict(zip(runs["athlete_name"], runs["athlete_id"]))
    rows = []
    for name, mode in FACETS:
        s = series.get((ids[name], mode))
        if s is None:
            continue
        for sat in sats:
            d = np.datetime64(sat.date(), "D")
            t, n, _ = rule(s, d)
            if n == 0:
                rows.append((name, mode, sat, *[np.nan] * 6))
                continue
            w = window_runs(method, s, d)[1]
            p = (w - t) / t * 100
            rows.append((name, mode, sat, p.min(), *np.percentile(p, [25, 50, 75]), p.max(), t))
    return pd.DataFrame(rows, columns=["athlete", "mode", "sat", "min", "q1", "med", "q3", "max",
                                       "target"])


def spread_fig(sp: pd.DataFrame) -> go.Figure:
    fig = make_subplots(rows=len(FACETS), cols=1, shared_xaxes=True, vertical_spacing=0.04,
                        subplot_titles=[f"{a}{' 🛒' if m == 'buggy' else ''}" for a, m in FACETS])
    for i, (a, m) in enumerate(FACETS, start=1):
        d = sp[(sp["athlete"] == a) & (sp["mode"] == m)]
        c = ATHLETE_COLORS[a]
        def band(top, bot, alpha, name):
            fig.add_trace(go.Scatter(x=d["sat"], y=d[top], mode="lines", line=dict(width=0),
                                     hoverinfo="skip", showlegend=False), row=i, col=1)
            fig.add_trace(go.Scatter(x=d["sat"], y=d[bot], mode="lines", line=dict(width=0),
                                     fill="tonexty", fillcolor=_rgba(c, alpha), name=name,
                                     showlegend=i == 1, legendgroup=name, hoverinfo="skip"),
                          row=i, col=1)
        band("max", "min", 0.18, "best – worst")
        band("q3", "q1", 0.45, "Q1 – Q3")
        fig.add_trace(go.Scatter(
            x=d["sat"], y=d["med"], mode="lines", line=dict(color=c, width=1, dash="dot"),
            name="median run", showlegend=i == 1, legendgroup="median",
            # Labels formatted here, not by plotly: d3 formats were not applied
            # to these values in the browser and showed 13 decimal places.
            customdata=d[["min", "q1", "med", "q3", "max"]].map(pct2).to_numpy(),
            hovertemplate="%{x|%d %b %Y}<br>best %{customdata[0]} · Q1 %{customdata[1]}"
                          "<br>median %{customdata[2]} · Q3 %{customdata[3]}"
                          "<br>worst %{customdata[4]}<extra></extra>"), row=i, col=1)
        fig.add_hline(y=0, line=dict(color="#555", width=1), row=i, col=1)
        # Clipped: one walked run reads +150% and would flatten every band.
        fig.update_yaxes(ticksuffix="%", tickformat=PCT, range=[40, -20], row=i, col=1)
    fig.update_layout(height=230 * len(FACETS), margin=dict(t=40, b=30, l=50, r=10),
                      legend=dict(orientation="h", y=1.02), hovermode="x")
    return fig


def lolli_frame(runs: pd.DataFrame, series: dict, handicap: dict, method: str, start) -> pd.DataFrame:
    """Every run from the first head-to-head on, against the target the method
    gives it that day: the head-to-head target, handicap bridge included. A run
    with no runs of either kind in the window has no target and is dropped."""
    r = runs[runs["run_date"] >= start].rename(columns={"time_seconds": "actual_seconds"})
    t = targets(r.reset_index(drop=True), series, handicap, RULES[method], FLOOR.get(method, 0))
    t = t[t["n_window"] >= 1].copy()
    t["pct"] = round2((t["actual_seconds"] - t["target_seconds"]) / t["target_seconds"] * 100)
    t["bridged"] = t["target_basis"] != t["mode"]
    return t


def lolli_fig(t: pd.DataFrame) -> go.Figure:
    fig = make_subplots(rows=len(FACETS), cols=1, shared_xaxes=True, vertical_spacing=0.04,
                        subplot_titles=[f"{a}{' 🛒' if m == 'buggy' else ''}" for a, m in FACETS])
    for i, (a, m) in enumerate(FACETS, start=1):
        d = t[(t["athlete_name"] == a) & (t["mode"] == m)]
        c = ATHLETE_COLORS[a]
        xs, ys = [], []
        for x, y in zip(d["run_date"], d["pct"]):      # one stem per run, broken by None
            xs += [x, x, None]
            ys += [0, y, None]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=_rgba(c, 0.45), width=1),
                                 hoverinfo="skip", showlegend=False), row=i, col=1)
        for bridged, sym in ((False, "circle"), (True, "circle-open")):
            e = d[d["bridged"] == bridged]
            fig.add_trace(go.Scatter(
                x=e["run_date"], y=e["pct"], mode="markers", showlegend=False,
                marker=dict(color=c, size=6, symbol=sym, line=dict(color=c, width=1.5)),
                customdata=np.column_stack([e["short_name"].fillna(""), e["actual_seconds"].map(fmt_time),
                                            e["target_seconds"].map(fmt_time), e["pct"].map(pct2),
                                            e["how"]]) if len(e) else None,
                hovertemplate="%{x|%d %b %Y} · %{customdata[0]}<br><b>%{customdata[1]}</b> against "
                              "target %{customdata[2]}: %{customdata[3]}<br>%{customdata[4]}<extra></extra>"),
                row=i, col=1)
        fig.add_hline(y=0, line=dict(color="#555", width=1), row=i, col=1)
        # Clipped as the spread chart is: one walked run reads +117%.
        fig.update_yaxes(ticksuffix="%", tickformat=PCT, range=[40, -20], row=i, col=1)
    fig.update_layout(height=230 * len(FACETS), margin=dict(t=40, b=30, l=50, r=10), hovermode="closest")
    return fig


def _rgba(hexc: str, a: float) -> str:
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{a})"


# --------------------------------------------------------------------------- #
# Page
# --------------------------------------------------------------------------- #
def summary_table(occ: dict, vs: dict) -> pd.DataFrame:
    rows = []
    for m in METHODS:
        df = pd.concat(occ[m].values())
        firsts = df[df["place_rank"] == 1].groupby("athlete_name").size()
        row = {"method": m, "head_to_heads": len(occ[m])}
        if m != "M0":
            row |= {v: sum(x == v for x in vs[m].values()) for v in VERDICTS}
        row |= {f"1sts {a}": int(firsts.get(a, 0)) for a in ATHLETE_COLORS}
        rows.append(row)
    return pd.DataFrame(rows).fillna("").astype(str).replace(r"\.0$", "", regex=True)


def opts(values: list, selected) -> str:
    return "".join(f'<option{" selected" if v == selected else ""}>{v}</option>' for v in values)


def boxes(key: str, opts: dict) -> str:
    return "".join(f'<label><input type="checkbox" data-k="{key}" value="{html.escape(str(v))}" '
                   f'checked> {html.escape(str(t))}</label>' for v, t in opts.items())


DASH = {"M0": "solid", "M5": "longdash", "M6": "dash", "M7": "dashdot", "M8": "dot"}


def trend_lines(frames: dict, runs: pd.DataFrame, series: dict, hc: dict) -> dict:
    """The Saturday targets the trend draws: a buggy line under its method's
    floor (1 to floor-1 buggy runs) takes the bridged target the head-to-head
    would use. Where there are no buggy runs at all the line still breaks, as
    in v_saturday_targets: bridging there would draw a buggy form that never existed."""
    ids = dict(zip(runs["athlete_name"], runs["athlete_id"]))
    out = {}
    for m, f in frames.items():
        f = f.assign(bridged=False)
        b = f[(f["mode"] == "buggy") & f["target"].notna()] if FLOOR.get(m) else f.iloc[:0]
        if len(b):
            p = pd.DataFrame({"athlete_id": b["athlete"].map(ids), "run_date": b["sat"], "mode": "buggy"})
            t = targets(p, series, hc[m], RULES[m], FLOOR[m])
            f.loc[b.index, "target"] = t["target_seconds"]
            f.loc[b.index, "bridged"] = t["target_basis"] != "buggy"
        out[m] = f
    return out


def trend_fig(frames: dict, runs: pd.DataFrame, lolf: dict) -> go.Figure:
    """One line per athlete × mode × method: the target on every Saturday, and
    one marker per parkrun run. meta carries the keys the page filters on
    (meth "runs" for the markers); layout.meta one y-axis per athlete × mode,
    since the page shows one at a time. Each marker's customdata ends with one
    line per method (target, runs behind it, % against it) from the lollipop
    frames, so the page can list only the methods ticked."""
    fig, axes = go.Figure(), {}
    start = min(f["sat"].min() for f in frames.values())
    k = ["athlete_id", "run_date", "event_id"]
    for name, mode in FACETS:
        d = runs[(runs["athlete_name"] == name) & (runs["mode"] == mode) & (runs["run_date"] >= start)]
        allt = pd.concat(f.loc[(f["athlete"] == name) & (f["mode"] == mode), "target"] for f in frames.values()).dropna()
        if not len(d) or not len(allt):
            continue
        lines = []
        for m, lf in lolf.items():
            x = d[k].merge(lf[k + ["target_seconds", "n_window", "pct", "bridged"]], on=k, how="left")
            lines.append([f"{m}: no target" if pd.isna(r.target_seconds) else
                          f"{m}: target {fmt_time(r.target_seconds)} from {int(r.n_window)} "
                          f"run{'s' * (r.n_window != 1)} · <b>{pct2(r.pct)}</b>"
                          + (" (via the buggy handicap)" if r.bridged else "") for r in x.itertuples()])
        fig.add_trace(go.Scatter(
            x=d["run_date"], y=d["time_seconds"].astype(float), mode="markers", name="parkrun times",
            meta={"ath": name, "mode": mode, "meth": "runs"},
            marker=dict(color=ATHLETE_COLORS[name], size=6, opacity=0.55,
                        symbol="circle" if mode == "nonbuggy" else "circle-open"),
            customdata=np.column_stack([d["short_name"].fillna(""), d["time_seconds"].map(fmt_time), *lines]),
            hovertemplate="%{x|%d %b %Y}<br>%{hovertext}<extra></extra>"))   # hovertext set by the page
        for m, f in frames.items():
            t = f[(f["athlete"] == name) & (f["mode"] == mode)]
            if t["target"].notna().sum() == 0:
                continue
            fig.add_trace(go.Scatter(
                x=t["sat"], y=t["target"], mode="lines", name=f"{METHODS[m]}",
                meta={"ath": name, "mode": mode, "meth": m},
                line=dict(color=ATHLETE_COLORS[name], dash=DASH[m], width=2),
                customdata=t["target"].map(fmt_time) + np.where(t["bridged"], " (regular target via the buggy handicap)", ""),
                hovertemplate=f"<b>{m}</b> target<br>%{{x|%d %b %Y}}: %{{customdata}}<extra></extra>"))
        # Up to 10% past the slowest target: George's two walks (54:20, 58:45) would squash every line.
        lo = min(allt.min(), d["time_seconds"].min()) - 20
        hi = allt.max() * 1.1
        step = 60 if hi - lo < 900 else 120          # a tick every 1 or 2 minutes
        ticks = np.arange(lo // step * step + step, hi, step)
        axes[f"{name}|{mode}"] = {"range": [float(hi), float(lo)],     # flipped: faster reads up
                                  "tickvals": ticks.tolist(), "ticktext": [fmt_time(v) for v in ticks]}
    fig.update_layout(height=520, margin=dict(t=20, b=40, l=60, r=10), hovermode="closest",
                      legend=dict(font=dict(size=11)), meta=axes,
                      yaxis=dict(title="target / parkrun time"))
    return fig


def calc_rows(h2h: dict) -> list:
    """One row per runner per head-to-head per method: the working behind each
    target that decided a result. Newest first."""
    out = []
    for m, h in h2h.items():
        for r in h.itertuples():
            out.append({"date": f"{r.run_date:%Y-%m-%d}", "day": _day(r.run_date),
                        "parkrun": r.short_name, "ath": r.athlete_name, "mode": r.mode,
                        "meth": m, "place": MEDAL[int(r.place_rank)],
                        "time": fmt_time(r.actual_seconds), "target": fmt_time(r.target_seconds),
                        "pct": f"{r.pct_diff:+.2f}%", "n": int(r.n_window), "how": r.how})
    return sorted(out, key=lambda x: (x["date"], x["parkrun"], x["ath"], x["meth"]), reverse=True)


SCATTER_COLORS = {"M5": "#d95f02", "M6": "#66a61e", "M7": "#1f78b4", "M8": "#e7298a"}


def page(summ, occ_index, panels, scatter, spreads, trend, calc, data_to: str,
         spread_years: list, lollis: dict) -> str:
    explain = "".join(f"<div class='card' data-m='{m}'><h3>{html.escape(METHODS[m])}</h3><p>{EXPLAIN[m]}</p></div>"
                      for m in METHODS)
    template = json.loads(pio.to_json(go.Figure(layout=dict(template="plotly_white"))))["layout"]["template"]
    years = sorted({r["date"][:4] for r in scatter}, reverse=True)      # newest first
    data = {"occ": occ_index, "panels": panels, "scatter": scatter, "scatterOrigin": int(years[-1]),
            "scatterColors": SCATTER_COLORS,
            "spreads": spreads, "lollis": lollis, "trend": trend, "calc": calc, "methods": METHODS, "template": template,
            "config": PLOTLY_CONFIG}
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Target methods</title>
<script src="{PLOTLY_JS}"></script>
<style>
 body{{font:15px/1.45 system-ui,-apple-system,sans-serif;margin:0;padding:0 16px 48px;background:#fafafa;color:#1a1a1a}}
 main{{max-width:1500px;margin:auto}} h1{{margin:24px 0 4px}} h2{{margin-top:40px;border-bottom:1px solid #ddd;padding-bottom:4px}}
 .cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}}
 .card{{background:#fff;border:1px solid #e3e3e3;border-radius:8px;padding:10px 14px}} .card h3{{margin:4px 0;font-size:15px}}
 table{{border-collapse:collapse;font-variant-numeric:tabular-nums}} td,th{{padding:4px 10px;border-bottom:1px solid #eee;text-align:right}}
 td:first-child,th:first-child{{text-align:left}} .wrap{{overflow-x:auto}}
 .controls{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:8px 0 14px}}
 select,button{{font:inherit;padding:4px 8px}} #occsel{{max-width:100%}}
 .cols{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px}}
 .col{{min-width:0;overflow-x:auto;background:#fff;border:1px solid #e3e3e3;border-radius:8px;padding:10px}} .col h3{{margin:0 0 6px;font-size:14px}}
 .badge{{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;background:#eee;margin-left:6px}}
 .badge.Winner{{background:#ffd6d6}} .badge.Places{{background:#ffe9c2}} .badge.Roster,.badge.Gained,.badge.Lost{{background:#e3dcff}}
 .res td,.res th{{font-size:13px;padding:2px 3px}}
 fieldset{{border:1px solid #e3e3e3;border-radius:8px;padding:4px 10px;display:flex;flex-wrap:wrap;gap:4px 12px}}
 legend{{font-size:12px;color:#777;padding:0 4px}} .muted{{color:#777}}
 .master{{position:sticky;top:0;z-index:10;background:#fafafa;padding:8px 0;border-bottom:1px solid #ddd;
  display:flex;flex-wrap:wrap;gap:10px;align-items:center}} .master fieldset{{background:#fff}}
 table.fits{{margin:8px 0}} table.fits td,table.fits th{{font-size:13px}}
 .facets{{display:flex;flex-wrap:wrap;gap:6px}}
 .facets button{{background:#fff;border:1px solid var(--c);border-radius:16px;padding:4px 12px;cursor:pointer;color:#1a1a1a}}
 .facets button[aria-pressed="true"]{{background:color-mix(in srgb,var(--c) 20%,#fff);border-width:2px;padding:3px 11px;font-weight:600}}
 ul.how{{margin:6px 0 0;padding-left:18px;font-size:12px;color:#444}}
 td.how{{text-align:left;font-size:12px;color:#444;min-width:16em}}
 #calc{{max-height:70vh;overflow:auto;border:1px solid #e3e3e3;border-radius:8px;background:#fff}}
 #calc table{{width:100%}} #calc th{{position:sticky;top:0;background:#fff}} #calc td,#calc th{{font-size:13px}}
</style></head><body><main>
<h1>Head-to-head target methods</h1>
<p class="muted">Every head-to-head re-scored under each method. Only the target changes; the
handicap bridge, the demote rule, the % against form and the ranking are the app's own. The
current method is reproduced exactly before anything is compared. <b>Data to {data_to}</b>,
{len(occ_index)} head-to-heads.</p>
<div class="master" id="master"><fieldset><legend>Methods shown everywhere on this page</legend>
{boxes("mmeth", {m: METHODS[m] for m in METHODS})}</fieldset>
<fieldset><legend>Years: the four charts</legend><label><select id="yfrom">{opts(spread_years, spread_years[0])}</select></label>
 <label>to <select id="yto">{opts(spread_years, spread_years[-1])}</select></label></fieldset>
<span class="muted">Each section's own method boxes work inside this choice.</span></div>
<h2>The methods</h2><div class="cards">{explain}</div>
<h2>How many results change</h2>
<p class="muted">Each proposed method against the current one, per head-to-head. First match wins:
winner changed › places changed › roster changed (someone ranked or demoted) › gained/lost
(a head-to-head under one method only) › margin only (≥ 0.01 pts) › unchanged.</p>
<div class="wrap">{summ.to_html(index=False, border=0, table_id="summ")}</div>
<h2>Side by side</h2>
<div class="controls">
 <label><input type="checkbox" id="changed" checked> changed under any method</label>
 <select id="cls"></select><select id="yr"></select>
 <button id="prev">‹</button><select id="occsel"></select><button id="next">›</button>
 <span id="count" class="muted"></span></div>
<div class="cols" id="cols"></div>
<h2>How each target moves</h2>
<p class="muted">This chart and the next three follow the <b>Years</b> range in the bar at the top: a from–to
range rather than ticked years, because a spread band left with a hole in it would be filled straight across the hole.</p>
<p class="muted">One point per runner per head-to-head: the proposed target minus the current one, as a % of the
current one. <b>Below 0, the proposal sets a faster (harder) target; above 0, a slower (easier) one.</b> Colour is the method, shape the runner (● George, ■ Raju, ◆ Duncan), and an open shape a
buggy run. Tick boxes to choose points. The lines are least-squares lines of best fit, one per runner,
mode and method, refitted to the points shown; their equations are in the table under the chart.</p>
<div class="controls" id="scatterctl">
 <fieldset><legend>Runner</legend>{boxes("ath", {n: n for n in ATHLETE_COLORS})}</fieldset>
 <fieldset><legend>Mode</legend>{boxes("mode", {"nonbuggy": "Regular", "buggy": "Buggy 🛒"})}</fieldset>
 <fieldset><legend>Method</legend>{boxes("meth", {m: m for m in METHODS if m != "M0"})}</fieldset>
</div><div id="scatter"></div><div id="fits"></div>
<h2>Target time over time</h2>
<p class="muted">One runner and kind of run at a time: each method's target on every Saturday from the first
head-to-head on (no bridge, as on the app's Form tab), line style the method. A gap means no runs of that kind in
the window. The dots are the actual parkrun times (open for a buggy run); hover one for its time and, for each
method ticked, the target it was set that day, how many runs that target came from and the % against it. That
is the head-to-head target, so where the line has a gap it is borrowed through the buggy handicap, and the hover
says so. <b>The y-axis is flipped: faster times are higher.</b> It stops 10% past the slowest target, so
George's two walked runs are off the bottom. Drag to zoom, double-click to reset.</p>
<div class="controls" id="trendctl">
 <div class="facets" id="trendfacet">{"".join(
    f'<button type="button" data-f="{a}|{m}" style="--c:{ATHLETE_COLORS[a]}" aria-pressed="{str(i == 0).lower()}">'
    f'{a} · {"buggy" if m == "buggy" else "regular"}</button>' for i, (a, m) in enumerate(FACETS))}</div>
 <fieldset><legend>Method</legend>{boxes("meth", {m: m + (" (current)" if m == "M0" else "") for m in METHODS})}</fieldset>
 <fieldset><legend>Show</legend>{boxes("runs", {"runs": "parkrun times"})}</fieldset>
</div><div id="trend"></div>
<h2>Spread of runs around the target</h2>
<p class="muted">Every Saturday, per runner and kind of run: each run in that method's window, as a % from
the target it gives that Saturday, from the first head-to-head on. Light band best–worst, dark band Q1–Q3, dotted line the median run,
solid 0 line the target. Under the current method the dotted line sits on 0 by definition. <b>The y-axis
is flipped: up is faster than the target</b> (negative), down slower. It stops at −20% and +40% (a walked run would flatten the
bands); hover for the exact figures, drag to zoom, double-click to reset.</p>
<div class="controls" id="spreadctl"><select id="spm"></select></div><div id="spread"></div>
<h2>Each run against its target</h2>
<p class="muted">Every run from the first head-to-head on, per runner and kind of run: one lollipop per parkrun,
from the target (0) to the time, as a % of the target the chosen method gives that day. <b>The y-axis is flipped:
a lollipop pointing up is faster than the target</b> (negative), down slower. This is the head-to-head target, run for every run: where a runner had no runs of that kind in the
window, the target is borrowed from the other kind through the buggy handicap, drawn as an open circle. A run with
no runs of either kind in the window has no target and is left out. The y-axis stops at −20% and +40%; hover for the
exact figure and how the target was worked out, drag to zoom, double-click to reset.</p>
<div class="controls" id="lolctl"><fieldset><legend>Target method</legend>{"".join(
    f'<label><input type="radio" name="lolm" value="{m}"{" checked" if m == "M0" else ""}> '
    f'{html.escape(METHODS[m])}</label>' for m in METHODS)}</fieldset>
</div><div id="lolli"></div>
<h2>How each target was worked out</h2>
<p class="muted">One row per runner per head-to-head per method: the target that decided the result, and the
runs behind it. A median of an odd number of runs is one run, shown by its date; of an even number, the
midpoint of the two middle times. M5 lists the best to the 4th-best times (or
fewer, when there were fewer runs); M6 and M7 say which runs their point falls between. Where a runner had no runs of
that kind, or under M6, M7 and M8 fewer than 5 buggy runs, the target was borrowed from the other kind through the buggy
handicap, and the row says so. Tick boxes to choose rows. <b>Methods side by side</b> gives one row per
runner per head-to-head instead, with each chosen method's target and % against it; a blank means that
method did not rank the runner.</p>
<div class="controls" id="calcctl">
 <fieldset><legend>Layout</legend><label><input type="radio" name="calcview" value="long" checked> One row per method, with the working</label>
 <label><input type="radio" name="calcview" value="wide"> Methods side by side</label></fieldset>
 <fieldset><legend>Runner</legend>{boxes("ath", {n: n for n in ATHLETE_COLORS})}</fieldset>
 <fieldset><legend>Mode</legend>{boxes("mode", {"nonbuggy": "Regular", "buggy": "Buggy 🛒"})}</fieldset>
 <fieldset><legend>Method</legend>{boxes("meth", {m: m + (" (current)" if m == "M0" else "") for m in METHODS})}</fieldset>
 <span class="count" id="calccount"></span>
</div><div id="calc"></div>
</main><script>
const D={json.dumps(data, separators=(",", ":"), default=str)};
const M=Object.keys(D.methods), cfg=D.config;
function draw(el,f,cfg2){{f.layout.template=D.template;f.layout.autosize=true;Plotly.react(el,f.data,f.layout,Object.assign({{responsive:true}},cfg2||cfg))}}
const cls=document.getElementById('cls'),yr=document.getElementById('yr'),sel=document.getElementById('occsel');
const opt=(s,v,t)=>{{const o=document.createElement('option');o.value=v;o.textContent=t;s.appendChild(o)}};
opt(cls,'','All classifications');[...new Set(D.occ.map(o=>o.cls))].sort().forEach(c=>opt(cls,c,c));
opt(yr,'','All years');[...new Set(D.occ.map(o=>o.year))].sort().reverse().forEach(y=>opt(yr,y,y));
function fill(){{const ch=document.getElementById('changed').checked;sel.innerHTML='';
 const ms=MSEL(),chg=o=>Object.entries(o.v).some(([m,v])=>ms.includes(m)&&!['Unchanged','Margin only'].includes(v));
 const list=D.occ.filter(o=>(!ch||chg(o))&&(!cls.value||o.cls===cls.value)&&(!yr.value||o.year==yr.value));
 list.forEach(o=>opt(sel,o.key,o.label));document.getElementById('count').textContent=list.length+' head-to-heads';show()}}
function show(){{const c=document.getElementById('cols');c.innerHTML='';const p=D.panels[sel.value];if(!p)return;
 const o=D.occ.find(o=>o.key===sel.value);
 const todo=[];MSEL().forEach(m=>{{const d=document.createElement('div');d.className='col';const v=o.v[m]||'';
  d.innerHTML='<h3>'+D.methods[m]+(v?'<span class="badge '+v.split(' ')[0]+'">'+v+'</span>':'')+'</h3>';
  if(p[m]){{d.innerHTML+='<div>'+p[m].head+'</div>';const g=document.createElement('div');d.appendChild(g);
   d.insertAdjacentHTML('beforeend',p[m].table);c.appendChild(d);todo.push([g,p[m].fig])}}
  else{{d.innerHTML+='<p class="muted">Not a head-to-head under this method: fewer than two runners had a target.</p>';c.appendChild(d)}}}});todo.forEach(([g,f])=>draw(g,structuredClone(f)))}}
['changed','cls','yr'].forEach(i=>document.getElementById(i).onchange=fill);sel.onchange=show;
document.getElementById('prev').onclick=()=>{{if(sel.selectedIndex>0){{sel.selectedIndex--;show()}}}};
document.getElementById('next').onclick=()=>{{if(sel.selectedIndex<sel.options.length-1){{sel.selectedIndex++;show()}}}};
const MSEL=()=>[...document.querySelectorAll('#master input:checked')].map(i=>i.value);
const yfrom=document.getElementById('yfrom'),yto=document.getElementById('yto');
const YRS=()=>[Math.min(+yfrom.value,+yto.value),Math.max(+yfrom.value,+yto.value)];
fill();
const SCOL=D.scatterColors,SYM={{George:'circle',Raju:'square',Duncan:'diamond'}};
const T0=Date.UTC(D.scatterOrigin,0,1),YR=365.25*864e5,f2=v=>v.toFixed(2);
function scatterDraw(){{const on=k=>[...document.querySelectorAll('#scatterctl input[data-k="'+k+'"]:checked')].map(i=>i.value);
 const a=on('ath'),md=on('mode'),me=on('meth'),[y0,y1]=YRS();
 const pts=D.scatter.filter(p=>{{const y=+p.date.slice(0,4);return a.includes(p.ath)&&md.includes(p.mode)&&me.includes(p.meth)&&y>=y0&&y<=y1}});
 const groups={{}};pts.forEach(p=>{{(groups[p.ath+'|'+p.mode+'|'+p.meth]??=[]).push(p)}});
 const traces=Object.entries(groups).map(([k,g])=>{{const [ath,mode,meth]=k.split('|');return {{type:'scattergl',mode:'markers',
  name:ath+(mode==='buggy'?' 🛒':'')+' · '+meth,x:g.map(p=>p.date),y:g.map(p=>p.chg),
  customdata:g.map(p=>[p.who,p.parkrun,p.cur,p.new,p.txt]),
  marker:{{size:6,color:SCOL[meth],opacity:0.6,symbol:SYM[ath]+(mode==='buggy'?'-open':'')}},
  hovertemplate:'%{{x|%d %b %Y}} · %{{customdata[1]}}<br><b>%{{customdata[0]}}</b><br>current %{{customdata[2]}} → %{{customdata[3]}}<br>%{{customdata[4]}} change<extra></extra>'}}}});
 // Least squares per runner × mode × method over the points shown: y = c + b·x,
 // x in years since 1 Jan of the first year. Display order: runner, mode, method.
 const eq=[],day=x=>new Date(T0+x*YR).toISOString().slice(0,10),DASHES={{George:'solid',Raju:'dash',Duncan:'dot'}};
 const keys=Object.keys(groups).sort((p,q)=>{{const r=k=>{{const [a,md,m]=k.split('|');
  return [['George','Raju','Duncan'].indexOf(a),md==='buggy'?1:0,m]}};const x=r(p),y=r(q);
  return x[0]-y[0]||x[1]-y[1]||(x[2]<y[2]?-1:x[2]>y[2]?1:0)}});
 keys.forEach(k=>{{const [ath,mode,m]=k.split('|'),g=groups[k],n=g.length,who=ath+(mode==='buggy'?' 🛒':'');
  const xs=g.map(p=>(Date.parse(p.date)-T0)/YR),ys=g.map(p=>p.chg);
  if(n<2){{eq.push([who,m,'—','—',n]);return}}
  const mx=xs.reduce((s,v)=>s+v,0)/n,my=ys.reduce((s,v)=>s+v,0)/n;let sxx=0,sxy=0,syy=0;
  for(let i=0;i<n;i++){{const dx=xs[i]-mx,dy=ys[i]-my;sxx+=dx*dx;sxy+=dx*dy;syy+=dy*dy}}
  if(sxx===0){{eq.push([who,m,'—','—',n]);return}}
  const b=sxy/sxx,c=my-b*mx,r2=syy?sxy*sxy/(sxx*syy):0,bs=f2(Math.abs(b));
  const txt='change = '+(c<0&&f2(-c)!=='0.00'?'−':'')+f2(Math.abs(c))+'% '+(b<0&&bs!=='0.00'?'−':'+')+' '+bs+'% × x';
  const x0=Math.min(...xs),x1=Math.max(...xs);
  traces.push({{type:'scatter',mode:'lines',name:'fit · '+who+' · '+m,x:[day(x0),day(x1)],y:[c+b*x0,c+b*x1],
   line:{{color:SCOL[m],width:mode==='buggy'?1.5:2,dash:DASHES[ath]}},opacity:mode==='buggy'?0.7:1,
   hovertemplate:'<b>'+who+' · '+m+'</b><br>'+txt+'<br>R² = '+f2(r2)+'<extra></extra>'}});
  eq.push([who,m,txt.replace(' x',' <i>x</i>'),f2(r2),n])}});
 const el=document.getElementById('scatter');
 Plotly.react(el,traces,{{template:D.template,autosize:true,height:460,margin:{{t:20,b:40,l:50,r:10}},
  yaxis:{{title:{{text:'target change vs current (%) · − faster, + slower'}},ticksuffix:'%',tickformat:'+.2~f',
   zeroline:true,zerolinecolor:'#555',zerolinewidth:1.5}},legend:{{font:{{size:11}}}}}},
  {{responsive:true,displayModeBar:true}});
 document.getElementById('fits').innerHTML=eq.length?'<div class="wrap"><table class="fits"><tr><th>Runner</th><th>Method</th>'
  +'<th style="text-align:left">Line of best fit</th><th>R²</th><th>Points</th></tr>'
  +eq.map(([w,m,t,r,n])=>'<tr><td>'+w+'</td><td><span style="color:'+SCOL[m]+'">■</span> '+m+'</td><td style="text-align:left">'
   +t+'</td><td>'+r+'</td><td>'+n+'</td></tr>').join('')+'</table></div><p class="muted">'
  +'<i>x</i> = years since 1 Jan '+D.scatterOrigin+'. The slope is how much the change shifts per year (negative: the proposal’s target gets faster relative to today’s over time); R² is the share '
  +'of the spread the line explains (0 = none, 1 = all). On the chart, colour is the method and line style the runner '
  +'(solid George, dashed Raju, dotted Duncan); thinner, paler lines are buggy. A group with fewer than two points, or '
  +'all on one day, has no line. The value at <i>x</i> = 0 is the line carried back to 1 Jan '+D.scatterOrigin+': for a group whose '
  +'points start later (the buggy ones start in 2025) it lies outside the data; read the slope, not the start.</p>':'<p class="muted">Not enough points for a line of best fit.</p>'}}
document.querySelectorAll('#scatterctl input').forEach(i=>i.onchange=scatterDraw);scatterDraw();
const spm=document.getElementById('spm');M.forEach(m=>opt(spm,m,D.methods[m]));
const esc=t=>String(t).replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]);
function calc(){{const on=k=>[...document.querySelectorAll('#calcctl input[data-k="'+k+'"]:checked')].map(i=>i.value);
 const a=on('ath'),md=on('mode'),me=on('meth');
 const rows=D.calc.filter(r=>a.includes(r.ath)&&md.includes(r.mode)&&me.includes(r.meth));
 if(document.querySelector('#calcctl input[name="calcview"]:checked').value==='wide'){{
  const ms=M.filter(m=>me.includes(m)),g=new Map();
  rows.forEach(r=>{{const k=r.date+'|'+r.parkrun+'|'+r.ath;if(!g.has(k))g.set(k,{{r,by:{{}}}});g.get(k).by[r.meth]=r}});
  document.getElementById('calccount').textContent=g.size+' rows';
  document.getElementById('calc').innerHTML='<table><tr><th>Date</th><th>parkrun</th><th>Runner</th><th>Time</th>'
   +ms.map(m=>'<th>'+m+' target</th><th>'+m+' vs target</th>').join('')+'</tr>'
   +[...g.values()].map(({{r,by}})=>'<tr><td>'+r.day+'</td><td style="text-align:left">'+esc(r.parkrun)+'</td><td style="text-align:left">'
    +r.ath+(r.mode==='buggy'?' 🛒':'')+'</td><td>'+r.time+'</td>'
    +ms.map(m=>by[m]?'<td>'+by[m].target+'</td><td>'+by[m].pct+'</td>':'<td></td><td></td>').join('')+'</tr>').join('')+'</table>';
  return}}
 document.getElementById('calccount').textContent=rows.length+' rows';
 document.getElementById('calc').innerHTML='<table><tr><th>Date</th><th>parkrun</th><th>Runner</th><th>Method</th>'
  +'<th></th><th>Time</th><th>Target</th><th>vs target</th><th>Runs</th><th style="text-align:left">How the target was worked out</th></tr>'
  +rows.map(r=>'<tr><td>'+r.day+'</td><td style="text-align:left">'+esc(r.parkrun)+'</td><td style="text-align:left">'+r.ath
   +(r.mode==='buggy'?' 🛒':'')+'</td><td>'+r.meth+'</td><td>'+r.place+'</td><td>'+r.time+'</td><td>'+r.target
   +'</td><td>'+r.pct+'</td><td>'+r.n+'</td><td class="how">'+esc(r.how)+'</td></tr>').join('')+'</table>';}}
document.querySelectorAll('#calcctl input').forEach(i=>i.onchange=calc);calc();
// y arrives as plotly's base64 typed array; decode it so it can be sliced to the years chosen.
const dec=o=>o&&o.bdata?Array.from(new Float64Array(Uint8Array.from(atob(o.bdata),c=>c.charCodeAt(0)).buffer)):o;
// A copy of fig cut to the master year range; a null x (a lollipop stem's break) is kept.
function byYears(fig){{const [a,b]=YRS(),f=structuredClone(fig);
 f.data.forEach(t=>{{const keep=t.x.map(x=>{{if(x===null)return true;const y=+String(x).slice(0,4);return y>=a&&y<=b}}),k=(v,i)=>keep[i];
  t.y=dec(t.y).filter(k);t.x=t.x.filter(k);if(t.customdata)t.customdata=t.customdata.filter(k)}});return f}}
function trendDraw(){{const on=k=>[...document.querySelectorAll('#trendctl input[data-k="'+k+'"]:checked')].map(i=>i.value);
 const fk=document.querySelector('#trendfacet [aria-pressed="true"]').dataset.f,[a,md]=fk.split('|'),me=on('meth'),rn=on('runs').length>0,f=byYears(D.trend);
 const mi=M.map((m,i)=>[m,i]).filter(([m])=>me.includes(m));
 f.data.forEach(t=>{{t.visible=t.meta.ath===a&&t.meta.mode===md&&(t.meta.meth==='runs'?rn:me.includes(t.meta.meth));
  if(t.meta.meth==='runs')t.hovertext=t.customdata.map(c=>esc(c[0])+'<br>parkrun time <b>'+c[1]+'</b>'+mi.map(([m,i])=>'<br>'+c[2+i]).join(''))}});
 Object.assign(f.layout.yaxis,f.layout.meta[fk]);
 draw(document.getElementById('trend'),f,{{displayModeBar:true}})}}
document.querySelectorAll('#trendctl input').forEach(i=>i.onchange=trendDraw);
document.querySelectorAll('#trendfacet button').forEach(b=>b.onclick=()=>{{
 document.querySelectorAll('#trendfacet button').forEach(x=>x.setAttribute('aria-pressed',x===b));trendDraw()}});trendDraw();
spm.onchange=()=>draw(document.getElementById('spread'),byYears(D.spreads[spm.value]),{{displayModeBar:true}});spm.onchange();
const lolR=[...document.querySelectorAll('#lolctl input[name="lolm"]')],lolEl=document.getElementById('lolli');
const lolDraw=()=>{{const r=lolR.find(i=>i.checked);if(r)draw(lolEl,byYears(D.lollis[r.value]),{{displayModeBar:true}})}};
lolR.forEach(i=>i.onchange=lolDraw);lolDraw();
yfrom.onchange=yto.onchange=()=>{{scatterDraw();trendDraw();if(!document.getElementById('spread').hidden)spm.onchange();if(!lolEl.hidden)lolDraw()}};
// The master filter: section method boxes follow it (and hide what it leaves out),
// the summary rows and spread options too, then every section redraws.
function applyMaster(){{const ms=MSEL();
 document.querySelectorAll('input[data-k="meth"]').forEach(i=>{{const on=ms.includes(i.value);i.checked=on;i.parentElement.hidden=!on}});
 document.querySelectorAll('.card[data-m]').forEach(c=>c.hidden=!ms.includes(c.dataset.m));
 document.querySelectorAll('#summ tr').forEach((tr,i)=>{{if(i)tr.hidden=!ms.includes(tr.cells[0].textContent.trim())}});
 [...spm.options].forEach(o=>o.hidden=!ms.includes(o.value));
 const spEl=document.getElementById('spread');
 if(ms.length){{if(!ms.includes(spm.value))spm.value=ms[0];spEl.hidden=false;spm.onchange()}}else spEl.hidden=true;
 lolR.forEach(i=>i.parentElement.hidden=!ms.includes(i.value));
 if(ms.length){{const cur=lolR.find(i=>i.checked);if(!cur||!ms.includes(cur.value))lolR.find(i=>ms.includes(i.value)).checked=true;
  lolEl.hidden=false;lolDraw()}}else lolEl.hidden=true;
 fill();scatterDraw();trendDraw();calc()}}
document.querySelectorAll('#master input').forEach(i=>i.onchange=applyMaster);
</script></body></html>"""


def main() -> None:
    self_check()
    runs, series, parts, app, handicap = load(resolve_db())
    hc = {m: method_handicap(m, handicap, runs) for m in METHODS}
    tg = {m: targets(parts, series, hc[m], r, FLOOR.get(m, 0)) for m, r in RULES.items()}
    h2h = {m: rank(t) for m, t in tg.items()}
    check_app(h2h["M5"], app)
    data_to = _day(runs["run_date"].max())
    print(f"data to {data_to}; M5 reproduces v_head_to_head: {len(app)} rows, "
          f"{app.groupby(['event_id', 'run_date']).ngroups} head-to-heads")
    occ = {m: _occ(h) for m, h in h2h.items()}
    vs = {m: verdicts(occ["M0"], occ[m]) for m in METHODS if m != "M0"}
    summ = summary_table(occ, vs)
    print(summ.to_string(index=False))

    keys = sorted(set().union(*occ.values()), key=lambda k: k[1], reverse=True)
    occ_index, panels = [], {}
    for k in keys:
        sid = f"{k[0]}|{k[1]:%Y-%m-%d}"
        any_g = next(o[k] for o in occ.values() if k in o)
        v = {m: vs[m][k] for m in vs}
        occ_index.append({
            "key": sid, "year": int(k[1].year), "cls": (occ["M0"].get(k, any_g))["classification"].iloc[0],
            "changed": any(x not in ("Unchanged", "Margin only") for x in v.values()), "v": v,
            "label": f"{k[1]:%d %b %Y} · {any_g['short_name'].iloc[0]} · "
                     f"{(occ['M0'].get(k, any_g))['classification'].iloc[0]}"})
        panels[sid] = occasion_panels(occ, k)
    start = app["run_date"].min()              # the first head-to-head
    frames = {m: spread_frame(runs, series, m, start) for m in METHODS}
    spreads = {m: fig_json(spread_fig(f), lock=False) for m, f in frames.items()}
    lolf = {m: lolli_frame(runs, series, hc[m], m, start) for m in METHODS}
    trend = fig_json(trend_fig(trend_lines(frames, runs, series, hc), runs, lolf), lock=False)
    # The lollipops run the head-to-head targets over every run: on head-to-head runs they must agree.
    k = ["event_id", "run_date", "athlete_id"]
    chk = h2h["M0"].merge(lolf["M0"], on=k, suffixes=("", "_l"))
    assert len(chk) == len(h2h["M0"]) and (chk["pct_diff"] == chk["pct"]).all()
    lollis = {m: fig_json(lolli_fig(f), lock=False) for m, f in lolf.items()}

    OUTPUT.parent.mkdir(exist_ok=True)
    SUMMARY.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(page(summ, occ_index, panels, scatter_rows(tg), spreads, trend, calc_rows(h2h), data_to,
                          list(range(start.year, runs["run_date"].max().year + 1)), lollis))
    summ.to_csv(SUMMARY, index=False)
    print(f"wrote {OUTPUT} ({OUTPUT.stat().st_size / 1e6:.1f} MB) and {SUMMARY}")


if __name__ == "__main__":
    main()
