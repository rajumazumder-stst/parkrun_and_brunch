"""Parkrun data pipeline: bootstrap + refresh into DuckDB.

Implements the spec in CLAUDE.md:

  Path A  - events reconcile (corruption gate, soft-delete via `live`)
  Path B  - results upsert (full scrape, all 3 athletes in one transaction)
  Bootstrap - seed schema + static tables from tracked CSVs when DB is empty

The two paths are independent: a failed events reconcile never blocks the
results scrape.

Usage:
    python parkrun_pipeline.py bootstrap   # force first-time seed
    python parkrun_pipeline.py refresh     # normal run (auto-bootstraps if empty)
    python parkrun_pipeline.py status      # row counts
    python parkrun_pipeline.py snapshot    # rebuild the deploy snapshot only
    python parkrun_pipeline.py countries   # reload data/event_countries.csv
    python parkrun_pipeline.py seed [FILE] # fill an EMPTY DB from a snapshot
    python parkrun_pipeline.py motherduck  # push parkrun-only data to MotherDuck
    python parkrun_pipeline.py travel [--athlete ID] [--force]
                                           # drive times, homes -> every road-reachable parkrun (Mac only)

bootstrap and refresh rebuild the deploy snapshot (data/parkrun_snapshot.duckdb)
automatically; `snapshot` rebuilds just that file from the current DB.
`seed` populates an empty local DB from a deploy snapshot (defaults to the
committed data/parkrun_snapshot.duckdb) — how a fresh source-of-truth DB is
created without re-bootstrapping, which would discard current_targets history.
`motherduck` (re)seeds the parkrun-only cloud DB FROM the local DB with a
constrained schema (needs the `motherduck_token` env var); run explicitly.

Target DB (env `PARKRUN_PIPELINE_DB`):
    unset               -> local dev DB (~/Documents/duckdb/my_database.duckdb)
    <path>.duckdb       -> that local file — the source of truth; the launchd
                           scheduler points here (~/.config/parkrun/parkrun_local.duckdb)
    md:parkrun_snapshot -> operate directly on MotherDuck (kept for reference;
                           see docs/DEPLOY.md)

Saved pages (env `PARKRUN_SAVED_PAGES`, a folder): read the athlete pages from
HTML files saved in a browser instead of fetching them, for when parkrun's
site refuses the script. See docs/DEPLOY.md.

The file name becomes the DuckDB catalog name, so never call a local DB
`parkrun.duckdb`: that makes `parkrun.v_overlap` ambiguous against the
`parkrun` schema.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

import duckdb
import pandas as pd
import requests
from bs4 import BeautifulSoup

import parkrun_core
import parkrun_travel

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
DB_PATH = Path.home() / "Documents" / "duckdb" / "my_database.duckdb"
SCHEMA = parkrun_core.SCHEMA
DATA_DIR = Path(__file__).parent / "data"

# Read-only, parkrun-ONLY DuckDB the hosted app serves (see CLAUDE.md). Tables
# the snapshot carries; views are rebuilt from these by ensure_views().
SNAPSHOT_PATH = DATA_DIR / "parkrun_snapshot.duckdb"
SNAPSHOT_TABLES = (
    "athletes",
    "buggy_handicap",
    "country_lookup",
    "course_difficulty",
    "current_targets",
    "event_countries",
    "events",
    "model_estimates",
    "results",
    "run_modes",
    # Driving times from each athlete's NEIGHBOURHOOD centroid (never a home
    # address) to every road-reachable parkrun. Shipped since 1 Oct 2026, when
    # the homes became centroids: the times can locate a neighbourhood, which
    # is what was agreed to show. The table holds no origin coordinates.
    "travel_times",
)

# Backfill values for columns newer than the snapshot being seeded from, keyed
# (table, column). Anything not listed defaults to NULL. `mode` must be listed:
# it is part of the current_targets primary key, so NULL would fail the insert.
SEED_COLUMN_DEFAULTS = {
    ("current_targets", "mode"): "'nonbuggy'",
}

# MotherDuck cloud target. The database name deliberately differs from the
# `parkrun` schema (same rule as the snapshot catalog) so `parkrun.v_overlap`
# never becomes an ambiguous catalog-vs-schema reference. Uploads carry the
# parkrun-ONLY tables + views — personal_finance can never reach the cloud.
MD_DATABASE = "parkrun_snapshot"

# Cohort, form window and label vocabulary live in parkrun_core so the app and
# the estimator can read them without importing this file (it pulls in requests
# and bs4; the hosted app installs neither).
ATHLETE_NAMES = parkrun_core.ATHLETE_NAMES
ATHLETE_IDS = parkrun_core.ATHLETE_IDS
# Ids in display order as a SQL list, for list_position(): names inside a
# classification follow George, Raju, Duncan, not the alphabet.
ATHLETE_ORDER_SQL = str(list(ATHLETE_IDS))
TARGET_WINDOW_DAYS = parkrun_core.TARGET_WINDOW_DAYS   # legacy views only now
TARGET_LOOKBACK_DAYS = parkrun_core.TARGET_LOOKBACK_DAYS
TARGET_RUNS = parkrun_core.TARGET_RUNS
# Multiplicative cost of pushing a buggy, used to bridge a target when an
# athlete has no runs of the run's own mode in the window. A placeholder until
# measured per athlete from confirmed labels: the one course-controlled figure
# available is Duncan at Lordship Rec (2025 median 1450s -> 2026 median 1636s,
# +12.8%), rounded up so it errs in the buggy runner's favour.
BUGGY_HANDICAP_DEFAULT = 0.15
# The handicaps the M5 proposal set, agreed by George and Duncan (23 Dec 2026).
# George's is measured (first buggy run to 5 Dec 2026, inside all three
# buggy_handicap.py intervals); Duncan's is 'agreed', because his estimates
# disagree on sign (raw +6.7%, same-course -0.1%), which fails the measured bar.
# Third value: the buggy labels to 5 Dec 2026 the figures rest on — constants,
# not counted at migration time, which on a fresh bootstrap would find none.
M5_HANDICAPS = {3087156: (0.12, "measured", 36), 5462426: (0.05, "agreed", 13)}
# The values each row held before the switch; the migration moves only a row
# still holding exactly these, so a later re-measurement is never overwritten.
PRE_M5_HANDICAPS = {3087156: (0.13, "measured"), 5462426: (BUGGY_HANDICAP_DEFAULT, "default")}
BUGGY_ATHLETE_IDS = parkrun_core.BUGGY_ATHLETE_IDS
ATHLETE_URL = "https://www.parkrun.org.uk/parkrunner/{athlete_id}/all/"
EVENTS_JSON_URL = "https://images.parkrun.com/events.json"

# Full Chrome-like header set (not just the UA): parkrun's WAF started
# rejecting bare-UA requests from GitHub runners with HTTP 405 (Jul 2026).
# No Accept-Encoding — requests' default (gzip, deflate) avoids advertising
# brotli, which it can't decode without an extra dependency.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "sec-ch-ua": '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"macOS"',
}
SAVED_PAGE_MAX_AGE_HOURS = 24  # an older page would pass stale results off as fresh
WARMUP_URL = "https://www.parkrun.org.uk/"
REQUEST_DELAY_SECONDS = 2
RETRY_STATUSES = {403, 405, 429, 500, 502, 503, 504}
RETRY_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = 15  # wait 15s, then 30s
CORRUPTION_GATE_MIN_RATIO = 0.95  # new count must be >= 95% of stored count
# Course-difficulty cache freshness. The SCORES do not age (they are a published
# snapshot of 1 Jan 2023 - 25 Jan 2025; courses do not get harder) — what ages is
# the COURSE LIST, since new parkruns launch regularly and Duncan runs a new
# venue most weeks. A missing score is not fatal (the run falls back with lower
# confidence) but it quietly erodes the feature, so the checks are self-
# announcing rather than something to remember.
COURSE_DIFFICULTY_MAX_AGE_DAYS = 90
COURSE_DIFFICULTY_MIN_UK_COVERAGE = 0.95
COURSE_DIFFICULTY_MAX_UK_UNMATCHED = 20
UK_COUNTRY_URL = "www.parkrun.org.uk"

RESULT_COLUMN_MAP = {
    "Event": "event",
    "Run Date": "run_date",
    "Run Number": "run_number",
    "Pos": "position",
    "Time": "time",
    "Age Grade": "age_grade",
    "PB?": "pb_flag",
}


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}")


def _count(con: duckdb.DuckDBPyConnection, table: str) -> int:
    return con.execute(f"SELECT count(*) FROM {SCHEMA}.{table}").fetchone()[0]


def time_to_seconds(t: str) -> int | None:
    """Parse a parkrun time string (MM:SS or H:MM:SS) to total seconds."""
    if not isinstance(t, str) or ":" not in t:
        return None
    parts = [int(p) for p in t.split(":")]
    if len(parts) == 2:
        m, s = parts
        return m * 60 + s
    h, m, s = parts
    return h * 3600 + m * 60 + s


# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #
def ensure_schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA};")
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.country_lookup (
            country_code INTEGER PRIMARY KEY,
            country_url  VARCHAR,
            country_name VARCHAR
        );
        """
    )
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.athletes (
            athlete_id        BIGINT PRIMARY KEY,
            athlete_full_name VARCHAR,
            athlete_name      VARCHAR,
            date_of_birth     DATE
        );
        """
    )
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.events (
            event_id       INTEGER PRIMARY KEY,
            eventname      VARCHAR,
            short_name     VARCHAR,
            long_name      VARCHAR,
            location       VARCHAR,
            country_code   INTEGER,
            country_url    VARCHAR,
            longitude      DOUBLE,
            latitude       DOUBLE,
            seriesid       INTEGER,
            source         VARCHAR,
            live           BOOLEAN,
            first_seen     DATE,
            last_seen_live DATE
        );
        """
    )
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.results (
            athlete_id       BIGINT,
            event_id         INTEGER,
            run_date         DATE,
            run_number       INTEGER,
            position         INTEGER,
            time             VARCHAR,
            time_seconds     INTEGER,
            age_grade        VARCHAR,
            pb_flag          VARCHAR,
            scrape_timestamp TIMESTAMPTZ,
            PRIMARY KEY (athlete_id, run_date, event_id)
        );
        """
    )
    # Per-run buggy label. ABSENT ROW MEANS NON-BUGGY and is_buggy is NOT NULL:
    # there is no third state, which is what makes the zero-label equivalence
    # check exact (with this table empty the views reproduce the old ones row
    # for row). In practice the table is dense — the estimator's anti-join
    # writes a row for every result — but the views still coalesce, so a hole
    # (a re-keyed run, a skipped estimator) degrades to non-buggy rather than
    # NULLing a target and silently dropping a runner from a contest.
    #
    # `source` values are NOT interchangeable: 'user' and 'model' train the
    # estimator, 'rule' never does. A 'rule' row is a label nobody looked at and
    # no model produced — it is what a deterministic rule says must be true
    # (Raju has never pushed a buggy), so it is a statement about the rule, not
    # evidence about the run.
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.run_modes (
            athlete_id BIGINT,
            run_date   DATE,
            event_id   INTEGER,
            is_buggy   BOOLEAN     NOT NULL,
            source     VARCHAR     NOT NULL,   -- 'user' | 'model' | 'rule'
            confidence DOUBLE,                 -- max(p, 1-p); NULL for manual/default
            reason     VARCHAR,
            set_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (athlete_id, run_date, event_id)
        );
        """
    )
    # What the estimator said about a run, kept as a RECORD rather than a
    # derivation. Its own table, not columns on `run_modes`, for one decisive
    # reason: `run_modes` holds 844 labels that came out of a review sheet two
    # people filled in by hand, and it cannot be rebuilt from anything. Its
    # current guarantee is structural — no automated code path is *capable* of
    # changing an existing `is_buggy`, because no such UPDATE statement exists.
    # Estimate columns would need one (a backfill writes rows that already
    # exist), weakening that to "a statement exists and its SET list happens
    # not to include is_buggy today". Keeping them apart also leaves the
    # `parkrun_run_modes.csv` git diff meaning exactly one thing: a label
    # changed.
    #
    # Write-once, like the labels: `build_model_estimates` only ever INSERTs
    # rows that are absent. That is what makes a later hand correction
    # non-destructive — the model's original call survives beside the corrected
    # truth, where INSERT OR REPLACE on a merged table would have erased it.
    #
    # A row exists only once scoring was ATTEMPTED. There is no 'pending'
    # status and no eligibility flag: which runs are in scope is a fact about
    # the estimator (BUGGY_ATHLETES, and each athlete's first buggy run), not
    # about the run, so storing it would freeze a copy of the configuration
    # that goes stale the moment the scope changes.
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.model_estimates (
            athlete_id  BIGINT,
            run_date    DATE,
            event_id    INTEGER,
            is_buggy    BOOLEAN,            -- the call; NULL unless status='scored'
            p           DOUBLE,             -- P(buggy)
            confidence  DOUBLE,             -- max(p, 1-p)
            n_train     INTEGER,
            half_life   DOUBLE,             -- months of recency decay; NULL = none
            status      VARCHAR NOT NULL,   -- 'scored' | 'unfittable'
            basis       VARCHAR NOT NULL,   -- 'backfill' | 'live'
            computed_at TIMESTAMPTZ NOT NULL,
            PRIMARY KEY (athlete_id, run_date, event_id)
        );
        """
    )
    # Course difficulty, deliberately NOT a column on `events`: reconcile_events
    # inserts into that table POSITIONALLY (14 values) inside a try/except that
    # only logs, so a 15th column would turn into a silent weekly "reconcile
    # rolled back" and new parkruns would stop appearing. Own table, no risk.
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.course_difficulty (
            event_id     INTEGER PRIMARY KEY,
            parkrun_name VARCHAR,   -- name as published by the source
            difficulty   DOUBLE,    -- 0.8 .. 11.6 on a 0-12 scale, 12 = hardest
            speed_rank   INTEGER,   -- 1 .. 835, 1 = fastest (reference only)
            source       VARCHAR,
            fetched_at   TIMESTAMPTZ
        );
        """
    )
    # The child country of each event in a country that has them — England,
    # Wales, Jersey ... under United Kingdom; Namibia, Eswatini and South
    # Africa itself under South Africa — for the flags tab 5 shows. parkrun
    # files those parkruns under its .org.uk / .co.za sites, so events.json
    # cannot say. Own table, not a column on `events`, for the
    # course_difficulty reason above. No row means the child is the parent.
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.event_countries (
            event_id      INTEGER PRIMARY KEY,
            child_country VARCHAR NOT NULL,
            placed_by     VARCHAR NOT NULL  -- the CSV's own, or 'nearest-parkrun'
        );
        """
    )
    # Per-athlete buggy handicap. Materialised rather than derived because
    # measuring it needs the residual model, which lives in Python not SQL.
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.buggy_handicap (
            athlete_id     BIGINT PRIMARY KEY,
            handicap       DOUBLE,    -- 0.15 = a buggy costs 15%
            n_buggy_labels INTEGER,
            method         VARCHAR,   -- 'default' | 'measured' | 'agreed'
            computed_at    TIMESTAMPTZ
        );
        """
    )
    # Declared in the post-migration shape: `mode` in the PK, because each
    # athlete now gets one target row per mode per refresh. A fresh DB is
    # already correct and never runs ensure_migrations' rebuild.
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA}.current_targets (
            refresh_date   DATE,
            athlete_id     BIGINT,
            mode           VARCHAR,
            target_seconds DOUBLE,
            n_window       INTEGER,
            PRIMARY KEY (refresh_date, athlete_id, mode)
        );
        """
    )
    # travel_times belongs to parkrun_travel, which owns its shape; created
    # here because the snapshot ships it, so every DB must have it to seed,
    # snapshot or upload — empty until the first `travel` or refresh fills it.
    parkrun_travel.ensure_table(con)
    ensure_views(con)


def ensure_migrations(con: duckdb.DuckDBPyConnection) -> None:
    """Idempotent, forward-only schema migrations for EXISTING databases.

    ensure_schema is all CREATE TABLE IF NOT EXISTS: it adds new tables to an
    existing DB happily, but can never *change* one. Called from main() right
    after ensure_schema, so every entry point migrates whatever DB it touches.

    Two steps: backfill buggy_handicap defaults, and rebuild current_targets'
    primary key to gain `mode`. DuckDB
    (1.5.4) cannot alter a PK in place — DROP CONSTRAINT raises
    NotImplementedException and ADD PRIMARY KEY raises "can have only one
    primary key" — so it is rename/create/copy/drop.

    Existing rows backfill as 'nonbuggy' and are deliberately NOT recomputed:
    they record what the targets WERE on those dates, which is the entire
    reason current_targets is a table rather than a view.
    """
    # Backfill the handicap rows on an existing DB. seed_static_tables only
    # runs on bootstrap/seed, never on refresh, so without this an existing
    # source-of-truth DB would carry an empty buggy_handicap for ever and the
    # head-to-head bridge would fall back to its defensive coalesce. Cheap and
    # idempotent (INSERT OR IGNORE); a no-op while `athletes` is still empty.
    seed_buggy_handicap_defaults(con)

    migrate_label_sources(con)

    has_mode = con.execute(
        """
        SELECT count(*) FROM information_schema.columns
        WHERE table_schema = ? AND table_name = 'current_targets'
          AND column_name = 'mode'
        """,
        [SCHEMA],
    ).fetchone()[0]
    if has_mode:
        return

    log("migration: current_targets PK -> (refresh_date, athlete_id, mode)")
    con.execute("BEGIN;")
    try:
        con.execute(
            f"ALTER TABLE {SCHEMA}.current_targets RENAME TO current_targets_old;"
        )
        con.execute(
            f"""
            CREATE TABLE {SCHEMA}.current_targets (
                refresh_date   DATE,
                athlete_id     BIGINT,
                mode           VARCHAR,
                target_seconds DOUBLE,
                n_window       INTEGER,
                PRIMARY KEY (refresh_date, athlete_id, mode)
            );
            """
        )
        con.execute(
            f"""
            INSERT INTO {SCHEMA}.current_targets
                  (refresh_date, athlete_id, mode, target_seconds, n_window)
            SELECT refresh_date, athlete_id, 'nonbuggy', target_seconds, n_window
            FROM   {SCHEMA}.current_targets_old;
            """
        )
        con.execute(f"DROP TABLE {SCHEMA}.current_targets_old;")
        con.execute("COMMIT;")
    except Exception:
        con.execute("ROLLBACK;")
        raise
    log(f"  migrated {_count(con, 'current_targets')} current_targets rows "
        f"as mode='nonbuggy'")


# The three label sources, renamed 5 Sep 2026 from manual/estimated/default.
# Named for who said so, because that is what `source` means:
#   user   — you confirmed it (individually, or as a blanket assertion about an
#            era: neither George nor Duncan had a buggy before 2025, Raju never)
#   model  — buggy_estimator scored it
#   rule   — a deterministic rule fixed it, no judgement involved
LABEL_SOURCES = parkrun_core.LABEL_SOURCES
_SOURCE_RENAMES = {"manual": "user", "estimated": "model", "default": "rule"}

# Raju (5672) has never pushed a buggy, so every run of his is non-buggy by
# rule rather than by review or by estimate. Kept as an explicit mapping rather
# than a bare id so adding a second such athlete is a one-line change.
RULE_ATHLETES = {5672: (False, "Raju has never used a buggy")}


def migrate_label_sources(con: duckdb.DuckDBPyConnection) -> None:
    """Rename the old run_modes.source values in place. Idempotent."""
    if not _count(con, "run_modes"):
        return
    renamed = 0
    for old, new in _SOURCE_RENAMES.items():
        n = con.execute(
            f"SELECT count(*) FROM {SCHEMA}.run_modes WHERE source = ?", [old]
        ).fetchone()[0]
        if n:
            con.execute(
                f"UPDATE {SCHEMA}.run_modes SET source = ? WHERE source = ?",
                [new, old],
            )
            renamed += n
    if renamed:
        log(f"  migrated {renamed} run_modes row(s) to user/model/rule")


def apply_rule_labels(con: duckdb.DuckDBPyConnection) -> None:
    """Label unlabelled runs whose answer follows from a rule, not a judgement.

    Only Raju today: he has never pushed a buggy, so there is nothing to review
    and nothing to estimate. Runs every refresh so his new runs never sit
    unlabelled — an absent row already behaves as non-buggy, but a `rule` row
    says so on purpose and keeps the table dense, which is what the estimator's
    anti-join relies on to scope itself to genuinely new runs.

    Write-once, like every other label path: an existing row is never touched,
    so a hand correction always outranks this.
    """
    for athlete_id, (is_buggy, reason) in RULE_ATHLETES.items():
        con.execute(
            f"""
            INSERT INTO {SCHEMA}.run_modes
                  (athlete_id, run_date, event_id, is_buggy, source,
                   confidence, reason, set_at)
            SELECT r.athlete_id, r.run_date, r.event_id, ?, 'rule', NULL, ?, now()
            FROM {SCHEMA}.results r
            WHERE r.athlete_id = ?
              AND NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.run_modes m
                    WHERE (m.athlete_id, m.run_date, m.event_id)
                        = (r.athlete_id, r.run_date, r.event_id))
            """,
            [is_buggy, reason, athlete_id],
        )
    total = con.execute(
        f"SELECT count(*) FROM {SCHEMA}.run_modes WHERE source = 'rule'"
    ).fetchone()[0]
    log(f"  rule labels: {total} row(s) total")


ESTIMATES_FILE = Path.home() / ".config" / "parkrun" / "last_estimates.txt"


def _reliability_note(diag: dict, is_buggy: bool) -> str:
    """`His buggy calls: right 45%` — the measured reliability of this *kind*
    of call, not of this call.

    A bare confidence would mislead. Duncan saying buggy at 0.84 sounds solid;
    that kind of call has been right 45% of the time. Reporting both withholds
    nothing and stops the number implying more than it has earned.
    """
    hit = diag.get("reliability", {}).get(is_buggy)
    if not hit:
        return ""
    pct, n = hit
    kind = "buggy" if is_buggy else "regular"
    return f" Their {kind} calls: right {pct:.0%} of {n}."


def apply_model_labels(con: duckdb.DuckDBPyConnection) -> None:
    """Label George's and Duncan's unlabelled runs with the estimator.

    Runs before `update_current_targets` on purpose: a label decides which of
    an athlete's two form targets the run belongs to, so a target computed
    first would be built from the wrong set and then frozen into
    `current_targets`, where nothing recomputes it.

    Write-once, like every other label path — the anti-join lives in
    `buggy_estimator.score_unlabelled`, which also refuses to touch anything
    behind an athlete's label frontier. Every call is written, in both
    directions, with `confidence = max(p, 1-p)`; there is no threshold and no
    abstention, because a withheld call is indistinguishable downstream from a
    confident "regular".

    Each call is written to `ESTIMATES_FILE` for the notification, with the
    measured reliability of that kind of call, and the drift check is logged.
    That reporting is not decoration: `model` rows train later fits, so an
    uncorrected wrong label becomes evidence for the next one, and the
    notification is the only thing that puts a wrong call in front of anyone
    the same day.

    Two ways this declines to run, both quiet by design:

    * `PARKRUN_ESTIMATOR=off` — the kill switch. Labels simply do not appear,
      and an absent row already behaves as non-buggy, so the refresh degrades
      to its pre-estimator behaviour rather than failing.
    * The import failing. `buggy_estimator` needs scipy, and the refresh is the
      delivery path for the whole app — a missing optional dependency must not
      cost a week's data.
    """
    ESTIMATES_FILE.unlink(missing_ok=True)
    if os.environ.get("PARKRUN_ESTIMATOR") == "off":
        log("  estimator: skipped (PARKRUN_ESTIMATOR=off)")
        return
    try:
        import buggy_estimator as be
    except ImportError as exc:                       # pragma: no cover
        log(f"  WARN: estimator unavailable ({exc}); runs left unlabelled")
        return

    calls = be.score_unlabelled(con)

    # Coverage guard. The estimator reads runs through joins to `events`,
    # `athletes` and `results.time_seconds`; a row that fails one of them is
    # invisible rather than an error, and an unlabelled run that nothing ever
    # scores would go unnoticed indefinitely. Cheap to check, so check.
    pending = con.execute(
        f"""
        SELECT count(*) FROM {SCHEMA}.results r
        WHERE r.athlete_id IN ({','.join(str(a) for a in be.ATHLETES)})
          AND NOT EXISTS (
                SELECT 1 FROM {SCHEMA}.run_modes m
                WHERE (m.athlete_id, m.run_date, m.event_id)
                    = (r.athlete_id, r.run_date, r.event_id))
        """
    ).fetchone()[0]
    if pending != len(calls):
        log(f"  WARN: {pending} unlabelled run(s) but the estimator saw "
            f"{len(calls)} — check for a missing event or a NULL time")

    if not calls:
        log("  estimator: no unlabelled runs")
        return

    frames = be.athlete_frames(con)
    diags: dict[int, dict] = {}
    lines: list[str] = []
    written = 0
    for c in calls:
        if c["behind_frontier"]:
            log(f"  estimator: SKIP {c['athlete_name']} {c['run_date'].date()} "
                f"{c['short_name']} — behind the label frontier, review by hand")
            continue
        if c["is_buggy"] is None:
            log(f"  estimator: SKIP {c['athlete_name']} {c['run_date'].date()} "
                f"{c['short_name']} — not enough history to fit")
            continue
        reason = (f"model p={c['p']:.3f} on {len(be.FEATURES)} features, "
                  f"{c['n_train']} training runs, half-life {c['half_life']}")
        con.execute(
            f"""
            INSERT INTO {SCHEMA}.run_modes
                  (athlete_id, run_date, event_id, is_buggy, source,
                   confidence, reason, set_at)
            SELECT ?, ?, ?, ?, 'model', ?, ?, now()
            WHERE NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.run_modes m
                    WHERE (m.athlete_id, m.run_date, m.event_id) = (?, ?, ?))
            """,
            [c["athlete_id"], c["run_date"], c["event_id"], c["is_buggy"],
             c["confidence"], reason,
             c["athlete_id"], c["run_date"], c["event_id"]],
        )
        written += 1

        aid = c["athlete_id"]
        if aid not in diags:
            diags[aid] = be.diagnose(frames[aid][1])
        diag = diags[aid]
        call = "BUGGY" if c["is_buggy"] else "regular"
        lines.append(f"{c['athlete_name']} {c['time']} {c['short_name']} — "
                     f"{call} ({c['confidence']:.2f})."
                     f"{_reliability_note(diag, c['is_buggy'])}")
        log(f"  estimator: {lines[-1]}")
        # The feature values behind the call, so a surprising verdict can be
        # traced from the log alone without re-running anything.
        row = frames[aid][1]
        row = row[(row.run_date == c["run_date"]) & (row.event_id == c["event_id"])]
        if len(row):
            vals = ", ".join(f"{f}={row.iloc[0][f]:+.3f}" for f in be.FEATURES)
            log(f"    features: {vals}")

    for aid, diag in diags.items():
        if diag["acc_all"] is not None and diag["acc_user"] is not None:
            log(f"  drift check {be.ATHLETES[aid]}: walk-forward "
                f"{diag['acc_all']:.2f} training on user+model, "
                f"{diag['acc_user']:.2f} on user labels only")
    log(f"  estimator: {written} label(s) written")

    if lines:
        try:
            ESTIMATES_FILE.parent.mkdir(parents=True, exist_ok=True)
            ESTIMATES_FILE.write_text("\n".join(lines) + "\n")
        except OSError as exc:                       # pragma: no cover
            log(f"  WARN: could not write {ESTIMATES_FILE} ({exc})")


def latest_runs_sql(time: str, date: str, where: str = "TRUE") -> str:
    """Aggregate expression: the latest TARGET_RUNS times (rows matching
    `where`), sorted fastest first. Same-day doubles keep the slower when the
    cut falls between them, as the adhoc M5 rule does (its series sorts by
    date then time and takes the last 13). NULL when no row matches.

    NULL times are filtered here, not left to the caller: a LEFT JOIN with no
    match yields one all-NULL row, and list() keeps NULLs, so without this an
    empty window would read as [NULL] — one run, no target."""
    return (f"list_sort(list_slice(list({time} ORDER BY {date} DESC, {time} DESC)"
            f" FILTER (WHERE {time} IS NOT NULL AND ({where})), 1, {TARGET_RUNS}))")


# The parkrun-day cycle (parkrun_core.is_parkrun_day / target_day), in SQL.
def is_parkrun_day_sql(d: str) -> str:
    return f"(dayofweek({d}) = 6 OR strftime({d}, '%m-%d') IN ('12-25', '01-01'))"


def target_day_sql(latest_run: str, today: str) -> str:
    """Scalar subquery: the next parkrun day after greatest(latest run, last
    Saturday on or before `today`). dayofweek: Sunday 0 … Saturday 6, so
    (dow + 1) % 7 is days since the last Saturday."""
    last = f"greatest({latest_run}, {today} - ((dayofweek({today}) + 1) % 7)::INTEGER)"
    return (f"(SELECT min(x::date) FROM generate_series(({last} + 1)::timestamp, "
            f"({last} + 7)::timestamp, INTERVAL 1 DAY) AS t(x) "
            f"WHERE {is_parkrun_day_sql('x::date')})")


def round_target_sql(x: str) -> str:
    """A target to the nearest whole second, a half rounding UP (.0 to <.5
    down, .5 to <1 up) — the easier target on a tie, agreed 23 Dec 2026.
    round(…, 6) first: a DOUBLE handicap makes 1075 × 1.12 come out as
    1204.0000000000002, and x.4999999 must not become x."""
    return f"floor(round({x}, 6) + 0.5)"


def pair_mid_sql(lst: str, rounded: bool = True) -> str:
    """The M5 target from a sorted list: the midpoint of the 2nd and 4th-best;
    with 3 runs the 2nd and 3rd, with 2 the best and 2nd, with 1 that run
    (adhoc pair_ranks), rounded by round_target_sql unless `rounded=False`
    (the head-to-head bridge, which rounds once, after the handicap).
    Lists are 1-based. NULL for a NULL list."""
    b = f"least(4, len({lst}))"
    a = f"greatest(1, least(2, {b} - 1))"
    mid = f"(({lst})[{a}] + ({lst})[{b}]) / 2.0"
    return round_target_sql(mid) if rounded else mid


def ensure_views(con: duckdb.DuckDBPyConnection) -> None:
    """(Re)create the derived analytics views. Deterministic from results."""
    # Base view every mode-aware query reads. Created FIRST: DuckDB resolves a
    # view body at creation time, so anything referencing it must come after.
    #
    # coalesce(is_buggy, FALSE): an absent run_modes row means non-buggy. The
    # table is dense in practice, but a hole (a re-keyed run, a skipped
    # estimator) must degrade to the old behaviour rather than NULL a mode and
    # silently drop a runner from a contest.
    con.execute(
        f"""
        CREATE OR REPLACE VIEW {SCHEMA}.v_results_moded AS
        SELECT r.*,
               coalesce(m.is_buggy, FALSE) AS is_buggy,
               CASE WHEN coalesce(m.is_buggy, FALSE) THEN 'buggy'
                    ELSE 'nonbuggy' END    AS mode,
               m.source AS mode_source,
               m.reason AS mode_reason
        FROM {SCHEMA}.results r
        LEFT JOIN {SCHEMA}.run_modes m USING (athlete_id, run_date, event_id);
        """
    )
    flags = ",\n               ".join(
        f"bool_or(athlete_id = {aid}) AS has_{name}"
        for aid, name in ATHLETE_NAMES.items()
    )
    con.execute(
        f"""
        CREATE OR REPLACE VIEW {SCHEMA}.v_overlap AS
        SELECT event_id, run_date,
               {flags},
               count(*) AS n_athletes
        FROM {SCHEMA}.results
        GROUP BY event_id, run_date;
        """
    )
    con.execute(
        f"""
        CREATE OR REPLACE VIEW {SCHEMA}.v_head_to_head AS
        WITH parts AS (
            SELECT r.event_id, r.run_date, r.athlete_id,
                   r.time_seconds AS actual_seconds,
                   r.is_buggy, r.mode
            FROM {SCHEMA}.v_results_moded r
            JOIN (SELECT event_id, run_date FROM {SCHEMA}.results
                  GROUP BY event_id, run_date HAVING count(*) >= 2) o
              USING (event_id, run_date)
        ),
        -- Both modes' latest runs in one pass: up to {TARGET_RUNS} of each
        -- mode in the {TARGET_LOOKBACK_DAYS} days before, sorted fastest first.
        lists AS (
            SELECT p.event_id, p.run_date, p.athlete_id, p.actual_seconds,
                   p.is_buggy, p.mode,
                   {latest_runs_sql("h.time_seconds", "h.run_date", "h.mode =  p.mode")} AS own_l,
                   {latest_runs_sql("h.time_seconds", "h.run_date", "h.mode <> p.mode")} AS oth_l
            FROM parts p
            LEFT JOIN {SCHEMA}.v_results_moded h
              ON h.athlete_id = p.athlete_id
             AND h.time_seconds IS NOT NULL
             AND h.run_date BETWEEN p.run_date - {TARGET_LOOKBACK_DAYS}
                               AND p.run_date - 1
            GROUP BY p.event_id, p.run_date, p.athlete_id, p.actual_seconds,
                     p.is_buggy, p.mode
        ),
        -- M5: the midpoint of the 2nd and 4th-best (fewer runs: pair_mid_sql).
        -- The lists are NULL with no runs, so coalesce the counts to 0.
        win AS (
            SELECT event_id, run_date, athlete_id, actual_seconds, is_buggy, mode,
                   {pair_mid_sql("own_l", rounded=False)} AS own_target,
                   coalesce(len(own_l), 0)  AS own_n,
                   {pair_mid_sql("oth_l", rounded=False)} AS oth_target,
                   coalesce(len(oth_l), 0)  AS oth_n
            FROM lists
        ),
        -- Same-mode form when it exists; otherwise bridge from the other mode
        -- via the athlete's handicap. Symmetric, and it DIVIDES on the way
        -- down: apply both directions and you return to the starting value,
        -- which x (1 - h) would not. coalesce is defensive — seed_static_tables
        -- guarantees a row, but a NULL handicap would NULL the target and drop
        -- the runner from the contest, too quiet a failure to accept.
        target AS (
            SELECT w.event_id, w.run_date, w.athlete_id, w.actual_seconds,
                   w.is_buggy,
                   -- Rounded ONCE, here, after any handicap: nearest second,
                   -- a half up (round_target_sql).
                   floor(round(CASE WHEN w.own_n >= 1     THEN w.own_target
                        WHEN w.mode = 'buggy' THEN w.oth_target
                             * (1 + coalesce(bh.handicap, {BUGGY_HANDICAP_DEFAULT}))
                        ELSE                       w.oth_target
                             / (1 + coalesce(bh.handicap, {BUGGY_HANDICAP_DEFAULT}))
                   END, 6) + 0.5) AS target_seconds,
                   CASE WHEN w.own_n >= 1 THEN w.own_n ELSE w.oth_n END AS n_window,
                   CASE WHEN w.own_n >= 1     THEN w.mode
                        WHEN w.mode = 'buggy' THEN 'nonbuggy+handicap'
                        ELSE                       'buggy-handicap'
                   END AS target_basis
            FROM win w
            LEFT JOIN {SCHEMA}.buggy_handicap bh USING (athlete_id)
        ),
        valid AS (SELECT * FROM target WHERE n_window >= 1),
        h2h AS (
            SELECT event_id, run_date FROM valid
            GROUP BY event_id, run_date HAVING count(*) >= 2
        ),
        ranked AS (
            SELECT v.*,
                   round((v.actual_seconds - v.target_seconds)
                         / v.target_seconds * 100, 2) AS pct_diff
            FROM valid v JOIN h2h USING (event_id, run_date)
        ),
        placed AS (
            SELECT r.*, a.athlete_name,
                   rank() OVER (PARTITION BY r.event_id, r.run_date
                                ORDER BY r.pct_diff) AS place_rank
            FROM ranked r JOIN {SCHEMA}.athletes a USING (athlete_id)
        ),
        labelled AS (
            SELECT *,
                   string_agg(athlete_name, ' vs ' ORDER BY list_position({ATHLETE_ORDER_SQL}, athlete_id))
                     OVER (PARTITION BY event_id, run_date) AS classification,
                   count(*) OVER (PARTITION BY event_id, run_date) AS n_ranked
            FROM placed
        )
        SELECT l.event_id, l.run_date, e.short_name,
               l.athlete_id, l.athlete_name, l.classification, l.n_ranked,
               l.actual_seconds, l.target_seconds, l.n_window,
               l.pct_diff, l.place_rank, l.is_buggy, l.target_basis
        FROM labelled l JOIN {SCHEMA}.events e USING (event_id);
        """
    )
    # Each athlete's current-form target evaluated on *every parkrun day* —
    # Saturdays plus Christmas Day and New Year's Day — in the data span, per
    # mode, ending at the TARGET DAY: the next parkrun day after the later of
    # the latest run and the last Saturday on or before the latest refresh
    # (parkrun_core.target_day). That last row is what tab 2 shows as
    # "Target for {date}". `today` is the latest refresh_date, not
    # CURRENT_DATE, so a snapshot read later never targets a day whose runs
    # it lacks. The name stays v_saturday_targets: renaming means every reader. Same definition as the head-to-head target: M5 over
    # the latest TARGET_RUNS same-mode runs in [S-182, S-1] (excludes the day),
    # valid when >= 1 run in the window.
    # Saturdays with no runs in the window are omitted (a gap in the line),
    # never zero — which is also what stops an athlete who has never pushed a
    # buggy getting a phantom buggy row.
    #
    # NO handicap bridge here (nor in current_targets), unlike the head-to-head:
    # bridging would draw an imaginary buggy form line back to 2017.
    con.execute(
        f"""
        CREATE OR REPLACE VIEW {SCHEMA}.v_saturday_targets AS
        WITH bounds AS (
            SELECT min(run_date) AS d0, max(run_date) AS d1,
                   coalesce((SELECT max(refresh_date) FROM {SCHEMA}.current_targets),
                            max(run_date)) AS today
            FROM {SCHEMA}.results
        ),
        target AS (
            SELECT d0, {target_day_sql("d1", "today")} AS n FROM bounds
        ),
        saturdays AS (
            SELECT d::date AS sat
            FROM target,
                 generate_series(d0::timestamp, n::timestamp, INTERVAL 1 DAY) AS g(d)
            WHERE {is_parkrun_day_sql("d::date")}
        ),
        modes(mode) AS (VALUES ('nonbuggy'), ('buggy')),
        grid AS (
            SELECT a.athlete_id, a.athlete_name, s.sat, m.mode
            FROM {SCHEMA}.athletes a CROSS JOIN saturdays s CROSS JOIN modes m
        ),
        lists AS (
            SELECT g.athlete_id, g.athlete_name, g.sat, g.mode,
                   {latest_runs_sql("r.time_seconds", "r.run_date")} AS l
            FROM grid g
            LEFT JOIN {SCHEMA}.v_results_moded r
              ON r.athlete_id = g.athlete_id
             AND r.mode = g.mode
             AND r.time_seconds IS NOT NULL
             AND r.run_date BETWEEN g.sat - {TARGET_LOOKBACK_DAYS} AND g.sat - 1
            GROUP BY g.athlete_id, g.athlete_name, g.sat, g.mode
        )
        SELECT athlete_id, athlete_name,
               sat AS run_date, mode,
               {pair_mid_sql("l")} AS target_seconds,
               len(l) AS n_window
        FROM lists
        WHERE len(l) >= 1;
        """
    )


# Pre-buggy view bodies, kept VERBATIM as frozen text for the zero-label
# equivalence check (Verification A) and the dev-only label-impact page. Never
# refactor these to share code with ensure_views — the whole point is to compare
# the new views against an independent copy of the old ones.
LEGACY_HEAD_TO_HEAD_SQL = """
CREATE OR REPLACE VIEW {schema}.v_head_to_head_legacy AS
WITH parts AS (
    SELECT r.event_id, r.run_date, r.athlete_id,
           r.time_seconds AS actual_seconds
    FROM {schema}.results r
    JOIN (SELECT event_id, run_date FROM {schema}.results
          GROUP BY event_id, run_date HAVING count(*) >= 2) o
      USING (event_id, run_date)
),
target AS (
    SELECT p.event_id, p.run_date, p.athlete_id, p.actual_seconds,
           median(h.time_seconds) AS target_seconds,
           count(h.time_seconds)  AS n_window
    FROM parts p
    LEFT JOIN {schema}.results h
      ON h.athlete_id = p.athlete_id
     AND h.run_date BETWEEN p.run_date - {window} AND p.run_date - 1
    GROUP BY p.event_id, p.run_date, p.athlete_id, p.actual_seconds
),
valid AS (SELECT * FROM target WHERE n_window >= 1),
h2h AS (
    SELECT event_id, run_date FROM valid
    GROUP BY event_id, run_date HAVING count(*) >= 2
),
ranked AS (
    SELECT v.*,
           round((v.actual_seconds - v.target_seconds)
                 / v.target_seconds * 100, 2) AS pct_diff
    FROM valid v JOIN h2h USING (event_id, run_date)
),
placed AS (
    SELECT r.*, a.athlete_name,
           rank() OVER (PARTITION BY r.event_id, r.run_date
                        ORDER BY r.pct_diff) AS place_rank
    FROM ranked r JOIN {schema}.athletes a USING (athlete_id)
),
labelled AS (
    SELECT *,
           string_agg(athlete_name, ' vs ' ORDER BY list_position({ATHLETE_ORDER_SQL}, athlete_id))
             OVER (PARTITION BY event_id, run_date) AS classification,
           count(*) OVER (PARTITION BY event_id, run_date) AS n_ranked
    FROM placed
)
SELECT l.event_id, l.run_date, e.short_name,
       l.athlete_id, l.athlete_name, l.classification, l.n_ranked,
       l.actual_seconds, l.target_seconds, l.n_window,
       l.pct_diff, l.place_rank
