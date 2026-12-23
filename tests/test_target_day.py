"""The parkrun-day cycle behind "Target for {date}", the ⌛ marker and the
change line (parkrun_core.target_day, parkrun_ui.leaving_runs / target_change)."""
from datetime import date, timedelta

import duckdb
import pandas as pd
import pytest

import parkrun_pipeline as pp
from parkrun_core import is_parkrun_day, next_parkrun_day, target_day
from parkrun_ui import leaving_runs, target_change

D = date


@pytest.mark.parametrize("latest_run, today, expect", [
    (D(2026, 12, 19), D(2026, 12, 23), D(2026, 12, 25)),  # Wed after a Saturday
    (D(2026, 12, 26), D(2026, 12, 26), D(2027, 1, 1)),    # Boxing Day Saturday
    (D(2027, 1, 1), D(2027, 1, 1), D(2027, 1, 2)),        # ran New Year's Day
    (D(2027, 1, 2), D(2027, 1, 2), D(2027, 1, 9)),
    (D(2026, 12, 19), D(2026, 12, 26), D(2027, 1, 1)),    # skipped a Saturday
    (D(2026, 6, 5), D(2026, 6, 5), D(2026, 6, 6)),        # a one-off counts once run
])
def test_target_day_roll(latest_run, today, expect):
    assert target_day(latest_run, today) == expect


def test_sql_twin_agrees_every_day_of_a_leap_year_and_more():
    con = duckdb.connect()
    for k in range(800):   # spans leap-year Feb 2028
        today = D(2027, 11, 1) + timedelta(k)
        for lag in (0, 3, 9):
            run = today - timedelta(lag)
            got = con.execute("WITH p AS (SELECT ?::DATE AS r, ?::DATE AS t) SELECT "
                              + pp.target_day_sql("r", "t") + " FROM p",
                              [run, today]).fetchone()[0]
            assert got == target_day(run, today), (run, today)
        assert con.execute("WITH p AS (SELECT ?::DATE AS t) SELECT "
                           + pp.is_parkrun_day_sql("t") + " FROM p",
                           [today]).fetchone()[0] == is_parkrun_day(today)


def test_next_parkrun_day_leap_year():
    assert next_parkrun_day(D(2028, 2, 26)) == D(2028, 3, 4)
    assert next_parkrun_day(D(2028, 12, 23)) == D(2028, 12, 25)   # Monday
    assert next_parkrun_day(D(2028, 12, 30)) == D(2029, 1, 1)


def _dates(first, n, step=7):
    return [first - timedelta(step * i) for i in range(n)]   # newest first


def test_leaving_runs_full_set_marks_oldest_as_pushed():
    runs = _dates(D(2026, 12, 19), 13)
    assert leaving_runs(runs, D(2026, 12, 25)) == {12: "pushed"}


def test_leaving_runs_ages_out_takes_precedence():
    tday = D(2026, 12, 25)                     # next parkrun day: Sat 26 Dec
    old = D(2026, 12, 26) - timedelta(183)
    runs = [D(2026, 12, 19), D(2026, 12, 12), old]
    assert leaving_runs(runs, tday) == {2: "ages"}
    # exactly 182 days before the next parkrun day is still in its window
    assert leaving_runs([D(2026, 12, 26) - timedelta(182)], tday) == {}


def test_leaving_runs_around_new_year():
    # target day 1 Jan, next is Sat 2 Jan: the window there starts 4 Jul.
    runs = [D(2026, 12, 26), D(2026, 7, 4), D(2026, 7, 3)]
    assert leaving_runs(runs, D(2027, 1, 1)) == {2: "ages"}


def test_leaving_runs_partial_set_marks_nothing():
    assert leaving_runs(_dates(D(2026, 12, 19), 12), D(2026, 12, 25)) == {}


def _series(rows):
    return pd.DataFrame(rows, columns=["run_date", "target_seconds"])


def test_change_line_never_changed_is_none():
    s = _series([(D(2026, 12, 5), 1200), (D(2026, 12, 12), 1200), (D(2026, 12, 19), 1200)])
    assert target_change(s, D(2026, 12, 19)) is None


def test_change_line_weeks_ago():
    s = _series([(D(2026, 11, 28), 1210), (D(2026, 12, 5), 1200.5),
                 (D(2026, 12, 12), 1200.5), (D(2026, 12, 19), 1200.5),
                 (D(2026, 12, 25), 1200.5)])
    runs = [D(2026, 11, 21), D(2026, 11, 28), D(2026, 12, 12)]
    assert target_change(s, D(2026, 12, 25), runs) == "▲ 9.5s faster than 2 runs/4 weeks prior"
    s2 = _series([(D(2026, 12, 19), 1200), (D(2026, 12, 25), 1290)])
    assert target_change(s2, D(2026, 12, 25), [D(2026, 12, 19)]) == "▼ 1:30 slower than 1 run/1 week prior"
    # an age-out alone moves a target with no new run
    assert target_change(s2, D(2026, 12, 25)) == "▼ 1:30 slower than 0 runs/1 week prior"


def test_change_line_after_a_gap_is_new():
    s = _series([(D(2026, 1, 3), 1300), (D(2026, 12, 12), 1250), (D(2026, 12, 19), 1250)])
    assert target_change(s, D(2026, 12, 25)) == "new 2 weeks prior"


def test_view_ends_at_target_day_with_holiday_rows():
    con = duckdb.connect()
    con.execute(f"CREATE SCHEMA {pp.SCHEMA}")
    pp.ensure_schema(con) if hasattr(pp, "ensure_schema") else None
    con.execute(f"INSERT INTO {pp.SCHEMA}.athletes (athlete_id, athlete_full_name, athlete_name) "
                "VALUES (1, 'A B', 'A')")
    for d in (D(2026, 12, 12), D(2026, 12, 19)):
        con.execute(f"INSERT INTO {pp.SCHEMA}.results (athlete_id, event_id, run_date, time, "
                    "time_seconds) VALUES (1, 1, ?, '20:00', 1200)", [d])
    pp.ensure_views(con)
    days = [r[0] for r in con.execute(
        f"SELECT run_date FROM {pp.SCHEMA}.v_saturday_targets ORDER BY 1").fetchall()]
    assert days[-1] == target_day(D(2026, 12, 19), D(2026, 12, 19)) == D(2026, 12, 25)


def test_fmt_target_shows_the_half_second():
    from parkrun_ui import fmt_target
    assert fmt_target(1277.5) == "21:17.5"
    assert fmt_target(1278) == "21:18"
    assert fmt_target(1530.48) == "25:30.5"      # a bridged target, nearest half
    assert fmt_target(1530.2) == "25:30"
    assert fmt_target(3599.9) == "1:00:00"
    assert fmt_target(float("nan")) == "—"
