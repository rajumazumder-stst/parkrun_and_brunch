"""Refreshing from athlete pages saved in a browser (PARKRUN_SAVED_PAGES)."""

from __future__ import annotations

import os
import time

import pytest

import parkrun_pipeline as pp

PAGE = """<h2>Some RUNNER (A{id})</h2><table><tr><th>x</th></tr></table>
<table><tr><th>Event</th><th>Run Date</th><th>Time</th></tr>
<tr><td>{event}</td><td>01/01/2027</td><td>25:54</td></tr></table>"""


def save(folder, name, athlete_id=5672, event="Pymmes", hours_old=0):
    page = folder / name
    page.write_text(PAGE.format(id=athlete_id, event=event), encoding="utf-8")
    when = time.time() - hours_old * 3600
    os.utime(page, (when, when))


@pytest.fixture(autouse=True)
def saved_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("PARKRUN_SAVED_PAGES", str(tmp_path))
    monkeypatch.setattr(pp, "get_with_retry",
                        lambda *a, **k: pytest.fail("fetched despite saved pages"))


def test_newest_saved_page_is_read_without_fetching(tmp_path):
    save(tmp_path, "results 5672.html", event="Old", hours_old=2)
    save(tmp_path, "results 5672 (1).html", event="Pymmes")
    df = pp.scrape_athlete(5672)
    assert df["athlete_id"].tolist() == [5672]
    assert df["event"].tolist() == ["Pymmes"]


def test_missing_page_stops(tmp_path):
    with pytest.raises(FileNotFoundError):
        pp.scrape_athlete(5672)


def test_old_page_stops(tmp_path):
    save(tmp_path, "results 5672.html", hours_old=25)
    with pytest.raises(ValueError, match="save it again"):
        pp.scrape_athlete(5672)


def test_another_runners_page_stops(tmp_path):
    save(tmp_path, "results 5672.html", athlete_id=5462426)
    with pytest.raises(ValueError, match="not athlete 5672"):
        pp.scrape_athlete(5672)