FROM labelled l JOIN {schema}.events e USING (event_id);
"""

LEGACY_SATURDAY_TARGETS_SQL = """
CREATE OR REPLACE VIEW {schema}.v_saturday_targets_legacy AS
WITH bounds AS (
    SELECT min(run_date) AS d0, max(run_date) AS d1 FROM {schema}.results
),
saturdays AS (
    SELECT d::date AS sat
    FROM bounds,
         generate_series(d0::timestamp, d1::timestamp, INTERVAL 1 DAY) AS g(d)
    WHERE dayofweek(d::date) = 6
),
grid AS (
    SELECT a.athlete_id, a.athlete_name, s.sat
    FROM {schema}.athletes a CROSS JOIN saturdays s
),
targets AS (
    SELECT g.athlete_id, g.athlete_name, g.sat,
           median(r.time_seconds) AS target_seconds,
           count(r.time_seconds)  AS n_window
    FROM grid g
    LEFT JOIN {schema}.results r
      ON r.athlete_id = g.athlete_id
     AND r.run_date BETWEEN g.sat - {window} AND g.sat - 1
    GROUP BY g.athlete_id, g.athlete_name, g.sat
)
SELECT athlete_id, athlete_name,
       sat AS run_date, target_seconds, n_window
FROM targets
WHERE n_window >= 1;
"""


def ensure_legacy_views(con: duckdb.DuckDBPyConnection) -> None:
    """Create the pre-buggy views alongside the live ones.

    These freeze a SUPERSEDED method — one pooled 91-day median, no mode split,
    no handicap bridge. They exist for two things:
      * Verification A — with run_modes empty, the new views must reproduce
        these row for row. That property held only while the table was empty
        and is now spent; kept because it is why the promotion was staged.
      * The label-impact comparison, which diffs old against new.

    Built only into a dev DB, for the dev-only `label_impact.py`. The deploy
    snapshot carried them from 2 Sep until 8 Oct 2026, for the hosted
    /buggy-handicap page, which has since been removed. They are NOT built
    into the source-of-truth DB — nothing there needs them, and a stored view
    of a retired method is one more thing a future migration has to carry.

    Whoever renders them owes the reader a label saying which numbers are the
    old ones. A view called `_legacy` is not self-describing in a table.
    """
    if os.environ.get("PARKRUN_LABEL_AUDIT") != "1":
        log("legacy views: skipped (set PARKRUN_LABEL_AUDIT=1 to build them)")
        return
    con.execute(LEGACY_HEAD_TO_HEAD_SQL.format(
        schema=SCHEMA, window=TARGET_WINDOW_DAYS,
        ATHLETE_ORDER_SQL=ATHLETE_ORDER_SQL))
    con.execute(LEGACY_SATURDAY_TARGETS_SQL.format(
        schema=SCHEMA, window=TARGET_WINDOW_DAYS))
    log("legacy views: v_head_to_head_legacy + v_saturday_targets_legacy created")


def is_bootstrapped(con: duckdb.DuckDBPyConnection) -> bool:
    return _count(con, "events") > 0


# --------------------------------------------------------------------------- #
# Bootstrap (seed static tables + events from tracked CSVs)
# --------------------------------------------------------------------------- #
def seed_buggy_handicap_defaults(con: duckdb.DuckDBPyConnection) -> None:
    """One handicap row per athlete at the placeholder value.

    INSERT OR IGNORE, so a measured value is never overwritten by a later
    bootstrap or seed. The row must exist: the head-to-head bridge joins on it,
    and a missing row would NULL the target and silently drop that runner from
    the contest.
    """
    con.execute(
        f"""
        INSERT OR IGNORE INTO {SCHEMA}.buggy_handicap
              (athlete_id, handicap, n_buggy_labels, method, computed_at)
        SELECT athlete_id, {BUGGY_HANDICAP_DEFAULT}, 0, 'default', now()
        FROM {SCHEMA}.athletes;
        """
    )
    migrate_m5_handicaps(con)


def migrate_m5_handicaps(con: duckdb.DuckDBPyConnection) -> None:
    """Move each buggy athlete's handicap to the value the M5 proposal set.

    Only a row still holding exactly its pre-switch value (or the fresh-seed
    placeholder) moves, so this is idempotent and never overwrites a later
    re-measurement. n_buggy_labels is the count of buggy labels to 5 Dec 2026,
    the data the M5 figures were measured on (a constant in M5_HANDICAPS).
    """
    for aid, (h, method, n_labels) in M5_HANDICAPS.items():
        old_h, old_m = PRE_M5_HANDICAPS[aid]
        n = con.execute(
            f"""
            UPDATE {SCHEMA}.buggy_handicap
            SET handicap = ?, method = ?, computed_at = now(), n_buggy_labels = ?
            WHERE athlete_id = ?
              AND ((handicap = ? AND method = ?)
                   OR (handicap = {BUGGY_HANDICAP_DEFAULT} AND method = 'default'))
            RETURNING athlete_id
            """,
            [h, method, n_labels, aid, old_h, old_m],
        ).fetchall()
        if n:
            log(f"  buggy_handicap: {aid} -> {h} ({method}), the M5 value")


def seed_static_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        f"""
        INSERT OR REPLACE INTO {SCHEMA}.country_lookup
        SELECT country_code, country_url, country_name
        FROM read_csv_auto('{DATA_DIR / 'country_lookup.csv'}', header=true);
        """
    )
    con.execute(
        f"""
        INSERT OR REPLACE INTO {SCHEMA}.athletes
        SELECT athlete_id, athlete_full_name, athlete_name, date_of_birth
        FROM read_csv('{DATA_DIR / 'athletes_lookup.csv'}', header=true,
                      dateformat='%d/%m/%Y');
        """
    )
    seed_buggy_handicap_defaults(con)
    log("  seeded country_lookup + athletes + buggy_handicap")


def seed_events_from_csv(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        f"""
        INSERT OR REPLACE INTO {SCHEMA}.events
        SELECT event_id, eventname, short_name, long_name, location,
               country_code, country_url, longitude, latitude, seriesid, source,
               (source = 'events_json')                              AS live,
               CURRENT_DATE                                          AS first_seen,
               CASE WHEN source = 'events_json' THEN CURRENT_DATE END AS last_seen_live
        FROM read_csv_auto('{DATA_DIR / 'parkrun_events.csv'}', header=true);
        """
    )
    log(f"  seeded {_count(con, 'events')} events from CSV")


# --------------------------------------------------------------------------- #
# HTTP: shared session + retry
# --------------------------------------------------------------------------- #
_session: requests.Session | None = None


def http_session() -> requests.Session:
    """Shared session with browser headers. First use warms up on the parkrun
    homepage so any WAF cookies are set before an athlete page is fetched."""
    global _session
    if _session is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        try:
            s.get(WARMUP_URL, timeout=30)
        except requests.RequestException as e:
            log(f"  WARN: warm-up request failed ({e}) - continuing without cookies")
        _session = s
    return _session


def get_with_retry(url: str, timeout: int) -> requests.Response:
    """GET with backoff on WAF/transient statuses (403/405/429/5xx). Raises on
    the final failure like raise_for_status."""
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        r = http_session().get(url, timeout=timeout)
        if r.status_code not in RETRY_STATUSES or attempt == RETRY_ATTEMPTS:
            r.raise_for_status()
            return r
        wait = RETRY_BACKOFF_SECONDS * attempt
        log(f"  HTTP {r.status_code} for {url} - retry {attempt}/{RETRY_ATTEMPTS - 1} in {wait}s")
        time.sleep(wait)
    raise AssertionError("unreachable")


# --------------------------------------------------------------------------- #
# Path A: events reconcile
# --------------------------------------------------------------------------- #
def fetch_events_json() -> dict:
    r = get_with_retry(EVENTS_JSON_URL, timeout=60)
    return r.json()


def events_json_to_frame(data: dict) -> pd.DataFrame:
    countries = data["countries"]
    rows = []
    for feat in data["events"]["features"]:
        p = feat["properties"]
        lon, lat = feat["geometry"]["coordinates"]
        cc = p["countrycode"]
        rows.append(
            {
                "event_id": feat["id"],
                "eventname": p["eventname"],
                "short_name": p["EventShortName"],
                "long_name": p["EventLongName"],
                "location": p["EventLocation"],
                "country_code": cc,
                "country_url": countries.get(str(cc), {}).get("url"),
                "longitude": lon,
                "latitude": lat,
                "seriesid": p.get("seriesid"),
                "source": "events_json",
            }
        )
    return pd.DataFrame(rows)


def corruption_gate(live_df: pd.DataFrame, prev_count: int) -> tuple[bool, str]:
    """Return (passed, reason). On first run the volume check is skipped."""
    if live_df.empty:
        return False, "events list is empty"
    if not {"event_id", "short_name"}.issubset(live_df.columns):
        return False, "missing expected fields"
    if live_df["short_name"].isna().all():
        return False, "all short_names are null"
    if prev_count == 0:
        return True, "first run (volume check skipped)"
    ratio = len(live_df) / prev_count
    if ratio < CORRUPTION_GATE_MIN_RATIO:
        return False, (
            f"count {len(live_df)} < {CORRUPTION_GATE_MIN_RATIO:.0%} of "
            f"stored {prev_count} (ratio {ratio:.2%}) - likely truncated"
        )
    return True, f"count {len(live_df)} vs stored {prev_count} (ratio {ratio:.2%})"


def reconcile_events(con: duckdb.DuckDBPyConnection) -> None:
    """Path A. Download + gate + reconcile in one transaction. Never raises
    out to the caller in a way that blocks Path B."""
    log("Path A: events reconcile")
    try:
        data = fetch_events_json()
    except Exception as e:  # noqa: BLE001
        log(f"  WARN: events.json download failed ({e}); keeping existing copy")
        return

    live_df = events_json_to_frame(data)
    prev_count = con.execute(
        f"SELECT count(*) FROM {SCHEMA}.events WHERE source = 'events_json'"
    ).fetchone()[0]
    passed, reason = corruption_gate(live_df, prev_count)
    if not passed:
        log(f"  WARN: corruption gate FAILED - {reason}; reconcile skipped")
        return
    log(f"  corruption gate passed: {reason}")

    con.register("live_events", live_df)
    try:
        con.execute("BEGIN TRANSACTION;")

        # Warn (don't act) on manual rows that now collide with events.json.
        clashes = con.execute(
            f"""
            SELECT event_id FROM {SCHEMA}.events
            WHERE source = 'manual'
              AND event_id IN (SELECT event_id FROM live_events)
            """
        ).fetchall()
        for (eid,) in clashes:
            log(f"  WARN: manual event_id {eid} now appears in events.json - left untouched")

        # Insert genuinely new events.
        inserted = con.execute(
            f"""
            INSERT INTO {SCHEMA}.events
            SELECT le.event_id, le.eventname, le.short_name, le.long_name,
                   le.location, le.country_code, le.country_url, le.longitude,
                   le.latitude, le.seriesid, le.source,
                   TRUE, CURRENT_DATE, CURRENT_DATE
            FROM live_events le
            LEFT JOIN {SCHEMA}.events e ON e.event_id = le.event_id
            WHERE e.event_id IS NULL
            RETURNING event_id;
            """
        ).fetchall()

        # Update changed fields on existing non-manual events; mark live.
        con.execute(
            f"""
            UPDATE {SCHEMA}.events e
            SET eventname = le.eventname, short_name = le.short_name,
                long_name = le.long_name, location = le.location,
                country_code = le.country_code, country_url = le.country_url,
                longitude = le.longitude, latitude = le.latitude,
                seriesid = le.seriesid, live = TRUE, last_seen_live = CURRENT_DATE
            FROM live_events le
            WHERE e.event_id = le.event_id AND e.source <> 'manual';
            """
        )

        # Soft-delete: non-manual events no longer in events.json.
        deactivated = con.execute(
            f"""
            UPDATE {SCHEMA}.events e
            SET live = FALSE
            WHERE e.source <> 'manual'
              AND e.live = TRUE
              AND NOT EXISTS (SELECT 1 FROM live_events le WHERE le.event_id = e.event_id)
            RETURNING event_id;
            """
        ).fetchall()

        # Warn on unknown country codes (don't block).
        unknown = con.execute(
            f"""
            SELECT DISTINCT country_code FROM live_events
            WHERE country_code NOT IN (SELECT country_code FROM {SCHEMA}.country_lookup)
            """
        ).fetchall()
        for (cc,) in unknown:
            log(f"  WARN: unknown country_code {cc} - add to country_lookup.csv (name -> 'Unknown')")

        con.execute("COMMIT;")
        log(f"  reconciled: +{len(inserted)} new, {len(deactivated)} deactivated")
    except Exception as e:  # noqa: BLE001
        con.execute("ROLLBACK;")
        log(f"  ERROR: reconcile rolled back ({e})")
    finally:
        con.unregister("live_events")


# --------------------------------------------------------------------------- #
# Path B: results scrape + upsert
# --------------------------------------------------------------------------- #
def read_saved_page(folder: Path, athlete_id: int) -> str:
    """The newest saved results page for this athlete, by the id in its file
    name. Raises if it is missing, old, or not that athlete's page."""
    pages = [p for p in folder.glob(f"*{athlete_id}*") if p.suffix in (".html", ".htm")]
    if not pages:
        raise FileNotFoundError(f"no saved page for athlete {athlete_id} in {folder}")
    page = max(pages, key=lambda p: p.stat().st_mtime)
    age_hours = (time.time() - page.stat().st_mtime) / 3600
    if age_hours > SAVED_PAGE_MAX_AGE_HOURS:
        raise ValueError(f"{page.name} was saved {age_hours:.0f}h ago - save it again")
    html = page.read_text(encoding="utf-8")
    if f"(A{athlete_id})" not in html:  # parkrun's heading: "Name (A5672)"
        raise ValueError(f"{page.name} is not athlete {athlete_id}'s results page")
    log(f"  using saved page {page.name}")
    return html


