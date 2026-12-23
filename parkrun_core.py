"""Facts every part of the project has to agree on.

**This module imports nothing but the standard library, and it must stay that
way.** That constraint is the whole reason it exists. `parkrun_pipeline.py`
owns most of these definitions naturally, but it imports `requests` and
`bs4` at module level, and the hosted app installs neither — so the app and
the estimator could not import the pipeline even to read one integer. Each
kept its own copy instead, and `TARGET_WINDOW_DAYS` ended up written out three
times, with a test that read the pipeline's *source text* to check they still
matched.

Anything here is something two or more of the pipeline, the app, the estimator
and the review script must not disagree about. Anything only one of them needs
belongs in that one.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parent
SNAPSHOT = REPO / "data" / "parkrun_snapshot.duckdb"
LOCAL_DB = Path.home() / ".config" / "parkrun" / "parkrun_local.duckdb"

SCHEMA = "parkrun"

# --- the cohort -------------------------------------------------------------
# Fixed. The mapping drives the per-athlete columns in v_overlap.
# In display order — George, Raju, Duncan (docs/STYLE.md): it also orders the
# names inside a head-to-head classification ("George vs Raju vs Duncan").
# parkrun_ui.ATHLETE_COLORS must list the same names in the same order.
ATHLETE_NAMES = {3087156: "george", 5672: "raju", 5462426: "duncan"}
ATHLETE_IDS = list(ATHLETE_NAMES)

# Athletes who ever push a buggy. Raju never does, so he has no buggy form to
# record and gets no buggy row at all — not an empty one. The analytics views
# stay symmetric (he falls out as all-nonbuggy on his own); this only narrows
# what the materialised current_targets grid stores, and who the estimator
# scores. Display capitalisation, because the estimator's report and the
# refresh notification both print these names.
BUGGY_ATHLETES = {3087156: "George", 5462426: "Duncan"}
BUGGY_ATHLETE_IDS = tuple(BUGGY_ATHLETES)

# --- the head-to-head target (M5, since 23 Dec 2026) --------------------------
# The midpoint of the 2nd and 4th-best of the latest TARGET_RUNS same-mode runs
# in the TARGET_LOOKBACK_DAYS before the race (adhoc/target_methods). The
# head-to-head, v_saturday_targets, current_targets and the app's "runs behind
# the target" popover all use these two numbers. They must agree: the popover
# exists to show *which runs made the target*, so a drift between them would
# list different runs from the ones the target was taken over — and it would
# look right.
TARGET_LOOKBACK_DAYS = 182
TARGET_RUNS = 13


# --- the parkrun-day cycle ----------------------------------------------------
# Targets are stated as "Target for {date}": the next parkrun day after the
# last parkrun date. A parkrun day is a Saturday, Christmas Day or New Year's
# Day — the only extra days predicted; a one-off (5 Jun, 3 Oct …) is never
# predicted, but once run it becomes the last parkrun date. The SQL twin is
# parkrun_pipeline.TARGET_DAY_SQL; tests assert they agree.
SPECIAL_DAYS = ((12, 25), (1, 1))


def is_parkrun_day(d) -> bool:
    return d.weekday() == 5 or (d.month, d.day) in SPECIAL_DAYS


def next_parkrun_day(d):
    """The first parkrun day strictly after date d."""
    from datetime import timedelta
    return next(d + timedelta(k) for k in range(1, 8) if is_parkrun_day(d + timedelta(k)))


def target_day(latest_run, today):
    """The day the current target is for: the next parkrun day after the later
    of the latest run and the last Saturday on or before `today`."""
    from datetime import timedelta
    last_sat = today - timedelta((today.weekday() - 5) % 7)
    return next_parkrun_day(max(latest_run, last_sat))


def pair_ranks(n: int) -> tuple[int, int]:
    """0-based ranks (fastest = 0) whose midpoint is the M5 target from n runs:
    2nd and 4th-best; 2nd and 3rd with 3; best and 2nd with 2; the run with 1.
    parkrun_pipeline.pair_mid_sql is the SQL twin (tests assert they agree)."""
    b = min(3, n - 1)
    return max(0, min(1, b - 1)), b

# --- the estimator's form window -----------------------------------------------
# The buggy estimator's form residual: log(time / median of the non-buggy runs
# in the 91 days before). It was the head-to-head window too until the switch to
# M5 on 23 Dec 2026, and is kept at 91 so the switch did not retrain the model.
TARGET_WINDOW_DAYS = 91

# --- label provenance -------------------------------------------------------
# Who said so, which is what `run_modes.source` means.
#   user  — you: the review sheet, a hand correction, a blanket assertion
#   model — buggy_estimator, on a run with no label
#   rule  — a deterministic rule, no judgement involved
LABEL_SOURCES = {"user", "model", "rule"}

# Only these train the estimator. A `rule` row states what a rule says must be
# true, not evidence about the run, and hundreds of them would swamp the
# evidence that exists. Rule rows are still used for *features*: a real run with
# a real time belongs in a form window and a course baseline whoever labelled
# it. It is only its label that carries no information.
TRAINING_SOURCES = ("user", "model")


# --- mainland Great Britain ------------------------------------------------
# The tab 5 planner and parkrun_travel must agree on which parkruns are
# candidates: the travel step routes only these, and the app lists only these
# when it has no drive times to go on.
class Box(NamedTuple):
    name: str
    lat_min: float
    lat_max: float
    lon_min: float
    lon_max: float

    def holds(self, lat: float, lon: float) -> bool:
        return (self.lat_min <= lat <= self.lat_max
                and self.lon_min <= lon <= self.lon_max)


# Everything parkrun files under the UK (country 97) that is NOT reachable from
# Great Britain by road. Country 97 is wider than it looks: it includes the
# Falklands, St Helena, the Cayman Islands and Gibraltar as well as Northern
# Ireland and the Crown Dependencies. Road-bridged islands — Anglesey, Skye,
# Hayling — are mainland here and must stay outside every box; the tests pin
# the awkward neighbours (Lymington beside the Isle of Wight, Dunoon beside
# Bute, Oban and Crinan beside Mull and Jura, Skye beside the Hebrides).
#
# Boxes rather than a routing flag because the OSRM demo server rejects
# `exclude=ferry`, and ORS's matrix endpoint cannot avoid ferries either: both
# happily return a drive to Belfast with the crossing folded into the time.
UK_COUNTRY_CODE = 97
GB_EXTENT = Box("Great Britain", 49.85, 60.95, -8.7, 1.8)
NON_MAINLAND = (
    Box("Channel Islands", 49.0, 49.8, -3.0, -2.0),
    Box("Isles of Scilly", 49.85, 50.0, -6.5, -6.1),
    Box("Northern Ireland", 54.0, 55.35, -8.3, -5.4),
    Box("Isle of Man", 54.03, 54.43, -4.85, -4.3),
    # The west end stops short of Lymington (50.748, -1.545), which is not.
    Box("Isle of Wight (west)", 50.57, 50.725, -1.6, -1.45),
    Box("Isle of Wight", 50.57, 50.775, -1.45, -1.05),
    Box("Arran", 55.43, 55.72, -5.45, -5.05),
    Box("Bute", 55.72, 55.92, -5.2, -4.98),
    Box("Islay and Jura", 55.55, 56.15, -6.6, -5.85),
    Box("Mull", 56.27, 56.65, -6.5, -5.8),
    Box("Outer Hebrides (Lewis, Harris)", 57.75, 58.6, -7.2, -6.1),
    Box("Outer Hebrides (Uists, Barra)", 56.75, 57.75, -7.8, -6.9),
    Box("Orkney and Shetland", 58.7, 61.0, -3.5, -0.5),
)


def is_mainland(lat, lon) -> bool:
    """True when (lat, lon) is on Great Britain or a road-bridged island."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    if math.isnan(lat) or math.isnan(lon) or not GB_EXTENT.holds(lat, lon):
        return False
    return not any(b.holds(lat, lon) for b in NON_MAINLAND)


