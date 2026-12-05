"""Every figure the 2026 Unwrapped video shows, computed from the parkrun
snapshot and written as `project/stats.js` (`window.STATS = {...};`).

    python adhoc/unwrapped_2026/scripts/stats.py [--db PATH] [--through YYYY-MM-DD]

Defaults to the committed deploy snapshot (not `resolve_db()`, which would pick
the live local DB): the video's data is then pinned in git. Read-only. Refuses
to write if a joke line on a card would no longer be true (`self_check`).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import duckdb

TOPIC = Path(__file__).resolve().parents[1]
REPO = TOPIC.parents[1]
sys.path.insert(0, str(REPO))
from milestone_config import UNIQUE_MILESTONES  # noqa: E402
from milestones import milestone_summary  # noqa: E402
from parkrun_ui import ATHLETE_COLORS, flag, fmt_time  # noqa: E402

SNAPSHOT = REPO / "data" / "parkrun_snapshot.duckdb"
OUT = TOPIC / "project" / "stats.js"
ORDER = list(ATHLETE_COLORS)  # George, Raju, Duncan
SHORT = {"Holywell King George V Playing Fields": "Holywell",
         "Lordship Recreation Ground": "Lordship Rec"}
DAY_LABEL = {(1, 1): "New Year's Day", (10, 31): "Halloween", (12, 25): "Christmas Day"}


def _place(name: str, **extra) -> dict:
    return {"name": name, "short": SHORT.get(name, name), **extra}


def _day_label(d: dt.date) -> str:
    return DAY_LABEL.get((d.month, d.day), f"{d.day} {d:%b}")


def build_stats(db_path: str, through: dt.date = dt.date(2026, 12, 5)) -> dict:
    year = through.year
    con = duckdb.connect(db_path, read_only=True)
    span = {"y0": dt.date(year, 1, 1), "y1": through}
    q = lambda sql: con.execute(sql, {k: v for k, v in span.items() if f"${k}" in sql}).df()  # noqa: E731

    runs = q("""
        select a.athlete_name who, r.run_date, r.event_id, r.time_seconds, r.pb_flag,
               e.short_name, c.country_name, coalesce(m.is_buggy, false) bug
        from parkrun.results r join parkrun.athletes a using (athlete_id)
        join parkrun.events e using (event_id)
        left join parkrun.country_lookup c using (country_code)
        left join parkrun.run_modes m using (athlete_id, run_date, event_id)
        where r.run_date <= $y1""")
    yr = runs[runs.run_date.dt.date >= dt.date(year, 1, 1)]
    h2h = q("select * from parkrun.v_head_to_head where run_date between $y0 and $y1")
    together = q("""select o.run_date, e.short_name from parkrun.v_overlap o
                    join parkrun.events e using (event_id)
                    where n_athletes = 3 and run_date between $y0 and $y1 order by run_date""")

    first_visit = runs.sort_values("run_date").drop_duplicates(["who", "event_id"])
    runners = {}
    for who in ORDER:
        mine = yr[yr.who == who]
        new = first_visit[(first_visit.who == who) & (first_visit.run_date.dt.date >= dt.date(year, 1, 1))]
        top = mine.short_name.value_counts()
        runners[who] = {
            "runs": len(mine),
            "new": len(new),
            "new_flags": [flag(c) for c in dict.fromkeys(new.country_name) if c != "United Kingdom"],
            "best": fmt_time(mine.time_seconds.min()),
            "pbs": int((mine.pb_flag == "PB").sum()),
            "buggy": int(mine.bug.sum()),
            "most_visited": _place(top.index[0], n=int(top.iloc[0])),
        }

    pushed = yr[yr.bug]
    fastest = pushed.loc[pushed.time_seconds.idxmin()]
    worst = h2h[h2h.is_buggy].sort_values("pct_diff").iloc[-1]
    worst_time = yr[(yr.who == worst.athlete_name) & (yr.run_date == worst.run_date)
                    & (yr.event_id == worst.event_id)].time_seconds.iloc[0]

    winners = h2h[h2h.place_rank == 1]
    wins = lambda df: {w: int((df.athlete_name == w).sum()) for w in ORDER}  # noqa: E731
    rivalries = []
    for cls, df in h2h.groupby("classification"):
        names = cls.split(" vs ")
        if len(names) != 2:
            continue
        w = wins(df[df.place_rank == 1])
        a, b = sorted(names, key=lambda n: (-w[n], ORDER.index(n)))
        rivalries.append({"a": a, "b": b, "a_wins": w[a], "b_wins": w[b],
                          "contests": df[["run_date", "event_id"]].drop_duplicates().shape[0]})
    rivalries.sort(key=lambda r: -r["contests"])
    best = h2h.sort_values("pct_diff").iloc[0]

    milestones = []
    for kind, frame in (("runs", runs), ("parkruns", first_visit)):
        for who in ORDER:
            dates = [d.date() for d in frame[frame.who == who].run_date]
            for m in milestone_summary(dates, today=through, ladder=UNIQUE_MILESTONES).reached:
                if m.date.year == year:
                    milestones.append({"who": who, "kind": kind, "n": m.n, "date": str(m.date)})
    milestones.sort(key=lambda m: (m["kind"] != "runs", ORDER.index(m["who"])))

    def stop(row):
        d = row.run_date.date()
        return _place(row.short_name, date=str(d), label=_day_label(d))

    return {
        "year": year,
        "data_to": str(runs.run_date.max().date()),
        "data_to_label": f"{through.day} {through:%b %Y}",
        "order": ORDER,
        "colors": dict(ATHLETE_COLORS),
        "together": {
            "runs": len(yr),
            "courses": int(yr.event_id.nunique()),
            "countries": int(yr.country_name.nunique()),
            "km": len(yr) * 5,
            "hours": round(yr.time_seconds.sum() / 3600),
        },
        "runners": runners,
        "buggy": {
            "total": len(pushed),
            "fastest": _place(fastest.short_name, who=fastest.who, time=fmt_time(fastest.time_seconds)),
            "worst": _place(worst.short_name, who=worst.athlete_name, time=fmt_time(worst_time),
                            date=str(worst.run_date.date()), pct=float(worst.pct_diff)),
        },
        "h2h": {
            "contests": h2h[["run_date", "event_id"]].drop_duplicates().shape[0],
            "wins": wins(winners),
            "three_way": wins(winners[winners.classification.str.count(" vs ") == 2]),
            "rivalries": rivalries,
            "run_of_year": _place(best.short_name, who=best.athlete_name, date=str(best.run_date.date()),
                                  pct_faster=round(-float(best.pct_diff), 1)),
        },
        "all_three": {"n": len(together), "first": stop(together.iloc[0]), "last": stop(together.iloc[-1])},
        "milestones": milestones,
    }


def self_check(stats: dict) -> None:
    """The card copy's premises. Any failure means a joke line is now false."""
    h = stats["h2h"]
    assert sum(h["wins"].values()) == h["contests"], \
        "wins do not sum to contests: a dead heat happened, card 7 needs a look"
    assert stats["runners"]["George"]["most_visited"]["name"] == "Osterley", \
        "George's most-visited parkrun is no longer Osterley (card 4 gag)"
    secs = lambda t: sum(int(x) * 60 ** i for i, x in enumerate(reversed(t.split(":"))))  # noqa: E731
    slowest = max(stats["runners"], key=lambda n: secs(stats["runners"][n]["best"]))
    top = max(h["wins"], key=h["wins"].get)
    assert top == slowest, \
        f"top winner {top} is not the slowest runner {slowest} (card 7 gag)"
    w = stats["buggy"]["worst"]
    assert (w["who"], w["short"]) == ("George", "Holywell"), \
        "worst buggy run is no longer George's at Holywell (card 6 gag)"
    assert dt.date.fromisoformat(stats["data_to"]).strftime("%-d %b %Y") == stats["data_to_label"], \
        "data_to: latest run date differs from the date printed on card 10"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=str(SNAPSHOT))
    ap.add_argument("--through", type=dt.date.fromisoformat, default=dt.date(2026, 12, 5))
    args = ap.parse_args()
    stats = build_stats(args.db, args.through)
    try:
        self_check(stats)
    except AssertionError as e:
        sys.exit(f"refusing to write {OUT}: {e}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(f"window.STATS = {json.dumps(stats, ensure_ascii=False, indent=1)};\n")
    print(OUT)


if __name__ == "__main__":
    main()