def scrape_athlete(athlete_id: int) -> pd.DataFrame:
    saved = os.environ.get("PARKRUN_SAVED_PAGES")
    if saved:
        html = read_saved_page(Path(saved).expanduser(), athlete_id)
    else:
        html = get_with_retry(ATHLETE_URL.format(athlete_id=athlete_id), timeout=30).text
    soup = BeautifulSoup(html, "html5lib")
    tables = soup.find_all("table")
    if not tables:
        raise ValueError(f"no tables found for athlete {athlete_id}")
    df = pd.read_html(StringIO(str(tables[-1])))[0].rename(columns=RESULT_COLUMN_MAP)
    df.insert(0, "athlete_id", athlete_id)
    return df


def resolve_event_ids(
    con: duckdb.DuckDBPyConnection, df: pd.DataFrame
) -> tuple[pd.DataFrame, list[str]]:
    """Map scraped event short-name -> event_id via seriesid=1. Returns
    (resolved_df, unmatched_names)."""
    rows = con.execute(
        f"SELECT short_name, event_id FROM {SCHEMA}.events WHERE seriesid = 1"
    ).fetchall()
    mapping: dict[str, int] = {}
    dupes = set()
    for short_name, event_id in rows:
        if short_name in mapping:
            dupes.add(short_name)
        mapping[short_name] = event_id
    for d in dupes:
        log(f"  WARN: duplicate short_name in seriesid=1: {d!r} - ambiguous match")

    df = df.copy()
    df["event_id"] = df["event"].map(mapping)
    unmatched = sorted(df.loc[df["event_id"].isna(), "event"].unique())
    resolved = df.loc[df["event_id"].notna()].copy()
    return resolved, unmatched