# Beyond mainland GB, drive times reach every parkrun joined to it by road
# plus the Channel Tunnel or a car ferry: Northern Ireland, the islands,
# Ireland and continental Europe (2 Oct 2026, adopted from
# adhoc/drive_distances). EUROPE is roughly that: it keeps Gibraltar (36.1N)
# and leaves out the UK's overseas parkruns (Falklands, St Helena, Cayman) and
# every other continent, which have no road route. A destination inside it
# with no car ferry (Inis Meáin) simply comes back unreachable.
EUROPE = Box("Europe", 34.0, 72.0, -11.0, 35.0)


def routable(country_code, lat, lon) -> bool:
    """True for a parkrun the travel step routes: mainland GB, or anywhere in
    EUROPE (reached across water)."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    if math.isnan(lat) or math.isnan(lon):
        return False
    return (country_code == UK_COUNTRY_CODE and is_mainland(lat, lon)) \
        or EUROPE.holds(lat, lon)


def crosses_water(country_code, lat, lon) -> bool:
    """True when a drive from mainland GB to this parkrun needs the Channel
    Tunnel or a ferry — so its routed time is too short: the router times a
    crossing at sailing speed, with no check-in and no wait for a departure.

    The country test comes first and is load-bearing: `is_mainland` is a box
    test meaningful only for UK events, and eastern Ireland (Dublin, -6.3) is
    inside GB_EXTENT and outside every NON_MAINLAND box. This holds while
    every home is on mainland GB."""
    return not (country_code == UK_COUNTRY_CODE and is_mainland(lat, lon))


def resolve_db(db: str | None = None) -> str:
    """The database to read, in the order every entry point uses.

    Explicit argument, then ``PARKRUN_DB``, then the local source of truth,
    then the committed deploy snapshot. The snapshot is last because it is a
    build artefact: correct to read, never correct to write (see
    ``scripts/export_buggy_review.resolve_db``, which refuses to).
    """
    if db:
        return os.path.expanduser(db)
    env = os.environ.get("PARKRUN_DB")
    if env:
        return os.path.expanduser(env)
    return str(LOCAL_DB if LOCAL_DB.exists() else SNAPSHOT)
