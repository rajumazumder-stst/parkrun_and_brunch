"""The M5 head-to-head target: the SQL fragments against the Python rule.

The pipeline computes the target in DuckDB (pair_mid_sql over latest_runs_sql)
and the app highlights the runs behind it in pandas (parkrun_core.pair_ranks).
Two copies of one rule, so this asserts they agree, run against an in-memory
DuckDB like the calendar's parity check.
"""

from __future__ import annotations

import math

import duckdb
import pytest

import parkrun_pipeline as pp
from parkrun_core import TARGET_RUNS, pair_ranks


@pytest.mark.parametrize("n,expected", [(1, (0, 0)), (2, (0, 1)), (3, (1, 2)),
                                        (4, (1, 3)), (13, (1, 3))])
def test_pair_ranks_fallbacks(n, expected):
    """2nd/4th-best; 3 runs 2nd/3rd; 2 best/2nd; 1 that run."""
    assert pair_ranks(n) == expected


@pytest.mark.parametrize("n", range(1, 16))
def test_sql_target_matches_pair_ranks(n):
    # Times deliberately not in date order, so sorting is exercised.
    times = [1300 + (k * 37) % 101 for k in range(n)]
    con = duckdb.connect()
    con.execute("CREATE TABLE r (d INTEGER, t DOUBLE)")
    con.executemany("INSERT INTO r VALUES (?, ?)", list(enumerate(times)))
    got = con.execute(
        f"SELECT {pp.pair_mid_sql('l')} FROM "
        f"(SELECT {pp.latest_runs_sql('t', 'd')} AS l FROM r)"
    ).fetchone()[0]
    kept = sorted(times[-TARGET_RUNS:])          # the latest 13, by date
    a, b = pair_ranks(len(kept))
    assert got == math.floor((kept[a] + kept[b]) / 2 + 0.5)    # nearest, a half up


def test_half_second_rounds_up():
    con = duckdb.connect()
    got = con.execute(f"SELECT {pp.pair_mid_sql('[1276, 1277, 1279, 1280]')}").fetchone()[0]
    assert got == 1279        # midpoint of 1277 and 1280 is 1278.5


def test_no_runs_gives_null_not_zero():
    con = duckdb.connect()
    con.execute("CREATE TABLE r (d INTEGER, t DOUBLE)")
    l, target = con.execute(
        f"SELECT l, {pp.pair_mid_sql('l')} FROM "
        f"(SELECT {pp.latest_runs_sql('t', 'd')} AS l FROM r)"
    ).fetchone()
    assert l is None and target is None


def test_left_join_with_no_match_is_an_empty_window():
    """A LEFT JOIN with no matching run gives one all-NULL row; that must read
    as no runs (NULL list), not as one run with no time — the bug that drew an
    empty Raju 🛒 line on tab 4 (23 Dec 2026)."""
    con = duckdb.connect()
    con.execute("CREATE TABLE g (k INTEGER); INSERT INTO g VALUES (1)")
    con.execute("CREATE TABLE r (k INTEGER, d INTEGER, t DOUBLE)")
    l = con.execute(
        f"SELECT {pp.latest_runs_sql('r.t', 'r.d')} FROM g LEFT JOIN r USING (k) GROUP BY g.k"
    ).fetchone()[0]
    assert l is None


def test_same_day_double_keeps_the_slower_at_the_cut():
    """The adhoc rule sorts by date then time and takes the last 13, so when
    the cut splits a same-day double, the faster of the two is dropped."""
    con = duckdb.connect()
    con.execute("CREATE TABLE r (d INTEGER, t DOUBLE)")
    rows = [(0, 1000.0), (0, 1500.0)] + [(d, 1400.0) for d in range(1, 13)]
    con.executemany("INSERT INTO r VALUES (?, ?)", rows)
    l = con.execute(f"SELECT {pp.latest_runs_sql('t', 'd')} FROM r").fetchone()[0]
    assert len(l) == TARGET_RUNS and 1000.0 not in l and 1500.0 in l


@pytest.mark.parametrize("x, expect", [
    (1505.0, 1505), (1505.175, 1505), (1505.4999, 1505), (1505.5, 1506),
    (1505.825, 1506), (1505.9999, 1506),
    (1075 * 1.12, 1204),            # 1204.0000000000002 in floating point
])
def test_round_target_nearest_half_up(x, expect):
    con = duckdb.connect()
    assert con.execute(f"SELECT {pp.round_target_sql('?::DOUBLE')}", [x]).fetchone()[0] == expect


def test_bridge_rounds_once_after_the_handicap():
    src = open(pp.__file__).read()
    assert 'pair_mid_sql("own_l", rounded=False)' in src
    assert 'pair_mid_sql("oth_l", rounded=False)' in src
    assert "END, 6) + 0.5) AS target_seconds" in src