def upsert_results(con: duckdb.DuckDBPyConnection) -> None:
    """Path B. Scrape all athletes, then upsert in one transaction. If any
    athlete's page fails, nothing is written."""
    log("Path B: results upsert")
    scrape_ts = datetime.now(timezone.utc)
    frames = []
    for aid in ATHLETE_IDS:
        log(f"  scraping athlete {aid} ...")
        frames.append(scrape_athlete(aid))  # raises -> abort before any write
        time.sleep(REQUEST_DELAY_SECONDS)

    raw = pd.concat(frames, ignore_index=True)
    resolved, unmatched = resolve_event_ids(con, raw)
    if unmatched:
        log(f"  WARN: {len(unmatched)} unmatched event name(s) skipped: {unmatched}")

    # Normalise types.
    resolved["run_date"] = pd.to_datetime(
        resolved["run_date"], format="%d/%m/%Y"
    ).dt.date
    resolved["run_number"] = pd.to_numeric(
        resolved["run_number"], errors="coerce"
    ).astype("Int64")
    resolved["position"] = pd.to_numeric(
        resolved["position"], errors="coerce"
    ).astype("Int64")
    resolved["event_id"] = resolved["event_id"].astype("Int64")
    resolved["time_seconds"] = resolved["time"].map(time_to_seconds).astype("Int64")
    resolved["scrape_timestamp"] = scrape_ts
    stage = resolved[
        [
            "athlete_id", "event_id", "run_date", "run_number", "position",
            "time", "time_seconds", "age_grade", "pb_flag", "scrape_timestamp",
        ]
    ]

    con.register("results_stage", stage)
    try:
        con.execute("BEGIN TRANSACTION;")
        before = con.execute(f"SELECT count(*) FROM {SCHEMA}.results").fetchone()[0]
        con.execute(
            f"""
            INSERT INTO {SCHEMA}.results
                (athlete_id, event_id, run_date, run_number, position,
                 time, time_seconds, age_grade, pb_flag, scrape_timestamp)
            SELECT athlete_id, event_id, run_date, run_number, position,
                   time, time_seconds, age_grade, pb_flag, scrape_timestamp
            FROM results_stage
            ON CONFLICT (athlete_id, run_date, event_id) DO UPDATE SET
                run_number = excluded.run_number,
                position = excluded.position,
                time = excluded.time,
                time_seconds = excluded.time_seconds,
                age_grade = excluded.age_grade,
                pb_flag = excluded.pb_flag,
                scrape_timestamp = excluded.scrape_timestamp;
            """
        )
        after = con.execute(f"SELECT count(*) FROM {SCHEMA}.results").fetchone()[0]
        con.execute("COMMIT;")
        log(f"  upserted {len(stage)} rows ({after - before} new, {len(stage) - (after - before)} updated)")
    except Exception as e:  # noqa: BLE001
        con.execute("ROLLBACK;")
        log(f"  ERROR: results upsert rolled back ({e})")
        raise
    finally:
        con.unregister("results_stage")


