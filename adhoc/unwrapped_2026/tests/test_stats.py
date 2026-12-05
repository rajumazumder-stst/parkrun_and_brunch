"""Every number the 2026 Unwrapped video shows, pinned to the snapshot the
video was made from (commit 981a3ca, data to 5 Dec 2026)."""
from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path

import pytest

TOPIC = Path(__file__).resolve().parents[1]
REPO = TOPIC.parents[1]
sys.path.insert(0, str(TOPIC / "scripts"))
from stats import build_stats, self_check  # noqa: E402

PINNED = "981a3ca"


@pytest.fixture(scope="module")
def stats(tmp_path_factory):
    snap = tmp_path_factory.mktemp("snap") / "snap.duckdb"
    blob = subprocess.run(["git", "-C", str(REPO), "show", f"{PINNED}:data/parkrun_snapshot.duckdb"],
                          capture_output=True)
    if blob.returncode:
        pytest.skip(f"commit {PINNED} not available")
    snap.write_bytes(blob.stdout)
    return build_stats(str(snap))


def _places(obj):
    if isinstance(obj, dict):
        if "short" in obj:
            yield obj
        for v in obj.values():
            yield from _places(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _places(v)


def test_together(stats):
    assert stats["together"] == {"runs": 132, "courses": 58, "countries": 5, "km": 660, "hours": 65}


def test_runners(stats):
    r = stats["runners"]
    assert {n: r[n]["runs"] for n in r} == {"George": 47, "Raju": 35, "Duncan": 50}
    assert {n: r[n]["new"] for n in r} == {"George": 8, "Raju": 17, "Duncan": 31}
    assert {n: r[n]["best"] for n in r} == {"George": "20:25", "Raju": "38:53", "Duncan": "21:17"}
    assert {n: r[n]["pbs"] for n in r} == {"George": 13, "Raju": 2, "Duncan": 4}
    assert set(r["Duncan"]["new_flags"]) == {"🇮🇹", "🇨🇦"}
    assert set(r["Raju"]["new_flags"]) == {"🇩🇰", "🇮🇪"}
    assert r["George"]["new_flags"] == []
    assert r["George"]["most_visited"] == {"name": "Osterley", "short": "Osterley", "n": 9}


def test_buggy(stats):
    b = stats["buggy"]
    assert b["total"] == 30
    assert stats["runners"]["George"]["buggy"] == 17 and stats["runners"]["Duncan"]["buggy"] == 13
    assert (b["fastest"]["who"], b["fastest"]["time"], b["fastest"]["short"]) == ("George", "23:12", "Brooklands")
    assert (b["worst"]["who"], b["worst"]["time"], b["worst"]["short"], b["worst"]["date"]) == (
        "George", "54:20", "Holywell", "2026-04-18")


def test_h2h(stats):
    h = stats["h2h"]
    assert h["contests"] == 29 and h["wins"] == {"George": 5, "Raju": 15, "Duncan": 9}
    assert h["three_way"] == {"George": 2, "Raju": 4, "Duncan": 2}
    assert [(x["a"], x["b"], x["a_wins"], x["b_wins"]) for x in h["rivalries"]] == [
        ("Raju", "Duncan", 5, 5), ("Raju", "George", 6, 3), ("Duncan", "George", 2, 0)]
    roy = h["run_of_year"]
    assert (roy["who"], roy["short"], roy["pct_faster"]) == ("Duncan", "Holywell", 8.6)


def test_all_three(stats):
    a = stats["all_three"]
    assert a["n"] == 8
    assert (a["first"]["short"], a["first"]["label"]) == ("Gunnersbury", "New Year's Day")
    assert (a["last"]["short"], a["last"]["label"]) == ("Holywell", "Halloween")


def test_milestones(stats):
    assert [(m["who"], m["kind"], m["n"]) for m in stats["milestones"]] == [
        ("George", "runs", 350), ("Raju", "runs", 300), ("Duncan", "runs", 150), ("Duncan", "parkruns", 150)]


def test_short_names(stats):
    # every place a card shows fits on one line at the card's type size
    assert all(len(p["short"]) <= 20 for p in _places(stats))


def test_self_checks_refuse(stats):
    self_check(stats)
    bad = copy.deepcopy(stats)
    bad["runners"]["George"]["most_visited"]["name"] = "Bushy Park"
    with pytest.raises(AssertionError, match="Osterley"):
        self_check(bad)
    bad = copy.deepcopy(stats)
    bad["h2h"]["wins"]["Raju"] += 1
    with pytest.raises(AssertionError, match="dead heat"):
        self_check(bad)


def test_self_check_refuses_when_top_winner_is_not_slowest(stats):
    bad = copy.deepcopy(stats)
    bad["h2h"]["wins"].update({"Raju": 5, "George": 15})
    with pytest.raises(AssertionError, match="slowest"):
        self_check(bad)


def test_parkrun_is_never_uppercased_on_screen():
    # Brand rule: "parkrun" is always lowercase, so no CSS may uppercase card text.
    html = (TOPIC / "project" / "index.html").read_text()
    assert "uppercase" not in html