def build_model_estimates(con: duckdb.DuckDBPyConnection,
                          backfill: bool = False) -> None:
    """Record what the estimator makes of every in-scope run it has not yet
    scored. Write-once: rows already present are never recomputed.

    In scope = a buggy athlete's runs on or after their first buggy-labelled
    one. Before that frontier the model cannot fit (one class only), and for
    everyone else the question does not arise.

    `backfill` changes **only** the `basis` value written and the log line —
    the set of runs is computed identically either way, so the one-off and the
    weekly path cannot drift apart in what they score. The anti-join makes both
    idempotent: a second run inserts nothing.

    Cost: ~0.32s per scored run. The first call after this ships scores ~103
    runs (~33s); every refresh after that scores at most the week's new ones.

    Guarded exactly as `apply_model_labels` is. This is an extra, and the
    refresh is the delivery path for the whole app — an empty table renders as
    an empty tab, which the app handles.
    """
    if os.environ.get("PARKRUN_ESTIMATOR") == "off":
        log("  estimates: skipped (PARKRUN_ESTIMATOR=off)")
        return
    try:
        import buggy_estimator as be
    except ImportError as exc:                       # pragma: no cover
        log(f"  WARN: estimator unavailable ({exc}); estimates not recorded")
        return

    ids = ", ".join(str(a) for a in be.ATHLETES)
    todo = con.execute(
        f"""
        WITH frontier AS (
            SELECT athlete_id, min(run_date) AS first_buggy
            FROM {SCHEMA}.run_modes
            WHERE is_buggy AND athlete_id IN ({ids})
            GROUP BY 1
        )
        SELECT r.athlete_id, r.run_date, r.event_id
        FROM {SCHEMA}.results r
        JOIN frontier f USING (athlete_id)
        LEFT JOIN {SCHEMA}.model_estimates e USING (athlete_id, run_date, event_id)
        WHERE r.run_date >= f.first_buggy
          AND r.time_seconds IS NOT NULL
          AND e.athlete_id IS NULL
        """
    ).fetchdf()

    if todo.empty:
        log("  estimates: none to score")
        return

    want = {(int(a), pd.Timestamp(d).date(), int(e))
            for a, d, e in zip(todo.athlete_id, todo.run_date, todo.event_id)}
    label = "backfill" if backfill else "live"
    log(f"  estimates: scoring {len(want)} run(s) [{label}]")

    frames = be.athlete_frames(con)
    rows = []
    for aid, (name, feat) in frames.items():
        idx = [i for i in feat.index
               if (int(feat.at[i, "athlete_id"]),
                   feat.at[i, "run_date"].date(),
                   int(feat.at[i, "event_id"])) in want]
        if not idx:
            continue
        got = be.score_runs(feat, idx)
        rows.extend(got)
        n_ok = sum(1 for g in got if g["status"] == "scored")
        log(f"    {name}: {n_ok} scored, {len(got) - n_ok} unfittable")

    if not rows:
        log("  estimates: nothing scorable")
        return

    stage = pd.DataFrame(rows)[
        ["athlete_id", "run_date", "event_id", "is_buggy", "p",
         "confidence", "n_train", "half_life", "status"]
    ]
    stage["basis"] = label
    con.register("estimates_stage", stage)
    try:
        con.execute("BEGIN;")
        con.execute(
            f"""
            INSERT INTO {SCHEMA}.model_estimates
                (athlete_id, run_date, event_id, is_buggy, p, confidence,
                 n_train, half_life, status, basis, computed_at)
            SELECT s.athlete_id, s.run_date, s.event_id, s.is_buggy, s.p,
                   s.confidence, s.n_train, s.half_life, s.status, s.basis, now()
            FROM estimates_stage s
            WHERE NOT EXISTS (
                SELECT 1 FROM {SCHEMA}.model_estimates m
                WHERE m.athlete_id = s.athlete_id
                  AND m.run_date   = s.run_date
                  AND m.event_id   = s.event_id
            )
            """
        )
        con.execute("COMMIT;")
        total = con.execute(
            f"SELECT count(*) FROM {SCHEMA}.model_estimates"
        ).fetchone()[0]
        log(f"  estimates: +{len(stage)} written, {total} stored")
    except Exception as e:  # noqa: BLE001
        con.execute("ROLLBACK;")
        log(f"  ERROR: estimates rolled back ({e})")
    finally:
        con.unregister("estimates_stage")


def update_current_targets(con: duckdb.DuckDBPyConnection) -> None:
    """Snapshot each athlete's current-form target (M5: the 2nd/4th-best
    midpoint of the latest 13 same-mode runs in 182 days, min 1 run) as of
    today. Stored per refresh_date so form history accumulates.

    Rows before 23 Dec 2026 hold the old 91-day median and are deliberately
    NOT recomputed: they record what the targets were. There is no method
    column; the switch date is the boundary (CLAUDE.md, current_targets).

    One row per (athlete, mode), except that only BUGGY_ATHLETE_IDS get a
    buggy row: Raju never pushes a buggy, so an empty row for him would be
    noise stored for ever in a table that accumulates per refresh date.

    A buggy row with no runs in the window is still written (n_window = 0,
    NULL target) for the athletes who do use one — that is a real "no buggy
    runs in the last 182 days", not an impossibility. The app filters on
    n_window >= 1.

    No handicap bridge here (unlike the head-to-head): this records measured
    form, not a comparison.
    """
    con.execute(
        f"""
        INSERT OR REPLACE INTO {SCHEMA}.current_targets
              (refresh_date, athlete_id, mode, target_seconds, n_window)
        WITH modes(mode) AS (VALUES ('nonbuggy'), ('buggy')),
        grid AS (
            SELECT a.athlete_id, m.mode
            FROM {SCHEMA}.athletes a CROSS JOIN modes m
            WHERE m.mode = 'nonbuggy'
               OR a.athlete_id IN {BUGGY_ATHLETE_IDS}
        )
        , lists AS (
            SELECT g.athlete_id, g.mode,
                   {latest_runs_sql("h.time_seconds", "h.run_date")} AS l
            FROM grid g
            LEFT JOIN {SCHEMA}.v_results_moded h
              ON h.athlete_id = g.athlete_id
             AND h.mode = g.mode
             AND h.time_seconds IS NOT NULL
             AND h.run_date BETWEEN CURRENT_DATE - {TARGET_LOOKBACK_DAYS}
                               AND CURRENT_DATE - 1
            GROUP BY g.athlete_id, g.mode
        )
        SELECT CURRENT_DATE, athlete_id, mode,
               {pair_mid_sql("l")} AS target_seconds,
               coalesce(len(l), 0) AS n_window
        FROM lists;
        """
    )
    rows = con.execute(
        f"""
        SELECT a.athlete_name, t.mode,
               CASE WHEN t.target_seconds IS NULL THEN 'n/a'
                    ELSE printf('%d:%02d', t.target_seconds::int // 60,
                                           t.target_seconds::int % 60) END,
               t.n_window
        FROM {SCHEMA}.current_targets t
        JOIN {SCHEMA}.athletes a USING (athlete_id)
        WHERE t.refresh_date = CURRENT_DATE
        ORDER BY a.athlete_name, t.mode
        """
    ).fetchall()
    log("  current-form targets (as of today):")
    for name, mode, mmss, n in rows:
        log(f"    {name:<8} {mode:<9} {mmss:>7}  ({n} runs in window)")


def export_results_snapshot(con: duckdb.DuckDBPyConnection) -> None:
    out = DATA_DIR / "parkrun_results.csv"
    con.execute(
        f"""
        COPY (
            SELECT athlete_id, event_id, run_date, run_number, position,
                   time, time_seconds, age_grade, pb_flag, scrape_timestamp
            FROM {SCHEMA}.results
            ORDER BY athlete_id, run_date, event_id
        ) TO '{out}' (HEADER, DELIMITER ',');
        """
    )
    log(f"  exported snapshot -> {out}")


def apply_event_countries(con: duckdb.DuckDBPyConnection) -> None:
    """Load data/event_countries.csv into parkrun.event_countries, then place
    every event the CSV does not cover yet in the child country of the
    nearest parkrun it does, within the same parent country.

    The CSV was placed once by point-in-polygon against Natural Earth 1:10m
    map units (`placed_by`: boundary, nearest-boundary for a pin just
    offshore, manual for a hand override). A parkrun that opens after that
    gets the nearest-parkrun guess on every refresh until it has a CSV row —
    right everywhere but within a few km of a border, so each guess is logged
    by name for checking. Rebuilt from scratch each time, so a CSV correction
    replaces its guess. No network, idempotent, never fatal.
    """
    src = DATA_DIR / "event_countries.csv"
    if not src.exists():
        log(f"  event countries: {src.name} absent — skipped")
        return
    try:
        con.execute("BEGIN;")
        con.execute(f"DELETE FROM {SCHEMA}.event_countries;")
        con.execute(
            f"""
            INSERT INTO {SCHEMA}.event_countries (event_id, child_country, placed_by)
            SELECT c.event_id, c.child_country, c.placed_by
            FROM read_csv('{src}', header=true,
                          columns={{'event_id': 'INTEGER', 'child_country': 'VARCHAR',
                                    'placed_by': 'VARCHAR'}}) c
            JOIN {SCHEMA}.events e USING (event_id);
            """
        )
        # Distance on a flat projection (longitude scaled by cos latitude):
        # only the ranking matters, and the neighbours are tens of km apart.
        guessed = con.execute(
            f"""
            INSERT INTO {SCHEMA}.event_countries (event_id, child_country, placed_by)
            SELECT n.event_id,
                   arg_min(sc.child_country,
                           pow(n.latitude - s.latitude, 2)
                           + pow((n.longitude - s.longitude)
                                 * cos(radians(n.latitude)), 2)),
                   'nearest-parkrun'
            FROM {SCHEMA}.events n
            JOIN {SCHEMA}.events s
              ON s.country_code = n.country_code AND s.event_id <> n.event_id
            JOIN {SCHEMA}.event_countries sc ON sc.event_id = s.event_id
            WHERE n.event_id NOT IN (SELECT event_id FROM {SCHEMA}.event_countries)
              AND n.latitude IS NOT NULL AND s.latitude IS NOT NULL
            GROUP BY n.event_id
            RETURNING event_id, child_country;
            """
        ).fetchall()
        con.execute("COMMIT;")
    except Exception as e:  # noqa: BLE001 — flags are cosmetic; never block
        con.execute("ROLLBACK;")
        log(f"  WARN: event countries failed ({type(e).__name__}: {e}) — unchanged")
        return
    n = con.execute(f"SELECT count(*) FROM {SCHEMA}.event_countries").fetchone()[0]
    log(f"  event countries: {n} placed, {len(guessed)} by nearest parkrun")
    if guessed:
        names = dict(con.execute(
            f"SELECT event_id, short_name FROM {SCHEMA}.events "
            f"WHERE event_id IN ({','.join(str(e) for e, _ in guessed)})").fetchall())
        for eid, child in sorted(guessed):
            log(f"    {names.get(eid, eid)} ({eid}) -> {child}: add a row to "
                f"{src.name} once checked")


def apply_course_difficulty(con: duckdb.DuckDBPyConnection) -> None:
    """Load the cached course-difficulty CSV into parkrun.course_difficulty.

    No network: scripts/fetch_course_difficulty.py does the one-off fetch, this
    applies its output on every refresh. Idempotent.

    Names are resolved to event_id HERE rather than being cached in the CSV, so
    coverage self-heals as new events appear in events.json without a re-fetch,
    and a short_name that gets reassigned can never leave a stale id behind.
    `alias_of` in the CSV overrides the name for the courses the two sources
    spell differently.

    Logs a coverage + staleness line every refresh, and warns (never blocks)
    when the cache is old or UK coverage has decayed — the prompt to re-run the
    fetch script when convenient.
    """
    src = DATA_DIR / "course_difficulty.csv"
    if not src.exists():
        log(f"  course difficulty: {src.name} absent — skipped")
        return

    # A venue that publishes several course variants has several source rows
    # aliased onto one event, so this aggregates rather than inserting blind —
    # taking whichever row landed last would be a silent coin-flip between
    # scores that can differ a lot (Bromley: Winter 1.2, Summer 2.5).
    #
    # Two rules, in order:
    #   1. If any variant is the "(Main)" course, use ONLY those. Main is the
    #      course the event normally runs; a seasonal alternative may be used
    #      only a few weeks a year, and averaging it in drags the score toward a
    #      course they mostly did not run (Eastbourne: Main 2.0, Summer 2.6).
    #   2. Otherwise average the variants — for a true Winter/Summer pair we do
    #      not know which season a given run fell in.
    #
    # parkrun_name keeps the contributing source names so the result is
    # traceable; speed_rank is reference-only and keeps the best.
    con.execute(
        f"""
        INSERT OR REPLACE INTO {SCHEMA}.course_difficulty
              (event_id, parkrun_name, difficulty, speed_rank, source, fetched_at)
        WITH src AS (
            SELECT e.event_id, c.parkrun_name, c.difficulty, c.speed_rank,
                   c.fetched_at,
                   c.parkrun_name ILIKE '%(Main)%' AS is_main
            FROM read_csv_auto('{src}', header=true) c
            JOIN {SCHEMA}.events e
              ON e.short_name = coalesce(nullif(c.alias_of, ''), c.parkrun_name)
             AND e.seriesid = 1
        ),
        pick AS (
            SELECT * FROM src
            QUALIFY is_main OR NOT bool_or(is_main) OVER (PARTITION BY event_id)
        )
        SELECT event_id,
               string_agg(parkrun_name, ' + ' ORDER BY parkrun_name),
               avg(difficulty),
               min(speed_rank),
               'therunningchannel',
               max(fetched_at::timestamptz)
        FROM pick
        GROUP BY event_id
        """
    )

    # Coverage is measured over events we have actually RUN, not the whole
    # catalogue, and only over UK events — the non-UK ones are missing by
    # design (the source is UK-only) and would swamp the signal.
    row = con.execute(
        f"""
        WITH run_events AS (
            SELECT DISTINCT r.event_id, e.country_url
            FROM {SCHEMA}.results r JOIN {SCHEMA}.events e USING (event_id)
        ),
        uk AS (
            SELECT r.event_id, d.event_id IS NOT NULL AS has_score
            FROM {SCHEMA}.results r
            JOIN {SCHEMA}.events e USING (event_id)
            LEFT JOIN {SCHEMA}.course_difficulty d ON d.event_id = r.event_id
            WHERE e.country_url = '{UK_COUNTRY_URL}'
        )
        SELECT
            (SELECT count(*) FROM run_events)                                AS events_run,
            (SELECT count(*) FROM run_events re
              JOIN {SCHEMA}.course_difficulty d ON d.event_id = re.event_id) AS events_scored,
            (SELECT count(*) FROM uk)                                        AS uk_runs,
            (SELECT count(*) FROM uk WHERE has_score)                        AS uk_runs_scored,
            (SELECT count(DISTINCT event_id) FROM uk WHERE NOT has_score)    AS uk_events_unmatched,
            -- Age computed in SQL: handing a raw TIMESTAMPTZ back to Python
            -- needs pytz, which is not a dependency.
            (SELECT date_diff('day', max(fetched_at), now())
             FROM {SCHEMA}.course_difficulty)                                AS cache_age_days
        """
    ).fetchone()
    events_run, events_scored, uk_runs, uk_scored, uk_unmatched, age = row
    uk_cov = (uk_scored / uk_runs) if uk_runs else 0.0
    age_txt = f"cached {age}d ago" if age is not None else "never cached"
    log(f"  course difficulty: {events_scored}/{events_run} events, "
        f"{uk_cov:.0%} of UK runs, {age_txt}")

    reasons = []
    if age is None or age > COURSE_DIFFICULTY_MAX_AGE_DAYS:
        reasons.append(f"stale (>{COURSE_DIFFICULTY_MAX_AGE_DAYS}d)")
    if uk_cov < COURSE_DIFFICULTY_MIN_UK_COVERAGE:
        reasons.append(f"UK coverage below {COURSE_DIFFICULTY_MIN_UK_COVERAGE:.0%}")
    if uk_unmatched > COURSE_DIFFICULTY_MAX_UK_UNMATCHED:
        reasons.append(f"{uk_unmatched} UK events unmatched")
    if reasons:
        log(f"    WARNING: {' and '.join(reasons)} — re-run "
            f"scripts/fetch_course_difficulty.py")


def export_run_modes(con: duckdb.DuckDBPyConnection) -> None:
    """Export the buggy labels as a tracked CSV.

    parkrun_results.csv is the audit trail of the *scrape*; this is the audit
    trail of the *labels*, which are hand-entered or model-written and exist
    nowhere else outside a binary DB. Committed alongside the snapshot, so a
    label change is a reviewable diff.
    """
    out = DATA_DIR / "parkrun_run_modes.csv"
    con.execute(
        f"""
        COPY (
            SELECT athlete_id, run_date, event_id, is_buggy, source,
                   confidence, reason, set_at
            FROM {SCHEMA}.run_modes
            ORDER BY athlete_id, run_date, event_id
        ) TO '{out}' (HEADER, DELIMITER ',');
        """
    )
    log(f"  exported run modes -> {out} ({_count(con, 'run_modes')} rows)")


def build_snapshot(con: duckdb.DuckDBPyConnection) -> None:
    """Write the parkrun-ONLY DuckDB the hosted app serves.

    Built from scratch (never a file copy) so it can NEVER carry the
    personal_finance schema that shares the dev DB. Tables are copied with
    native CREATE TABLE AS (exact types preserved — the head-to-head view's
    date arithmetic needs run_date to stay DATE); views are then rebuilt by
    ensure_views() with the snapshot as its own default catalog, so their
    references rebind to the local `parkrun` schema when opened standalone.

    The catalog name (`parkrun_snapshot`, from the filename) deliberately
    differs from the `parkrun` schema, else `parkrun.v_overlap` is ambiguous.
    Writes to a temp file and atomically replaces, so a failure never corrupts
    the committed snapshot.
    """
    tmp = SNAPSHOT_PATH.with_name(SNAPSHOT_PATH.name + ".tmp")
    for p in (tmp, Path(str(tmp) + ".wal")):
        if p.exists():
            p.unlink()

    # Phase 1: copy tables from the open dev DB into the attached fresh file.
    con.execute(f"ATTACH '{tmp}' AS snap;")
    try:
        con.execute(f"CREATE SCHEMA snap.{SCHEMA};")
        for t in SNAPSHOT_TABLES:
            con.execute(
                f"CREATE TABLE snap.{SCHEMA}.{t} AS SELECT * FROM {SCHEMA}.{t};"
            )
    finally:
        con.execute("DETACH snap;")

    # Phase 2: rebuild views with the snapshot as the default catalog, so the
    # stored definitions resolve to its own `parkrun` schema standalone.
    snap = duckdb.connect(str(tmp))
    try:
        ensure_views(snap)
        # No legacy views: the hosted /buggy-handicap page that read them was
        # removed on 8 Oct 2026, and the dev-only label_impact.py builds its
        # own (run_local.sh, PARKRUN_LABEL_AUDIT=1).
        snap.execute("CHECKPOINT;")
    finally:
        snap.close()
    wal = Path(str(tmp) + ".wal")
    if wal.exists():
        wal.unlink()

    os.replace(tmp, SNAPSHOT_PATH)
    log(f"  built deploy snapshot -> {SNAPSHOT_PATH}")


def seed_from_snapshot(con: duckdb.DuckDBPyConnection, src: Path) -> None:
    """Populate an EMPTY local DB from a committed deploy snapshot.

    build_snapshot() writes its tables with CREATE TABLE AS, so the snapshot
    file carries no primary keys — simply copying it would give a DB whose
    results UPSERT (ON CONFLICT on the natural key) cannot bind. So the target
    keeps its own proper schema (ensure_schema, PKs and all) and is filled
    row-for-row from the snapshot, preserving the full history — including the
    current_targets form record, which a re-bootstrap would discard.

    Columns are read from the target BEFORE the ATTACH (both catalogs expose a
    `parkrun` schema once attached) and listed explicitly, so physical column
    order in either file is irrelevant.
    """
    if not src.exists():
        raise SystemExit(f"seed source not found: {src}")
    if is_bootstrapped(con):
        log("target already holds data; refusing to seed "
            "(delete the DB file to re-seed from scratch)")
        return

    cols = {
        t: [
            r[0]
            for r in con.execute(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_catalog = current_database()
                  AND table_schema = ? AND table_name = ?
                ORDER BY ordinal_position
                """,
                [SCHEMA, t],
            ).fetchall()
        ]
        for t in SNAPSHOT_TABLES
    }

    log(f"seeding from snapshot: {src}")
    con.execute(f"ATTACH '{src}' AS seedsrc (READ_ONLY);")
    try:
        # A snapshot older than a table simply doesn't carry it — including the
        # disaster-recovery path in docs/DEPLOY.md, which may reach for a
        # months-old file. Seed what is there, warn about the rest, never fail.
        present = {
            r[0]
            for r in con.execute(
                """
                SELECT table_name FROM information_schema.tables
                WHERE table_catalog = 'seedsrc' AND table_schema = ?
                """,
                [SCHEMA],
            ).fetchall()
        }
        con.execute("BEGIN;")
        try:
            for t in SNAPSHOT_TABLES:
                if t not in present:
                    log(f"  WARN: {t} absent from snapshot — seeded empty "
                        f"(older snapshot)")
                    continue
                src_cols = {
                    r[0]
                    for r in con.execute(
                        """
                        SELECT column_name FROM information_schema.columns
                        WHERE table_catalog = 'seedsrc'
                          AND table_schema = ? AND table_name = ?
                        """,
                        [SCHEMA, t],
                    ).fetchall()
                }
                # A column may be newer than the snapshot too (current_targets
                # gained `mode`). Take it from the source when it is there,
                # else from SEED_COLUMN_DEFAULTS — same backfill value the
                # migration uses, because this is the same situation.
                missing = [c for c in cols[t] if c not in src_cols]
                if missing:
                    log(f"  WARN: {t} missing column(s) {missing} in snapshot "
                        f"— defaulted (older snapshot)")
                sel = ", ".join(
                    c if c in src_cols
                    else f"{SEED_COLUMN_DEFAULTS.get((t, c), 'NULL')} AS {c}"
                    for c in cols[t]
                )
                collist = ", ".join(cols[t])
                con.execute(
                    f"INSERT INTO {SCHEMA}.{t} ({collist}) "
                    f"SELECT {sel} FROM seedsrc.{SCHEMA}.{t};"
                )
                log(f"  seeded {t}: {_count(con, t)} rows")
            con.execute("COMMIT;")
        except Exception:
            con.execute("ROLLBACK;")
            raise
    finally:
        con.execute("DETACH seedsrc;")

    # Re-assert the handicap defaults: a pre-feature snapshot carries no
    # buggy_handicap rows, and a missing row NULLs a head-to-head target.
    seed_buggy_handicap_defaults(con)


def build_motherduck(con: duckdb.DuckDBPyConnection) -> None:
    """(Re)seed the parkrun-ONLY MotherDuck database from the local `con`.

    Same discipline as build_snapshot(): built from scratch (per-object copies,
    never a whole-DB upload) so the personal_finance schema that shares the dev
    DB can NEVER reach the cloud. The MotherDuck database is named MD_DATABASE
    (`parkrun_snapshot`), deliberately != the `parkrun` schema, so the app's
    `parkrun.v_overlap` queries stay unambiguous.

    Unlike a plain CTAS copy, the cloud schema is built with `ensure_schema()`
    so it keeps its PRIMARY KEYs — required for the in-place `refresh` upserts
    once MotherDuck is the source of truth (Stage 8.1). Data crosses via pandas
    (read from local `con`, register + INSERT into `md:`), with explicit column
    lists so physical column order can differ safely. Existing rows are carried,
    so `current_targets` history is preserved.

    Requires the `motherduck_token` env var (never hard-coded / committed).
    Idempotent: the `parkrun` schema is dropped and rebuilt on every run.
    """
    token = os.environ.get("motherduck_token") or os.environ.get("MOTHERDUCK_TOKEN")
    if not token:
        raise RuntimeError(
            "motherduck_token env var not set; cannot upload to MotherDuck. "
            "Get a token from the MotherDuck UI and export it (never paste it "
            "into source or chat)."
        )

    # Read the source tables out of the local DB first (small; held in memory).
    frames = {
        t: con.execute(f"SELECT * FROM {SCHEMA}.{t}").fetchdf() for t in SNAPSHOT_TABLES
    }

    # Ensure the MotherDuck database exists, then build a constrained schema and
    # load the data on a direct `md:` connection (its default catalog is
    # MD_DATABASE, so ensure_schema's views bind to the local `parkrun` schema).
    boot = duckdb.connect("md:")
    try:
        boot.execute(f"CREATE DATABASE IF NOT EXISTS {MD_DATABASE};")
    finally:
        boot.close()

    md = duckdb.connect(f"md:{MD_DATABASE}")
    try:
        md.execute(f"USE {MD_DATABASE};")
        md.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE;")
        ensure_schema(md)  # constrained tables + views, parkrun-only
        for t in SNAPSHOT_TABLES:
            df = frames[t]
            cols = ", ".join(f'"{c}"' for c in df.columns)
            md.register("md_stage", df)
            try:
                md.execute(
                    f"INSERT INTO {SCHEMA}.{t} ({cols}) SELECT {cols} FROM md_stage;"
                )
            finally:
                md.unregister("md_stage")
    finally:
        md.close()
    log(f"  (re)seeded MotherDuck -> md:{MD_DATABASE} (constrained schema)")


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def apply_travel_times(con: duckdb.DuckDBPyConnection) -> None:
    """Route whatever travel_times is missing: a new parkrun, one that moved,
    or a first run. Incremental, so most weeks it routes nothing.

    Never fatal — the refresh is the delivery path for the whole app, and a
    missing drive time is retried next week. Skipped quietly on a machine with
    no homes file or no ORS key (parkrun_travel logs which). An exception's
    text is scrubbed of coordinates before it is logged."""
    if os.environ.get("PARKRUN_TRAVEL") == "off":
        log("travel: PARKRUN_TRAVEL=off — skipped")
        return
    try:
        parkrun_travel.update_travel_times(con, log=log)
    except Exception as e:  # noqa: BLE001 — see docstring
        log(f"WARN: travel step failed ({type(e).__name__}: "
            f"{parkrun_travel.scrub(str(e))}) — drive times unchanged")


def _finalize(con: duckdb.DuckDBPyConnection) -> None:
    """Post-write steps shared by bootstrap and refresh: label what can be
    labelled, snapshot current-form targets, export the results CSV, and
    rebuild the deploy snapshot.

    Order matters. Course difficulty feeds the estimator; the estimator's
    labels decide which form target each run belongs to; `current_targets` is
    a frozen snapshot that nothing recomputes. Labelling after any of those
    would leave them built from the wrong set.
    """
    apply_travel_times(con)
    apply_course_difficulty(con)
    apply_event_countries(con)
    apply_rule_labels(con)
    apply_model_labels(con)
    build_model_estimates(con)
    update_current_targets(con)
    export_results_snapshot(con)
    export_run_modes(con)
    build_snapshot(con)


def bootstrap(con: duckdb.DuckDBPyConnection) -> None:
    log("BOOTSTRAP: empty DB")
    seed_static_tables(con)
    seed_events_from_csv(con)
    upsert_results(con)
    _finalize(con)


def refresh(con: duckdb.DuckDBPyConnection) -> None:
    if not is_bootstrapped(con):
        bootstrap(con)
        return
    reconcile_events(con)  # Path A (independent)
    upsert_results(con)  # Path B (runs regardless of Path A)
    _finalize(con)


def status(con: duckdb.DuckDBPyConnection) -> None:
    for t in SNAPSHOT_TABLES:
        print(f"  {SCHEMA}.{t:<18} {_count(con, t):>6} rows")
    live = con.execute(
        f"SELECT count(*) FROM {SCHEMA}.events WHERE live"
    ).fetchone()[0]
    print(f"  (events live = {live})")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "refresh"
    # Target DB: local dev file by default, or a MotherDuck connection string
    # (e.g. md:parkrun_snapshot) when MotherDuck is the source of truth. All
    # pipeline SQL is `parkrun.`-schema-qualified, so it operates on whichever
    # catalog is the connection default.
    target = os.environ.get("PARKRUN_PIPELINE_DB", str(DB_PATH))
    is_md = target.startswith("md:")
    log(f"target DB: {target}")
    con = duckdb.connect(target)
    try:
        ensure_schema(con)
        ensure_migrations(con)
        if cmd == "bootstrap":
            if is_bootstrapped(con):
                log("already bootstrapped; use 'refresh'")
            else:
                bootstrap(con)
        elif cmd == "refresh":
            refresh(con)
        elif cmd == "status":
            status(con)
        elif cmd == "snapshot":
            if is_bootstrapped(con):
                build_snapshot(con)
            else:
                log("nothing to snapshot; bootstrap/refresh first")
        elif cmd == "seed":
            # Fill an empty local DB from a deploy snapshot (default: the
            # committed one) instead of re-bootstrapping, which would lose the
            # accumulated current_targets history.
            if is_md:
                log("refusing 'seed' with an md: target — seed a local DB file")
                sys.exit(1)
            seed_from_snapshot(
                con, Path(sys.argv[2]) if len(sys.argv) > 2 else SNAPSHOT_PATH
            )
        elif cmd == "countries":
            # The refresh does this itself; this is for a CSV edit between
            # refreshes. Rebuild the snapshot afterwards to ship it.
            apply_event_countries(con)
        elif cmd == "estimates":
            # The one-off backfill. The refresh does this itself, so this
            # exists to make the ~33s land while someone is watching rather
            # than inside a Saturday cron. Idempotent either way.
            build_model_estimates(con, backfill="--backfill" in sys.argv)
        elif cmd == "travel":
            # Drive times from each neighbourhood centroid to every parkrun
            # reachable by road (parkrun_core.routable), for the tab 5 planner. The refresh does
            # this itself (apply_travel_times); this is for a forced re-route
            # when someone moves. Incremental unless --force.
            args = sys.argv[2:]

            def _opt(flag):
                return args[args.index(flag) + 1] if flag in args else None

            ath = _opt("--athlete")
            parkrun_travel.update_travel_times(
                con, athletes=None if ath is None else {int(ath)},
                force="--force" in args, log=log,
            )
        elif cmd == "motherduck":
            # (Re)seed the cloud FROM a local DB; sourcing from md: is nonsensical.
            if is_md:
                log("refusing 'motherduck' with an md: target — run it against "
                    "the local DB (unset PARKRUN_PIPELINE_DB)")
                sys.exit(1)
            elif is_bootstrapped(con):
                build_motherduck(con)
            else:
                log("nothing to upload; bootstrap/refresh first")
        else:
            print(__doc__)
            sys.exit(1)
        print()
        status(con)
    finally:
        con.close()


if __name__ == "__main__":
    main()
