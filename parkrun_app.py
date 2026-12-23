"""parkrun & brunch — comparison app for George, Raju and Duncan.

Reads the `parkrun` schema (read-only) from the local DuckDB and presents:
  Tab 1  intro + participation calendar + overlap (Venn) + per-athlete company
         + personal bests + milestone matrix (milestone_matrix.py)
         + unique-parkruns matrix (venue_matrix.py)
  Tab 2  head-to-head summary (targets, latest result,
         record, win/loss streaks, cumulative 1sts)
  Tab 3  head-to-head detail (drill into a single contest: scoreline one-liner
         + victory lollipop chart + results table)
  Tab 4  form — target time by Saturday
  Tab 5  where they meet, and where next (where_next.py)
  Tab 6  what the buggy estimator guessed, per run (estimator_tab.py)

This is a PAGE SCRIPT, not the entrypoint: `app.py` runs it through a one-page
`st.navigation`, so `st.set_page_config` lives in `app.py`
— only one call is legal per run — and the browser-tab title for this page comes
from its `st.Page(title=...)`.

Run:  streamlit run app.py
"""

from __future__ import annotations

import base64
import io
import math
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from matplotlib_venn import venn3

import parkrun_calendar as cal
from estimator_tab import render_estimates
from h2h_streaks import render_streak_heatmap
from milestone_matrix import render_milestone_matrix
from venue_matrix import render_venue_matrix
from parkrun_core import (BUGGY_ATHLETES, TARGET_LOOKBACK_DAYS, TARGET_RUNS,
                          next_parkrun_day, pair_ranks)
from parkrun_ui import (  # shared with label_impact.py — see that module
    ATHLETE_COLORS,
    BUGGY_GLYPH,
    PLACE_COLORS,
    PLACE_LABEL,
    _h2h_headline,
    _read_sql,
    _render_basis_note,
    _surface_color,
    _victory_fig,
    HL_BUGGY,
    HL_REGULAR,
    STAT_LINE,
    STAT_PHONE_BREAKPOINT,
    STAT_PHONE_SMALL,
    STAT_SMALL,
    UK_TZ,
    data_version,
    day_label,
    fmt_n,
    leaving_runs,
    target_change,
    fmt_time,
    POPOVER_CLOSE_CSS,
    class_order,
    closable_popover,
    keep_widget_state,
    show_chart,
    years_desc,
    stat_label,
    stat_note,
    stat_phone_css,
    stat_value,
)
from where_next import (PLANNER_SKIP_KEYS, RANGE_ROW_CSS, ResultsTable,
                        render_h2h_view, render_planner, results_table_html,
                        view_toggle)

# Logo built by scripts/build_app_icon.py (three runners in ATHLETE_COLORS on
# a fried egg). Resolved off __file__, not the CWD, so it survives being launched
# from anywhere. Falls back to the old emoji if the file is missing, so a bad
# checkout degrades to a working app rather than a crash on line 1.
_STATIC = Path(__file__).resolve().parent / "static"
_ICON = _STATIC / "logo-512.png"


# Shared by both scripts below: every same-origin document above the
# component's frame, nearest first — the app itself, then Cloud's wrapper when
# hosted. It stops at the first cross-origin one, which is left alone.
_PARENT_DOCS_JS = """<script>
        function prbParentDocs() {
          var docs = [], w = window;
          while (w.parent && w.parent !== w) {
            w = w.parent;
            try { docs.push(w.document); } catch (e) { break; }
          }
          return docs;
        }
        </script>"""


def _home_screen_icons_js() -> str:
    """Give "Add to Home Screen" our icon on both platforms.

    The two platforms read different things, so both are needed:

    * iOS uses `apple-touch-icon`. Streamlit's index.html ships only
      `<link rel="shortcut icon">`, so iOS falls back to fetching an icon from
      the server root and gets the host's default. page_icon rewrites just that
      one favicon href, so it cannot reach the home screen. Cloud's wrapper
      page carries its own `apple-touch-icon` (Streamlit's logo), so that one
      is replaced, like the manifest, rather than ours added beside it.
    * Android/Chrome prefers a **web app manifest** and only falls back to
      apple-touch-icon when there is none. Streamlit Cloud serves its own
      manifest, which is why installing gave an app called "Streamlit" with
      their logo. Chrome honours only the *first* `<link rel="manifest">`, so
      theirs must be removed rather than ours merely appended.

    The label under the icon is "p&b" on both: Android takes the manifest's
    `short_name`, iOS the `apple-mobile-web-app-title` meta, falling back to
    the page title ("parkrun & brunch", or Cloud's own title on the wrapper).
    `scripts/build_app_icon.py` writes the manifest; keep the two in step.

    The component runs in a same-origin iframe, so it can reach the real
    document head. Both platforms read the DOM when the user taps install, so
    links injected at load time are visible by then. None of this is supported
    by Streamlit, hence the guard: any failure leaves the page untouched.

    "The real document" is the **top** one, which on Streamlit Cloud is not
    the app: the app is an iframe inside Cloud's wrapper (see
    `_pinch_zoom_js`), so the links go into every reachable document, top
    included. Their URLs are made absolute against the *app* document, which
    is where `/app/static/` is served from (`/~/+/app/static/` on Cloud).
    """
    return """<script>
        (function () {
          // Ours replaces the host's: Chrome reads only the first manifest,
          // and Cloud's wrapper ships an apple-touch-icon of its own.
          function own(d, rel, path, base) {
            if (d.querySelector('link[rel="' + rel + '"][data-prb]')) return;
            d.querySelectorAll('link[rel="' + rel + '"]').forEach(function (n) {
              n.parentNode.removeChild(n);
            });
            var l = d.createElement('link');
            l.rel = rel;
            l.setAttribute('data-prb', '1');
            l.href = new URL(path, base).href;
            d.head.appendChild(l);
          }
          function title(d, text) {
            d.querySelectorAll('meta[name="apple-mobile-web-app-title"]')
              .forEach(function (n) { n.parentNode.removeChild(n); });
            var m = d.createElement('meta');
            m.name = 'apple-mobile-web-app-title';
            m.content = text;
            d.head.appendChild(m);
          }
          function add(d, base) {
            // Must be real URLs: iOS ignores data: URIs for apple-touch-icon.
            // The icon comes off GitHub because Cloud 500s binary static files
            // (since 14 Oct 2026; ICON_BASE in scripts/build_app_icon.py).
            // The manifest is JSON, which Cloud still serves.
            own(d, 'apple-touch-icon', 'https://raw.githubusercontent.com/rajumazumder-stst/parkrun_and_brunch/main/static/apple-touch-icon.png', base);
            own(d, 'manifest', 'app/static/manifest.json', base);
            title(d, 'p&b');
          }
          var docs = prbParentDocs();
          docs.forEach(function (d) {
            try { add(d, docs[0].baseURI); } catch (e) { /* leave it alone */ }
          });
        })();
        </script>"""


def _pinch_zoom_js() -> str:
    """Give a phone back pinch-zoom on the hosted app.

    Streamlit Community Cloud serves the app inside its own wrapper page
    (the app is the iframe at `/~/+/`), and that wrapper's viewport meta ends
    in `user-scalable=no`. The top-level page owns zoom, so Android Chrome —
    and an iPhone home-screen web app — could not pinch-zoom anything. The
    app's own document allows it; run locally there is no wrapper and no bug.

    The wrapper is same-origin with the app, so this walks up from the
    component's frame and rewrites every reachable viewport meta without
    `user-scalable` / `maximum-scale`, then watches each head in case the
    host sets it again. Like the home-screen icons, unsupported and guarded:
    a cross-origin or missing parent leaves the page untouched.
    `static/dev-cloud-wrapper.html` (gitignored) recreates the wrapper
    locally for testing on a phone.

    The watcher (a MutationObserver) lives in the component frame's realm and
    dies with it, so a fresh one is installed on every load — no "already
    installed" marker on the parent, which would outlive the watcher it
    vouched for and stop a replacement."""
    return """<script>
        (function () {
          function fix(d) {
            d.querySelectorAll('meta[name="viewport"]').forEach(function (m) {
              var c = m.getAttribute('content') || '';
              var kept = c.split(',').map(function (p) { return p.trim(); })
                .filter(function (p) {
                  return p && !/^(user-scalable|maximum-scale)\\s*=/i.test(p);
                }).join(', ');
              if (kept !== c) m.setAttribute('content', kept);
            });
          }
          prbParentDocs().forEach(function (d) {
            try {
              fix(d);
              // Streamlit appends style tags to the app's head on most
              // reruns; only a change touching a <meta> is worth a look.
              new MutationObserver(function (recs) {
                if (recs.some(function (r) {
                  return r.target.nodeName === 'META' ||
                    Array.prototype.some.call(r.addedNodes, function (n) {
                      return n.nodeName === 'META';
                    });
                })) fix(d);
              }).observe(
                d.head, {subtree: true, childList: true, attributes: true,
                         attributeFilter: ['content']});
            } catch (e) { /* leave it alone */ }
          });
        })();
        </script>"""


# One zero-height component for both scripts: each component is its own
# iframe and its own gap in the layout, so two would cost two of each.
st.components.v1.html(_PARENT_DOCS_JS + _home_screen_icons_js()
                      + _pinch_zoom_js(), height=0)


# --------------------------------------------------------------------------- #
# Data access (read-only; cached so the DB lock is held only briefly)
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False)
def load_data_meta(version) -> pd.Series:
    """Update markers from the data: the latest parkrun date and when the
    pipeline last wrote (max scrape_timestamp — a server-side fact, advanced on
    every refresh). Keyed on `version` so it refetches when a refresh lands."""
    df = _read_sql(
        """
        SELECT max(run_date)         AS latest_parkrun,
               max(scrape_timestamp)  AS pipeline_last_run
        FROM parkrun.results
        """
    )
    return df.iloc[0]


@st.cache_data(show_spinner=False)
def data_fetched_at(version) -> datetime:
    """When this app last actually pulled fresh data from the backend. Cached on
    `version`, so the timestamp is stamped when a new version triggers a refetch
    (or the Reload button clears the cache) and otherwise stays put — i.e. the
    age of the data currently on screen, not merely 'now'."""
    return datetime.now(timezone.utc)


@st.cache_data(show_spinner=False)
def load_overlap(version) -> pd.DataFrame:
    return _read_sql("SELECT * FROM parkrun.v_overlap")


@st.cache_data(show_spinner=False)
def load_h2h(version) -> pd.DataFrame:
    return _with_date_cols(_read_sql("SELECT * FROM parkrun.v_head_to_head"))


@st.cache_data(show_spinner=False)
def load_targets(version) -> pd.DataFrame:
    return _read_sql(
        """
        SELECT t.athlete_name, t.mode, t.target_seconds, t.n_window,
               t.run_date AS target_day
        FROM parkrun.v_saturday_targets t
        -- The view's last parkrun day is the TARGET DAY (the next parkrun
        -- after the last parkrun date), so these are "Target for {date}".
        -- A mode with no runs has no row, so no empty tile is drawn.
        WHERE t.run_date = (SELECT max(run_date) FROM parkrun.v_saturday_targets)
        """
    )


@st.cache_data(show_spinner=False)
def load_target_window_runs(version) -> pd.DataFrame:
    """The individual runs behind each athlete's current-form target: their
    latest TARGET_RUNS runs of each mode in [target day − 182, − 1],
    the runs the M5 target is taken over (same-day tie-break as the pipeline's
    latest_runs_sql). Drives the per-athlete 'runs behind the target' popover."""
    df = _read_sql(
        f"""
        WITH latest AS (SELECT max(run_date) AS d FROM parkrun.v_saturday_targets)
        SELECT a.athlete_name, r.run_date, e.short_name, r.time_seconds,
               r.is_buggy, r.mode
        FROM parkrun.v_results_moded r
        JOIN parkrun.athletes a USING (athlete_id)
        JOIN parkrun.events e USING (event_id)
        CROSS JOIN latest
        WHERE r.run_date BETWEEN latest.d - {TARGET_LOOKBACK_DAYS} AND latest.d - 1
          AND r.time_seconds IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY r.athlete_id, r.mode
                                   ORDER BY r.run_date DESC, r.time_seconds DESC)
                <= {TARGET_RUNS}
        ORDER BY a.athlete_name, r.run_date DESC, r.time_seconds DESC
        """
    )
    df["run_date"] = pd.to_datetime(df["run_date"])
    return df


# The runs filter over the three scopes: key -> (button label, WHERE clause over
# `runs` in load_personal_bests; is_buggy is never NULL there, v_results_moded
# coalesces it). It applies to every athlete alike, so under "buggy" a runner
# who never pushes one shows dashes. The latest run ignores it: it is the
# latest run, full stop.
PB_FILTERS = {"all": ("All runs", "TRUE"),
              "regular": ("Regular", "NOT is_buggy"),
              "buggy": (f"Buggy {BUGGY_GLYPH}", "is_buggy")}


@st.cache_data(show_spinner=False)
def load_personal_bests(version, runs_filter: str = "all") -> pd.DataFrame:
    """Each athlete's fastest run in each of three scopes, plus their latest run.

    ``runs_filter`` (a ``PB_FILTERS`` key, the tab's runs filter) narrows the
    three scopes to regular or buggy runs; an athlete with no run of that kind
    in a scope simply has no row for it. ``Latest run`` is never filtered.
    Cached per filter, so the frame keeps one row per athlete and scope
    whichever is chosen.

    Scopes are anchored on the latest ``refresh_date`` (so they move with the
    data, not the wall clock) and both rolling windows are inclusive of the
    anchor day — a run earlier today counts. Ties on time break to the EARLIEST
    date: the first time they ran that fast.

    ``Latest run`` is the odd one out and is deliberately kept in the same
    frame: it is the same five facts (time, venue, date, mode, how many runs
    the scope covers) about one run, so the renderer can lay it out with the
    same fixed-height helpers. It ranks by date DESC — a same-day double breaks
    to the faster of the two, which is the one that would be quoted anyway.

    Note the 3-month window is *calendar* months, not the head-to-head
    target's look-back (the latest 13 runs in 182 days) — these answer
    different questions (best single run vs. baseline for a contest)."""
    # The one interpolation is a fixed SQL fragment chosen by key, never text
    # from the page.
    return _read_sql(
        f"""
        WITH anchor AS (SELECT max(refresh_date) AS d FROM parkrun.current_targets),
        runs AS (
            SELECT a.athlete_name, r.run_date, e.short_name, r.time_seconds,
                   r.is_buggy
            FROM parkrun.v_results_moded r
            JOIN parkrun.athletes a USING (athlete_id)
            JOIN parkrun.events e USING (event_id)
            WHERE r.time_seconds IS NOT NULL
        ),
        filtered AS (SELECT * FROM runs WHERE {PB_FILTERS[runs_filter][1]}),
        scoped AS (
            SELECT 'All time' AS scope, 1 AS scope_ord, filtered.* FROM filtered
            UNION ALL
            SELECT 'Last 12 months', 2, filtered.* FROM filtered, anchor
            WHERE filtered.run_date BETWEEN anchor.d - INTERVAL 12 MONTH AND anchor.d
            UNION ALL
            SELECT 'Last 3 months', 3, filtered.* FROM filtered, anchor
            WHERE filtered.run_date BETWEEN anchor.d - INTERVAL 3 MONTH AND anchor.d
        ),
        fastest AS (
            SELECT scope, scope_ord, athlete_name, run_date, short_name,
                   time_seconds, is_buggy, n_runs
            FROM (
                SELECT *, count(*) OVER (PARTITION BY scope, athlete_name) AS n_runs,
                       row_number() OVER (PARTITION BY scope, athlete_name
                                          ORDER BY time_seconds, run_date) AS rn
                FROM scoped
            )
            WHERE rn = 1
        ),
        -- Ranked by date, not time, so it needs its own window function rather
        -- than another branch of `scoped`.
        latest AS (
            SELECT 'Latest run' AS scope, 4 AS scope_ord, athlete_name, run_date,
                   short_name, time_seconds, is_buggy, n_runs
            FROM (
                SELECT *, count(*) OVER (PARTITION BY athlete_name) AS n_runs,
                       row_number() OVER (PARTITION BY athlete_name
                                          ORDER BY run_date DESC, time_seconds) AS rn
                FROM runs
            )
            WHERE rn = 1
        )
        SELECT * FROM fastest
        UNION ALL
        SELECT * FROM latest
        ORDER BY scope_ord, time_seconds
        """
    )


@st.cache_data(show_spinner=False)
def load_mode_run_dates(version) -> pd.DataFrame:
    """Every timed run's date by athlete and mode, for the change line's
    "y runs prior" count."""
    return _read_sql(
        """
        SELECT a.athlete_name, r.mode, r.run_date
        FROM parkrun.v_results_moded r JOIN parkrun.athletes a USING (athlete_id)
        WHERE r.time_seconds IS NOT NULL
        """
    )


@st.cache_data(show_spinner=False)
def load_saturday_targets(version) -> pd.DataFrame:
    return _with_date_cols(_read_sql("SELECT * FROM parkrun.v_saturday_targets"))


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _season_label(ts) -> str:
    """Year-qualified meteorological season, e.g. '2019 Spring' or '2018/19 Winter'.

    Winter spans the New Year: Dec YYYY and Jan/Feb YYYY+1 form one block labelled
    'YYYY/YY+1 Winter' (so Dec 2018 and Jan 2019 are both '2018/19 Winter').
    """
    m, y = ts.month, ts.year
    if 3 <= m <= 5:
        return f"{y} Spring"
    if 6 <= m <= 8:
        return f"{y} Summer"
    if 9 <= m <= 11:
        return f"{y} Autumn"
    y1, y2 = (y, y + 1) if m == 12 else (y - 1, y)
    return f"{y1}/{str(y2)[-2:]} Winter"


def _with_date_cols(df: pd.DataFrame) -> pd.DataFrame:
    """Add the run_date/year/season_label columns the date-filtered tabs share."""
    df["run_date"] = pd.to_datetime(df["run_date"])
    df["year"] = df["run_date"].dt.year
    df["season_label"] = df["run_date"].map(_season_label)
    return df


def _ordered_seasons(df: pd.DataFrame) -> list:
    """Season labels present in df, in chronological (first-seen-by-date) order."""
    ordered = df.sort_values("run_date")["season_label"]
    return list(dict.fromkeys(ordered))


def _date_options(df: pd.DataFrame):
    """(year_opts, season_opts) for the given (already classification-filtered)
    rows. Drives the head-to-head-aware filter lists."""
    years = [str(y) for y in years_desc(df["year"])]
    seasons = _ordered_seasons(df)
    return years, seasons


def _clear_other(active_key: str, other_key: str) -> None:
    """Year/Season are mutually exclusive: choosing anything in one empties the
    other (two multiselects, auto-clear)."""
    if st.session_state.get(active_key):
        st.session_state[other_key] = []


def _sanitize(key: str, opts: list) -> None:
    """Drop stored selections no longer offered (e.g. after the classification
    changed) so the multiselect doesn't error on an out-of-range value."""
    cur = st.session_state.get(key)
    if cur is None:
        return
    if isinstance(cur, str):  # a pre-multiselect session held one value
        cur = [] if cur == "All" else [cur]
    st.session_state[key] = [v for v in cur if v in opts]


def year_season_filters(df: pd.DataFrame, prefix: str, col_year, col_season):
    """Render the mutually-exclusive Year/Season multiselects for `df` into the
    two given columns, keyed by `prefix`; return the (years, seasons) lists.
    Empty means all — tab 1's and tab 6's convention — options are limited to
    what `df` holds, and choosing in one clears the other. Shared by every tab
    that offers date filtering."""
    yr_opts, se_opts = _date_options(df)
    yk, sk = f"{prefix}_year", f"{prefix}_season"
    _sanitize(yk, yr_opts)
    _sanitize(sk, se_opts)
    yr = col_year.multiselect("Year", yr_opts, key=yk, placeholder="All years",
                              on_change=_clear_other, args=(yk, sk))
    se = col_season.multiselect("Season", se_opts, key=sk,
                                placeholder="All seasons",
                                on_change=_clear_other, args=(sk, yk))
    return yr, se


def period_text(yr: list, se: list, default: str = "the entire date range") -> str:
    """The selected years or seasons as prose, for captions."""
    chosen = yr or se
    if not chosen:
        return default
    if len(chosen) == 1:
        return chosen[0]
    return ", ".join(chosen[:-1]) + " and " + chosen[-1]


def _fmt_uk_dt(ts) -> str:
    """A timestamp shown in UK local time (DST-aware), e.g. '05 Jul 2026, 15:41'.
    Naive timestamps are assumed UTC (how scrape_timestamp is stored)."""
    if ts is None or pd.isna(ts):
        return "—"
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return ts.tz_convert(UK_TZ).strftime("%d %b %Y, %H:%M")


def _fmt_uk_date(d) -> str:
    """A date shown as e.g. 'Sat 04 Jul 2026'."""
    if d is None or pd.isna(d):
        return "—"
    return pd.Timestamp(d).strftime("%a %d %b %Y")


def window_runs_table(runs: pd.DataFrame, athlete_name: str, mode: str,
                      target_day=None) -> ResultsTable | None:
    """One athlete's runs behind ONE target (one mode), newest first, as a
    sortable table: Rank (1 = fastest of these runs), Date, parkrun, Time,
    with the pair whose midpoint is the target highlighted (pair_ranks).

    Only parkrun wraps, so on a phone that column narrows instead of the
    table scrolling sideways. Rank is by time, ties broken by date like the
    highlight, so "2nd and 4th" in the caption are the rows ranked 2 and 4."""
    g = runs[(runs["athlete_name"] == athlete_name) & (runs["mode"] == mode)]
    if g.empty:
        return None
    by_time = g.sort_values(["time_seconds", "run_date"], kind="stable")
    rank = pd.Series(range(1, len(g) + 1), index=by_time.index)
    hl = {by_time.index[k] for k in pair_ranks(len(g))}
    g = g.sort_values(["run_date", "time_seconds"], ascending=False)
    style = HL_BUGGY if mode == "buggy" else HL_REGULAR
    # ⌛ on a run that will not count for the parkrun day after this target's:
    # discreet (muted, after the date), its reason in the cell's tooltip.
    leave = leaving_runs(list(g["run_date"]), target_day) if target_day is not None else {}
    why = {}
    if leave:
        nxt = day_label(next_parkrun_day(pd.Timestamp(target_day).date()))
        kind = {"buggy": "with a buggy ", "nonbuggy": "without a buggy "}.get(mode, "")
        if athlete_name not in BUGGY_ATHLETES.values():
            kind = ""
        why = {"ages": f"Drops out for {nxt}: over {TARGET_LOOKBACK_DAYS} days old by then",
               "pushed": f"Drops out for {nxt} if {athlete_name} runs {kind}on "
                         f"{day_label(target_day)}: the oldest of {TARGET_RUNS}"}
    dates = list(g["run_date"].dt.strftime("%-d %b %Y"))
    return ResultsTable(
        cols=[
            ("Rank", [str(rank[i]) for i in g.index], [int(rank[i]) for i in g.index]),
            ("Date", [d + (" <span style='opacity:.55'>⌛</span>" if k in leave else "")
                      for k, d in enumerate(dates)],
             list(g["run_date"].dt.strftime("%Y-%m-%d"))),
            ("parkrun", list(g["short_name"]), list(g["short_name"])),
            ("Time", [fmt_time(t) for t in g["time_seconds"]], list(g["time_seconds"].astype(float))),
        ],
        greyed=(), bold=(), wrap=("parkrun",), raw=("Date",),
        titles={"Date": [why[leave[k]] if k in leave else "" for k in range(len(dates))]},
        row_style=[style if i in hl else "" for i in g.index],
    )


def _render_window_runs(runs: pd.DataFrame, athlete_name: str, mode: str,
                        target_day=None) -> None:
    """The popover body for one target: its runs, sortable, the pair that sets
    it highlighted. One popover per target (not one per athlete since
    23 Dec 2026): each target is set by its own runs, so listing them apart
    says which runs made which number without a two-colour key."""
    t = window_runs_table(runs, athlete_name, mode, target_day)
    if t is None:
        st.caption("No runs in the window.")
        return
    tid = f"t2-runs-{athlete_name}-{mode}".lower()
    # Tighter cells than the planner's table, so four columns fit a phone.
    st.html(f"<style>#{tid} th, #{tid} td {{ padding:.35rem .4rem; }}</style>"
            + results_table_html(t, table_id=tid), unsafe_allow_javascript=True)
    n = len(t.cols[0][1])
    swatch = "🟦" if mode == "buggy" else "🟨"
    st.caption(
        f"{swatch} Highlighted = the run that is the target." if n == 1 else
        f"{swatch} Highlighted = the two runs averaged, to the nearest "
        f"second (a half rounds up), for the target: "
        + ("the 2nd and 4th-best." if n >= 4 else
           "the 2nd and 3rd-best." if n == 3 else "the best and 2nd-best.")
        + " Tap a heading to sort."
    )
    marks = [x for x in t.titles["Date"] if x]
    if marks:
        st.caption("⌛ " + "; ".join(sorted(set(marks)))
                   + (f" ({fmt_n(len(marks))} runs)." if len(marks) > 1 else "."))

# One type size for the scope label and the where/when line, a larger one for
# the time itself — the block's whole point is that the times read first. The
# sizes are the shared stat-slot ones (parkrun_ui's STAT_*, docs/STYLE.md), so
# tab 6's reliability tiles read the same way.
PB_VENUE_LINES = 2  # venue block is ALWAYS this tall — see _venue
# The bordered container pads all four sides equally, but the athlete name's
# line box adds half-leading at the top that the last (small) line doesn't
# match — so the box reads tight at the bottom. This spacer squares it up.
PB_BOTTOM_PAD = "0.45rem"
PB_SCOPES = ["All time", "Last 12 months", "Last 3 months"]
# The latest run sits BELOW the three scopes, full box width, behind a rule —
# not as a fourth column. Two reasons: a fourth column would squeeze the time
# (the one thing the block exists to make read first) to the point where the
# buggy glyph wraps and breaks the fixed-height alignment; and "most recent" is
# a different kind of fact from "fastest", so reading it as a fourth PB would
# be a misreading the layout should prevent rather than invite.
PB_LATEST = "Latest run"
# Gap between a time and its 🛒. A plain space sets it in the *time's* tabular
# figures, which are wide and make the glyph read as a sixth digit; an explicit
# margin separates the mark from the number it annotates.
PB_GLYPH_GAP = "0.38em"
# Streamlit stacks columns below its own 640px breakpoint, which turns each
# athlete's three scopes into a vertical list. Kept horizontal here: the three
# are meant to be *compared*, and stacked they read as three unrelated facts.
# Scoped to the keyed scope rows (`st.container(key=...)` emits `st-key-<key>`)
# so the athlete boxes themselves still stack — three side by side on a phone
# would be unreadable — and so no other column layout in the app is touched.

# Current-target box: the time itself large.
TGT_BIG = "1.5rem"
TGT_GAP = "0.75rem"   # space between the last target and the popover button


def render_personal_bests(pb: pd.DataFrame, order: list[str],
                          runs_filter: str = "all") -> None:
    """One bordered box per athlete: the three scopes side by side, then that
    athlete's latest run full-width beneath a rule.

    Every line is fixed-height (the venue block included), so the times, venues
    and dates sit on the same levels across all three boxes and the boxes end
    up identical in height. The latest-run strip reuses the same three helpers
    for exactly that reason — a bespoke layout there would drift out of
    alignment the first time a venue name got long."""
    if pb.empty:
        st.info("No results yet — run a refresh.")
        return

    # Phone layout, in two parts that are deliberately scoped differently.
    #
    # Type sizing hangs off the WHOLE block (`st-key-pb-block`), not off the
    # scope rows: the latest-run strip sits outside those rows, so scoping the
    # sizes there left it at the desktop size and the four slots disagreed on a
    # phone. One selector for all four is what keeps them consistent — a slot
    # added later inherits it rather than having to be remembered.
    #
    # Un-stacking is scoped to the scope rows only. Streamlit stacks every
    # column below its own 640px breakpoint; `flex:1 1 0` with `min-width:0` is
    # what actually lets them shrink — Streamlit sets a per-column min-width
    # that forces the wrap regardless of `flex-wrap`. The athlete boxes are
    # left to stack: three of those side by side would be unreadable.
    st.markdown(
        f"""<style>{stat_phone_css("pb-block", "pb-scopes-")}
        @media (max-width: {STAT_PHONE_BREAKPOINT}) {{
          .st-key-pb-block .pb-venue {{
              font-size: {STAT_PHONE_SMALL} !important;
          }}
          /* Slightly under the time's size so the mark annotates the number
             rather than competing with it, and never wraps it at this width. */
          .st-key-pb-block .pb-glyph {{
              margin-left: 0.24em !important;
              font-size: 0.85em;
          }}
          /* The rule and the bottom spacer are sized for desktop type; at
             phone type they leave the box looking loose. */
          .st-key-pb-block hr {{
              margin: 0.4rem 0 0.35rem !important;
          }}
        }}
        </style>""",
        unsafe_allow_html=True,
    )

    # Label / value / note are the shared stat-slot helpers (parkrun_ui):
    # the scope is the label, the time the value, the date the note.
    def _small(text: str, muted: bool = True, lines: int = 1) -> str:
        return stat_note(text) if muted else stat_label(text, lines=lines)

    _big = stat_value

    def _timed(row, glyph: bool = True) -> str:
        """The time, with 🛒 appended when that run was pushed.

        One definition for all four slots — the three scopes and the latest-run
        strip: the glyph marks the exception, so an athlete who never uses a
        buggy sees nothing here and the slots can never disagree about when it
        shows. A fastest run is rarely a buggy run, so most of the time this is
        the plain time; that is the mark doing its job, not a missing feature."""
        t = fmt_time(row["time_seconds"])
        if not glyph or not row.get("is_buggy"):
            return t
        return (f"{t}<span class='pb-glyph' style='margin-left:{PB_GLYPH_GAP}'>"
                f"{BUGGY_GLYPH}</span>")

    def _venue(text: str) -> str:
        """The venue on a block of FIXED height (PB_VENUE_LINES lines).

        Venue names vary wildly in length ('Woking' vs 'Holywell King George V
        Playing Fields'), and a wrapped name used to push that column's date
        down and stretch its box. Fixing the height keeps every date on one
        level and every box the same height; a name too long for the block is
        clamped with an ellipsis and kept in full in the tooltip."""
        safe = escape(str(text))
        return (
            f"<div class='pb-venue' title='{safe}' style='font-size:{STAT_SMALL};"
            f"opacity:.72;line-height:{STAT_LINE};"
            f"height:{PB_VENUE_LINES * STAT_LINE:.2f}em;"
            "overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;"
            f"-webkit-line-clamp:{PB_VENUE_LINES}'>{safe}</div>"
        )

    def _slot(name: str, scope: str) -> None:
        """One slot: the scope, then that run's time, venue and date — or
        dashes where the athlete has no run of the chosen kind in that scope.

        Under the buggy filter the times carry no glyph: every one is a buggy
        run, and the filter already says so."""
        rf = "all" if scope == PB_LATEST else runs_filter
        m = pb[(pb["athlete_name"] == name) & (pb["scope"] == scope)]
        if m.empty:
            value, date = "—", "—"
            venue = "no runs" if rf == "all" else f"no {rf} runs"
        else:
            r = m.iloc[0]
            # Glyph beside the time, NOT a second box per athlete: the
            # layout is fixed-height and pinned, and splitting it would
            # break the alignment the whole block is built on.
            value, venue = _timed(r, glyph=rf != "buggy"), r["short_name"]
            date = pd.Timestamp(r["run_date"]).strftime("%d %b %Y")
        # Two lines for the scopes: "Last 12 months" wraps on a mid-width
        # desktop, and a wrapped label would drop its time below its neighbours'.
        label = _small(scope, muted=False, lines=1 if scope == PB_LATEST else 2)
        for html in (label, _big(value), _venue(venue),
                     _small(date)):
            st.markdown(html, unsafe_allow_html=True)

    # Keyed wrapper so the phone type rules above have one selector covering
    # every slot in the block, scope columns and latest-run strip alike.
    block = st.container(key="pb-block")
    for col, name in zip(block.columns(len(order)), order):
        with col, st.container(border=True):
            st.markdown(
                f"<div style='font-weight:600;font-size:1.05rem;margin-bottom:.35rem'>"
                f"<span style='color:{ATHLETE_COLORS[name]}'>●</span> {name}</div>",
                unsafe_allow_html=True,
            )
            # Keyed so the phone media query above can find this row and only
            # this row: the key becomes an `st-key-…` class on the wrapper.
            scope_row = st.container(key=f"pb-scopes-{name}")
            for scol, scope in zip(scope_row.columns(len(PB_SCOPES)), PB_SCOPES):
                with scol:
                    _slot(name, scope)

            st.markdown(
                "<hr style='margin:.55rem 0 .5rem;border:0;"
                "border-top:1px solid rgba(128,128,128,.25)'>",
                unsafe_allow_html=True,
            )
            _slot(name, PB_LATEST)
            st.markdown(
                f"<div style='height:{PB_BOTTOM_PAD}'></div>",
                unsafe_allow_html=True,
            )


def _gap_filled_saturdays(sat: pd.DataFrame) -> pd.DataFrame:
    """Reindex each athlete's target series onto every Saturday between *their
    own* first and last target — inserting NaN where a Saturday has no target so
    the line *breaks* across a >182-day inactivity gap rather than bridging it.

    Reindexing per athlete (not the global span) means each trace's x-extent is
    only where that athlete actually has data — no leading/trailing NaN padding —
    so hiding one athlete via the legend lets both axes rescale to those shown."""
    out = []
    # Grouped by (athlete, mode): v_saturday_targets returns a row per mode, so
    # grouping by athlete alone would interleave two series into one line. The
    # NaN reindex then happens WITHIN each mode, which is what we want.
    keys = ["athlete_name", "mode"] if "mode" in sat.columns else ["athlete_name"]
    for key, g in sat.groupby(keys):
        key = key if isinstance(key, tuple) else (key,)
        g = g.sort_values("run_date")
        # Saturdays plus the group's own dates, so Christmas / New Year's Day
        # rows and a non-Saturday target day survive the reindex.
        sats = pd.date_range(g["run_date"].min(), g["run_date"].max(),
                             freq="W-SAT").union(pd.DatetimeIndex(g["run_date"]))
        s = (g.set_index("run_date")[["target_seconds", "n_window"]]
               .reindex(sats))
        for col, val in zip(reversed(keys), reversed(key)):
            s.insert(0, col, val)
        out.append(s.rename_axis("run_date").reset_index())
    df = pd.concat(out, ignore_index=True)
    df["target_fmt"] = df["target_seconds"].map(fmt_time)
    return df


def render_occasion(rows: pd.DataFrame, victory: bool = False) -> None:
    """Render the detail block for a single head-to-head occasion; `victory`
    adds the scoreline one-liner + victory lollipops above the table."""
    first = rows.iloc[0]
    date_str = pd.to_datetime(first["run_date"]).strftime("%A %d %B %Y")
    st.markdown(f"#### {first['short_name']} — {date_str}")
    st.caption(f"**{first['classification']}**")
    if victory:
        st.markdown(_h2h_headline(rows))
        show_chart(_victory_fig(rows))
    d = rows.sort_values("place_rank").assign(
        Place=lambda d: d["place_rank"].map(PLACE_LABEL),
        Target=lambda d: d["target_seconds"].map(fmt_time),
        Actual=lambda d: d["actual_seconds"].map(fmt_time),
        **{"% vs form": lambda d: d["pct_diff"].map(lambda v: f"{v:+.2f}%")},
    ).rename(columns={"athlete_name": "Athlete"})
    # The glyph goes on the name rather than into a Mode column of its own: a
    # whole column earns its width only if most rows use it, and it reads as
    # another attribute of the runner rather than of the run.
    if "is_buggy" in d.columns:
        d["Athlete"] = [
            f"{n} {BUGGY_GLYPH}" if b else n
            for n, b in zip(d["Athlete"], d["is_buggy"])
        ]
    st.table(d[["Place", "Athlete", "Target", "Actual", "% vs form"]]
             .set_index("Place"))
    _render_basis_note(d)


def section(title: str, key: str, *, default: bool = True,
            icon: str = "") -> bool:
    """A titled, collapsible section. Returns True when the body should draw.

    A button rather than `st.expander` for two reasons. Streamlit forbids
    nesting one expander inside another, and tab 2 already has one ("How a
    head-to-head works") that would have had to be dismantled to fit. And an
    expander hides its title inside its own chrome, whereas these sections are
    the page's headings and should still read as headings when open.
    """
    k = f"sec_{key}"
    open_ = st.session_state.setdefault(k, default)
    # The button belongs at the right margin, on the heading's own line, at
    # every width. Streamlit stacks columns below 640px, which dropped it onto
    # a line of its own on a phone; the keyed container is what the CSS needs
    # to opt THIS row out of that without touching any other column layout —
    # the same trick `render_personal_bests` uses for the PB scope row.
    with st.container(key=f"sec-{key}"):
        head, btn = st.columns([8, 1], vertical_alignment="center")
        head.subheader(f"{icon} {title}".strip())
        if btn.button("Hide" if open_ else "Show", key=f"btn_{k}",
                      help=f"{'Hide' if open_ else 'Show'} this section"):
            st.session_state[k] = not open_
            st.rerun()
    return st.session_state[k]


def _data_uri(path: Path, mime: str) -> str:
    """A file inlined as a data URI.

    Streamlit Cloud answered every binary file under `app/static/` and
    `media/` with a 500 from 14 Oct 2026 (JSON was fine), which left the
    title icon and the Venn blank. Inlined, neither depends on a second
    request the host can refuse.
    """
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def render_title() -> None:
    """Tab 1's title with the app icon at its right, never taller than the
    title's text and never overlapping it.

    The icon is sized in `em` of the title's own font, so it tracks the text:
    one line (1.2em, the line height) on a wide screen, two on a phone, where
    the title is set as two fixed lines ("🏃 parkrun" / "& brunch") and the
    font shrinks with the viewport so both lines and the icon fit even at
    360px. A natural wrap would not do: at 44px it broke after "&", leaving
    no room for a two-line icon, and on a narrow phone it would run to three.
    The longer line, "🏃 parkrun", measured 210px at 44px, so 7.9em is a
    line, the icon and the gap with ~5% to spare for a wider emoji font.

    The two icons (`scripts/build_app_icon.py`) are stacked and the dark one
    masked out in a light theme. `light-dark()` reads the `color-scheme`
    Streamlit sets on `.stApp`, so it follows the theme actually shown — the
    same reason `milestone_matrix.themed` uses it — and a gradient colour stop
    is the one place an image can be switched by it. `st.context.theme` is
    only the fallback for a browser without `light-dark()`.
    """
    dark_mask = ("linear-gradient(#000,#000)" if _surface_color() == "#0e1117"
                 else "linear-gradient(transparent,transparent)")
    themed_mask = ("linear-gradient(light-dark(transparent,#000),"
                   "light-dark(transparent,#000))")
    st.markdown(f"""
<style>
.prb-title {{ display:flex; align-items:center; gap:0.35em;
  font-size:2.75rem; padding:1.25rem 0 1rem; }}
.prb-title h1 {{ font-size:1em; line-height:1.2; padding:0; margin:0;
  flex:0 1 auto; min-width:0; }}
.prb-title .prb-br {{ display:none; }}
/* Streamlit's hover link-to-heading button sits inside the h1 and would
   hold the icon a button's width away from the text. */
.prb-title [data-testid="stHeaderActionElements"] {{ display:none; }}
.prb-title .prb-icon {{ position:relative; flex:none;
  height:1.2em; width:1.2em; border-radius:22%; overflow:hidden; }}
.prb-title .prb-icon img {{ position:absolute; inset:0;
  width:100%; height:100%; display:block; }}
.prb-title .prb-icon img.prb-dark {{
  -webkit-mask-image:{dark_mask}; mask-image:{dark_mask};
  -webkit-mask-image:{themed_mask}; mask-image:{themed_mask}; }}
@media (max-width: 640px) {{
  .prb-title {{ font-size:min(2.75rem, calc((100vw - 40px) / 7.9)); }}
  .prb-title .prb-br {{ display:inline; }}
  .prb-title .prb-line {{ white-space:nowrap; }}
  .prb-title .prb-icon {{ height:2.4em; width:2.4em; }}
}}
</style>
<div class="prb-title">
  <h1><span class="prb-line">🏃 parkrun</span> <br class="prb-br"><span
    class="prb-line">&amp; brunch</span></h1>
  <span class="prb-icon" role="img" aria-label="p&amp;b app icon"><img
    src="{_data_uri(_STATIC / "title-icon-light.jpg", "image/jpeg")}" alt=""><img
    class="prb-dark"
    src="{_data_uri(_STATIC / "title-icon-dark.jpg", "image/jpeg")}" alt=""></span>
</div>""", unsafe_allow_html=True)


# Shrinks the section buttons and pins them to the right margin. Scoped by the
# `st-key-sec-*` class the keyed container emits, so the sidebar's Reload button
# and every other control in the app keep their normal size and layout.
SECTION_CSS = """
<style>
/* Descendant, not child: `help=` wraps the button in a
   `stTooltipHoverTarget` span, so `> button` matched nothing and the buttons
   stayed at Streamlit's 40px default. */
div[class*="st-key-sec-"] [data-testid="stButton"] button {
    /* Streamlit's own min-height is 2.5rem, which kept these at 40px tall
       however little padding they were given — it has to be named. */
    padding: 0.05rem 0.5rem !important;
    min-height: 0 !important;
    height: 1.55rem !important;
    font-size: 0.72rem !important;
    line-height: 1.2 !important;
    border-radius: 0.35rem;
    opacity: 0.72;
    /* Without this the column is sized to the button's MIN-content, which for
       a wrapping label is one letter — "Hide" came out stacked vertically on a
       phone. Nowrap makes min-content the whole word. */
    white-space: nowrap !important;
}
/* Right-align inside the column rather than floating the button: a float is
   out of flow, so the column — sized to its content — collapsed to 24px on a
   phone and squeezed the button to nothing. */
div[class*="st-key-sec-"] [data-testid="stButton"] {
    display: flex;
    justify-content: flex-end;
    width: 100%;
}
/* Both of these, not just the wrapper: Streamlit sizes a button's element
   container to the button, so the wrapper inherited a 45px box and
   "right-aligned" the button inside itself — 56px shy of the margin at 1440.
   Only the two containers inside a section header row are touched. */
div[class*="st-key-sec-"] [data-testid="stElementContainer"] {
    width: 100% !important;
}
div[class*="st-key-sec-"] [data-testid="stButton"] button:hover {
    opacity: 1;
}
/* Streamlit stacks every column below 640px, which put the button under its
   own heading on a phone. `flex-wrap` alone does nothing — the per-column
   min-width is what forces the wrap, so both have to be named. Scoped to the
   section rows by their keyed container, so no other column layout moves. */
@media (max-width: 640px) {
    div[class*="st-key-sec-"] [data-testid="stHorizontalBlock"] {
        flex-wrap: nowrap !important;
    }
    div[class*="st-key-sec-"] [data-testid="stColumn"] {
        min-width: 0 !important;
        flex: 1 1 0 !important;
    }
    div[class*="st-key-sec-"] [data-testid="stColumn"]:last-child {
        flex: 0 0 auto !important;
    }
}
</style>
"""


INVOLVING = "Involving "


def class_matches(cls: str, classification: str) -> bool:
    """Whether a head-to-head's classification passes the classification
    filter: "All", an exact classification, or "Involving <runner>" (tab 3) —
    any head-to-head that runner was ranked in, two-way or three-way."""
    if cls == "All":
        return True
    if cls.startswith(INVOLVING):
        return cls.removeprefix(INVOLVING) in classification.split(" vs ")
    return classification == cls


def apply_filters(df: pd.DataFrame, cls: str = "All", yr=(), se=()) -> pd.DataFrame:
    """Classification is a single choice; years and seasons are lists, empty
    meaning all."""
    if cls != "All":
        # Always a Series mask, never a plain list: on an empty frame `df[[]]`
        # reads as "select no COLUMNS" and the next `df["year"]` raises.
        df = df[df["classification"].map(lambda c: class_matches(cls, c))
                .astype(bool)]
    if yr:
        df = df[df["year"].isin([int(y) for y in yr])]
    if se:
        df = df[df["season_label"].isin(list(se))]
    return df


def h2h_filter_row(prefix: str, by_runner: bool = False):
    """The classification + Year/Season filter row shared by the detail and map
    tabs: three columns, date options scoped to the picked classification.
    `by_runner` adds the "Involving <runner>" choices (tab 3 only).
    Returns the (classification, year, season) selections."""
    c1, c2, c3 = st.columns(3)
    cls = c1.selectbox("Head-to-head classification",
                       CLASS_OPTS_BY_RUNNER if by_runner else CLASS_OPTS,
                       key=f"{prefix}_class")
    yr, se = year_season_filters(apply_filters(h2h, cls=cls), prefix, c2, c3)
    return cls, yr, se


def apply_calendar_click(hit: dict, cells: pd.DataFrame, h2h: pd.DataFrame, *,
                         sel, focus, in_pool: set, filters: tuple) -> bool:
    """Turn one click on the head-to-head calendar into session state.

    Three gestures on one square, in order: select it, focus its week, go back.
    Returns True when something changed and the page should rerun.

    It writes rather than returns because two of the three outcomes are widget
    values, and Streamlit refuses to set a widget's state after that widget has
    been created in the same run — hence `t3_pending`, applied at the top of
    the next one.
    """
    wk = (int(hit["year"]), int(hit["week"]))
    m = cells[(cells["iso_year"] == wk[0]) & (cells["iso_week"] == wk[1])]
    if m.empty:
        return False
    row = m.iloc[0]

    if focus == wk:
        # Third click on the focused square — back to the full view.
        st.session_state.pop("t3_focus", None)
        return True
    if sel is not None and sel in row["occ_keys"]:
        # Second click, on the square already selected: focus it.
        st.session_state["t3_focus"] = wk
        return True

    # First click on a new square: select it, and drop any focus.
    st.session_state.pop("t3_focus", None)
    keys = list(row["occ_keys"])
    # A week can hold two contests. Take the most recent, and prefer one the
    # filters already admit so a click inside the current filter never jumps
    # outside it.
    admitted = [k for k in keys if k in in_pool]
    clicked = (admitted or keys)[-1]
    st.session_state["t3_occ"] = clicked

    cls, yr, se = filters
    crow = h2h[(h2h["run_date"] == clicked[0])
               & (h2h["event_id"] == clicked[1])].iloc[0]
    pending = {}
    if not class_matches(cls, crow["classification"]):
        pending["t3_class"] = crow["classification"]
    # A click outside the chosen years (or seasons) ADDS that year to the
    # selection rather than replacing it — the reader built that set on
    # purpose. Year and season are mutually exclusive, so touching one clears
    # the other exactly as `_clear_other` does.
    cy, cs = str(clicked[0].year), _season_label(clicked[0])
    if yr and cy not in yr:
        pending["t3_year"] = [str(y) for y in years_desc([*yr, cy])]
        pending["t3_season"] = []
    elif se and cs not in se:
        pending["t3_season"] = [*se, cs]
        pending["t3_year"] = []
    if pending:
        st.session_state["t3_pending"] = pending
        st.session_state["t3_from_click"] = True
    return True


def cumulative_firsts(df: pd.DataFrame) -> pd.DataFrame:
    """Per-athlete 1st-place finishes with a running count — one row per winning
    *occasion*, so a same-day double at two events is two rows, each carrying its
    own parkrun. Ties for 1st across athletes each produce a row (in separate
    athlete groups), so both count.

    Columns: athlete_name, run_date, cum_firsts, short_name. Athletes with no 1st
    places have no rows (the caller notes them separately). The caller draws the
    0-baseline start and the step (hv) line up to each athlete's latest 1st.
    """
    firsts = (
        df[df["place_rank"] == 1]
        .sort_values(["athlete_name", "run_date"], kind="stable")
    )
    firsts = firsts.assign(
        cum_firsts=firsts.groupby("athlete_name").cumcount() + 1
    )
    return (
        firsts[["athlete_name", "run_date", "cum_firsts", "short_name"]]
        .reset_index(drop=True)
    )


def _nice_dtick(maxv: int) -> int:
    """Integer y-axis tick spacing that stays readable as the count grows — a
    tick every 1 is fine for small totals but unreadable for large ones."""
    if maxv <= 12:
        return 1
    for step in (2, 5, 10, 20, 25, 50, 100, 200):
        if maxv / step <= 10:
            return step
    return 500


# --------------------------------------------------------------------------- #
# Load
# --------------------------------------------------------------------------- #
try:
    # One cheap version read per rerun; drives the loaders' cache keys so the app
    # auto-picks-up a new pipeline refresh (see data_version).
    _ver = data_version()
    overlap = load_overlap(_ver)
    h2h = load_h2h(_ver)
    targets = load_targets(_ver)
    target_runs = load_target_window_runs(_ver)
    meta = load_data_meta(_ver)
except duckdb.IOException:
    st.error(
        "Could not open the database — something else is holding the lock, "
        "usually DBeaver or a refresh in progress. Close it and reload."
    )
    st.stop()

CLASS_OPTS = ["All"] + class_order(h2h["classification"])
# Tab 3 also offers each runner: every head-to-head they were ranked in.
CLASS_OPTS_BY_RUNNER = (
    ["All"]
    + [INVOLVING + n for n in ATHLETE_COLORS
       if any(n in c.split(" vs ") for c in CLASS_OPTS[1:])]
    + CLASS_OPTS[1:]
)

with st.sidebar:
    st.markdown("### 🏃 parkrun & brunch")
    st.markdown(
        f"**Latest parkrun:** {_fmt_uk_date(meta['latest_parkrun'])}  \n"
        f"**Pipeline last run:** {_fmt_uk_dt(meta['pipeline_last_run'])}  \n"
        f"**App last refreshed:** {_fmt_uk_dt(data_fetched_at(_ver))}"
    )
    st.caption(
        "**Latest parkrun** is the most recent run in the data. **Pipeline "
        "last run** is when the data was last scraped. **App last refreshed** "
        "is when this page last pulled it in. All times UK."
    )
    if st.button("🔄 Reload data"):
        st.cache_data.clear()
        st.rerun()

st.markdown(SECTION_CSS + POPOVER_CLOSE_CSS + RANGE_ROW_CSS,
            unsafe_allow_html=True)

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
    ["🏃 parkrun & brunch", "⚔️ Head-to-head summary", "🔎 Head-to-head detail",
     "📈 Form (target time)", "🗺️ Where they meet", "🤖 What the model guessed"]
)

# =========================================================================== #
# TAB 1 — intro + overlap
# =========================================================================== #
with tab1:
    render_title()
    if section("George, Raju & Duncan", "t1_intro"):
        st.markdown(
            """
    Every Saturday morning, three friends — **George**, **Raju** and **Duncan** —
    lace up for a **parkrun**: a free, timed 5k. Some weeks they line up together;
    other weeks they are scattered across the country chasing new venues. The one
    constant? **Brunch afterwards.** ☕🥐

    This app shows when they run, where their parkruns overlap, and turns every
    shared start line into a **form-adjusted** head-to-head.
            """
        )

    st.divider()
    if section("When do they run?", "t1_when"):
        st.caption(
            "Each square is a week. A coloured square means that person ran at "
            "least one parkrun that week — **hover** or **tap** it for the "
            "dates, parkruns and times. A hatched square "
            f'<img src="{cal.hatch_swatch()}" width="12" height="12" '
            'style="vertical-align:-1px">'
            " is a week run pushing a buggy.",
            unsafe_allow_html=True,
        )
        _cal_runs = cal.load_runs(_ver)
        _cal_weeks = cal.week_frame(_cal_runs)
        _cal_tot = cal.athlete_year_totals(_cal_runs)
        _all_years = years_desc(_cal_weeks["iso_year"])

        # Sized so the two controls sit next to each other rather than at
        # opposite ends of the page: the radio needs about as much room as its
        # two options, and the rest is the year box plus a right-hand spacer.
        _c1, _c2, _ = st.columns([2, 3, 3])
        view = _c1.radio(
            "View", ["Side-by-side", "Individual"], horizontal=True,
            key="t1_calview",
        )
        _pick_years = _c2.multiselect(
            "Year", _all_years, default=[_all_years[0]], key="t1_calyears",
            placeholder="All years",
        )
        _cal_years = sorted(_pick_years) if _pick_years else sorted(_all_years)
        # A gap the reader created by deselecting a year is not a gap in
        # anyone's running, so the "nothing 2020-2025" break rows are drawn
        # only when the whole span is on show.
        _breaks = len(_cal_years) == len(_all_years)

        _svg, _h = (
            cal.render_side_by_side(_cal_weeks, _cal_years, _cal_tot,
                                    breaks=_breaks)
            if view == "Side-by-side"
            else cal.render_individual(_cal_weeks, _cal_years, _cal_tot,
                                       breaks=_breaks)
        )
        # Drawn at its designed cell size and scrolled sideways when it does
        # not fit, rather than squeezed to the window: 53 columns shrunk into a
        # phone is 4.9px a cell, too small to read and far too small to hit.
        # The detail then arrives as a sheet from the bottom of the page for a
        # tap, and as the usual floating label for a mouse.
        cal.embed_svg(cal.unscaled(_svg), _h, scroll_x=True)
        st.caption(
            "**Side-by-side** stacks all three inside each year, so you can "
            "compare who was out when. **Individual** gives each of them their "
            "own grid, starting at their first parkrun. **Years** picks which "
            "years to draw — clear the box to show every one of them.\n\n"
            "The number at the end of each year is parkruns run, with the "
            f"buggy count in brackets ({BUGGY_GLYPH}). It counts parkruns "
            "rather than squares, so a week holding two adds two.\n\n"
            "Weeks run from 1 January — week 1 is 1-7 Jan and every week after "
            "is a fixed 7 days, which leaves 31 December (30-31 in a leap "
            "year) over at the end. That last square is drawn only in the "
            "years it could hold a parkrun. On a narrow window or a phone the "
            "grid scrolls sideways rather than shrinking."
        )

    st.divider()
    if section("Where do they run together?", "t1_together"):
        st.caption(
            "Each number counts occasions they shared — the same parkrun on "
            "the same day. The regions do not overlap, so the middle is the "
            "three of them together and nothing else."
        )

        # venn3 places A top-left, B top-right, C at the bottom: George, Raju,
        # Duncan, the display order (docs/STYLE.md).
        has = {n: f"has_{n.lower()}" for n in ATHLETE_COLORS}   # v_overlap columns
        g, r, d = (overlap[has[n]] for n in ATHLETE_COLORS)
        subsets = (
            int((g & ~r & ~d).sum()),  # George only
            int((~g & r & ~d).sum()),  # Raju only
            int((g & r & ~d).sum()),  # George & Raju
            int((~g & ~r & d).sum()),  # Duncan only
            int((g & ~r & d).sum()),  # George & Duncan
            int((~g & r & d).sum()),  # Raju & Duncan
            int((g & r & d).sum()),  # all three
        )

        col_v, col_b = st.columns([1, 1])
        with col_v:
            fig, ax = plt.subplots(figsize=(5, 5))
            v = venn3(
                subsets=subsets,
                set_labels=tuple(ATHLETE_COLORS),
                set_colors=tuple(ATHLETE_COLORS.values()),
                alpha=0.55,
                ax=ax,
            )
            for text in (v.set_labels or []):
                if text:
                    text.set_fontsize(13)
                    text.set_fontweight("bold")
            # Inlined for the reason `_data_uri` gives: `st.pyplot` serves a
            # /media/ file, which Cloud refuses.
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
            plt.close(fig)
            venn_png = base64.b64encode(buf.getvalue()).decode()
            st.markdown(
                f'<img src="data:image/png;base64,{venn_png}" '
                'style="width:100%" alt="Venn diagram of shared occasions">',
                unsafe_allow_html=True,
            )

        with col_b:
            # Per-athlete "company" breakdown.
            comp_rows = []
            others = {"Raju": ("Duncan", "George"), "Duncan": ("Raju", "George"),
                      "George": ("Raju", "Duncan")}
            for name, (y, z) in others.items():
                hx, hy, hz = overlap[has[name]], overlap[has[y]], overlap[has[z]]
                comp_rows += [
                    {"athlete": name, "category": "Solo", "count": int((hx & ~hy & ~hz).sum())},
                    {"athlete": name, "category": f"With {y}", "count": int((hx & hy & ~hz).sum())},
                    {"athlete": name, "category": f"With {z}", "count": int((hx & hz & ~hy).sum())},
                    {"athlete": name, "category": "With both", "count": int((hx & hy & hz).sum())},
                ]
            comp = pd.DataFrame(comp_rows)
            cmap = {"Solo": "#cfcfcf", "With both": "#444444",
                    **{f"With {n}": c for n, c in ATHLETE_COLORS.items()}}
            # "With both" stacked last (rightmost); George at the top.
            cat_order = ["Solo"] + [f"With {n}" for n in ATHLETE_COLORS] + ["With both"]
            athlete_order = ["Duncan", "Raju", "George"]
            fig2 = px.bar(
                comp, y="athlete", x="count", color="category", orientation="h",
                color_discrete_map=cmap,
                category_orders={"athlete": athlete_order, "category": cat_order},
                title="Each runner's parkrun company", text="count",
            )
            fig2.update_traces(texttemplate="%{text:,}")
            fig2.update_xaxes(tickformat=",d")
            fig2.update_layout(
                xaxis_title="parkruns", yaxis_title=None, legend_title=None,
                margin=dict(t=50, b=0, l=0, r=0),
            )
            show_chart(fig2)

    st.divider()
    keep_widget_state(("t1_pb_runs",))
    if section("Personal bests", "t1_pbs"):
        st.caption(
            "Each runner's fastest parkrun over three periods — all time, "
            "the last 12 months and the last 3 months, the two rolling "
            "windows counted back from the latest refresh and including that "
            "day. The filter narrows those three to regular or buggy runs, for "
            "all three runners alike. Below the line is their most recent run, "
            "whatever the time and whatever the filter."
        )
        # Always exactly one choice: seeded to "all", and `required` stops a
        # click on the lit button from clearing it.
        if st.session_state.get("t1_pb_runs") not in PB_FILTERS:
            st.session_state["t1_pb_runs"] = "all"
        pb_filter = st.segmented_control(
            "Runs", list(PB_FILTERS), format_func=lambda k: PB_FILTERS[k][0],
            key="t1_pb_runs", label_visibility="collapsed", required=True)
        render_personal_bests(load_personal_bests(_ver, pb_filter),
                              list(ATHLETE_COLORS), pb_filter)

    st.divider()
    if section("Milestones", "t1_milestones"):
        render_milestone_matrix(_ver)

    st.divider()
    if section("Different parkruns", "t1_venues"):
        render_venue_matrix(_ver)

# =========================================================================== #
# TAB 2 — head-to-head summary
# =========================================================================== #
with tab2:
    st.header("⚔️ Head-to-head")

    if section("How a head-to-head works", "t2_how", default=False):
        st.markdown(
            """
    A **head-to-head** is any occasion where two or more of them ran the same
    parkrun on the same day.

    As the **personal bests** on the first tab show, they run to very different clocks — their
    best times sit minutes apart. Ranking a shared parkrun by finish time would
    therefore hand the same person the win every week and say nothing about how any
    of them actually ran that day. That is exactly why the head-to-head exists: we
    don't compare raw finish times, we compare **performance against recent form**:

    1. Each runner's **target** is a good day, not a typical one: line up their
       **latest 13 runs** in the **182 days before** the event, fastest first,
       and take the midpoint of the **2nd and 4th-best**, to the nearest
       second (a half second rounds up, the easier way). With fewer runs: 3
       runs use the 2nd and 3rd, 2 the best and 2nd, 1 that run (it needs at
       least one run in those 182 days).
    2. We take the **% difference** between their actual time and that target.
    3. Whoever beat their own form by the most comes **1st** (ties share a place).

    A 3-way where someone has no recent form becomes a 2-way between the other two.

    **Running with a buggy** 🛒 — George and Duncan sometimes run pushing one, which
    costs them time parkrun records nothing about. So each of them has **two**
    targets: one for their runs with the buggy and one for without, and a run is
    always compared against the matching kind — pooling the two would judge a
    buggy run against a time it cannot hit, and flatter the ordinary runs.

    When someone has no runs of the right kind in the 182 days before a race, we
    bridge from the other kind using their buggy **handicap**: George 12%,
    Duncan 5%. George's is measured from his own runs; Duncan's was agreed
    with him, since his runs do not pin one down. Either way the table says
    when a target was bridged, because a bridged target is an estimate rather
    than a measurement.

    This method replaced the median of the last 91 days on 23 Dec 2026, and
    every head-to-head back to 2017 was recalculated with it.

    **Labels can be estimates too** — where a run has not been confirmed by the
    runner, we work it out from the run itself, and correct it when it turns out
    wrong. And because a run's label decides which target it is judged against,
    **labelling an old run can change who won it** — the record below runs from
    2017 to today and is not frozen.
            """
        )

    if section("Current form targets", "t2_targets"):
        st.caption(
            "Each of them on a good day: the midpoint of the 2nd and 4th-best "
            "of their latest 13 runs in the last 182 days, to the nearest "
            "second (a half rounds up). This is the number "
            "a head-to-head is scored against. Open the popover to see the "
            "runs behind it."
        )
        if targets.empty:
            st.info("No current targets yet — run a refresh.")
        else:
            # ONE BOX PER ATHLETE, holding their regular target and its runs,
            # then their buggy target and its runs. Athletes in display order
            # (George, Raju, Duncan), never by target.
            tday = targets["target_day"].iloc[0]
            # The next parkrun day after the last parkrun date: a Saturday, or
            # Christmas / New Year's Day (parkrun_core.target_day).
            st.markdown(f"**Target for {day_label(tday)}**")
            sat_all = load_saturday_targets(_ver)
            mode_runs = load_mode_run_dates(_ver)
            names = [n for n in ATHLETE_COLORS if n in set(targets["athlete_name"])]
            cols = st.columns(len(names))
            for col, name in zip(cols, names):
                g = targets[targets["athlete_name"] == name]
                with col.container(border=True):
                    st.markdown(
                        f"<div style='font-weight:600;font-size:1.05rem;"
                        f"margin-bottom:.35rem'>"
                        f"<span style='color:{ATHLETE_COLORS.get(name, '#888')}'>●</span>"
                        f" {name}</div>",
                        unsafe_allow_html=True,
                    )
                    shown = [(m, g[g["mode"] == m].iloc[0]) for m in ("nonbuggy", "buggy")
                             if (g["mode"] == m).any()]
                    # A label above the time, except on a lone regular target:
                    # an athlete with no buggy runs shows one time and nothing
                    # else, since a label would imply a second target exists.
                    # A buggy target is always labelled — the 🛒 lives there.
                    for i, (mode, row) in enumerate(shown):
                        if i:
                            st.markdown(f"<div style='height:{TGT_GAP}'></div>",
                                        unsafe_allow_html=True)
                        label = (f"With buggy {BUGGY_GLYPH}" if mode == "buggy"
                                 else "Regular" if len(shown) > 1 else "")
                        st.markdown(
                            (stat_label(label) if label else "")
                            + f"<div style='font-size:{TGT_BIG};font-weight:600;"
                            f"font-variant-numeric:tabular-nums;line-height:1.15'>"
                            f"{fmt_time(row['target_seconds'])}</div>"
                            + stat_note(target_change(
                                sat_all[(sat_all["athlete_name"] == name)
                                        & (sat_all["mode"] == mode)], tday,
                                mode_runs.loc[(mode_runs["athlete_name"] == name)
                                              & (mode_runs["mode"] == mode), "run_date"])
                                or "")
                            # Breathing room between the time and its popover.
                            + f"<div style='height:{TGT_GAP}'></div>",
                            unsafe_allow_html=True,
                        )
                        # Counted from the rows the popover lists, so the button
                        # can never promise a different number from the table.
                        n = int(((target_runs["athlete_name"] == name)
                                 & (target_runs["mode"] == mode)).sum())
                        kind = "buggy " if mode == "buggy" else ("regular " if len(shown) > 1 else "")
                        with closable_popover(f"{fmt_n(n)} {kind}runs behind it",
                                              key=f"t2_runs_{name}_{mode}",
                                              width="stretch"):
                            st.markdown(f"**{name} — the {fmt_n(n)} {kind}runs behind "
                                        f"the {fmt_time(row['target_seconds'])} target**")
                            _render_window_runs(target_runs, name, mode, tday)

    st.divider()
    if section("Latest head-to-head", "t2_latest"):
        pick = st.selectbox("Head-to-head classification", CLASS_OPTS, key="t2_class")
        latest_pool = apply_filters(h2h, cls=pick)
        if latest_pool.empty:
            st.info("No head-to-heads match that classification.")
        else:
            latest_date = latest_pool["run_date"].max()
            occ = latest_pool[latest_pool["run_date"] == latest_date]
            occ = occ[occ["event_id"] == occ.iloc[0]["event_id"]]
            render_occasion(occ)

    st.divider()
    if section("Head-to-head record", "t2_record"):
        st.caption(
            ("Showing **every head-to-head**." if pick == "All"
             else f"Showing **{pick}**, chosen above.")
            + " Filter by year *or* season — the two are alternatives, so "
              "picking one clears the other."
        )
        fc1, fc2 = st.columns(2)
        yr, se = year_season_filters(apply_filters(h2h, cls=pick), "t2", fc1, fc2)
        summ = apply_filters(h2h, cls=pick, yr=yr, se=se)

        if summ.empty:
            st.info("No head-to-heads in that year or season.")
        else:
            # 3rd place only exists in a 3-way contest, so only show it when the
            # 3-athlete head-to-head (2 "vs") or "All" is selected; a 2-way has none.
            show_third = pick == "All" or pick.count(" vs ") >= 2
            places = ["1st", "2nd", "3rd"] if show_third else ["1st", "2nd"]

            board = (
                summ.assign(place=summ["place_rank"].clip(upper=3))
                .pivot_table(index="athlete_name", columns="place", values="event_id",
                             aggfunc="count", fill_value=0)
                .rename(columns={1: "1st", 2: "2nd", 3: "3rd"})
                .rename_axis(index="Athlete", columns=None)
            )
            for c in places:
                if c not in board.columns:
                    board[c] = 0
            board = board[places].sort_values("1st", ascending=False)

            tidy = board.reset_index().melt(
                id_vars="Athlete", var_name="Place", value_name="count"
            )
            fig3 = px.bar(
                tidy, x="Athlete", y="count", color="Place", barmode="group",
                color_discrete_map=PLACE_COLORS,
                category_orders={"Place": places, "Athlete": list(board.index)},
                text="count",
            )
            fig3.update_traces(texttemplate="%{text:,}")
            fig3.update_yaxes(tickformat=",d")
            fig3.update_layout(xaxis_title=None, yaxis_title="head-to-heads",
                               legend_title=None, margin=dict(t=10, b=0, l=0, r=0))
            show_chart(fig3)

            # How many of each placing were run with the buggy, in the same form as
            # the map tooltips: "83 (5 🛒)". The chart keeps the plain counts — a
            # bar cannot carry the split, and a second series would imply buggy and
            # regular placings are alternatives rather than a subset.
            shown = board
            if "is_buggy" in summ.columns and summ["is_buggy"].any():
                bug = (
                    summ[summ["is_buggy"]]
                    .assign(place=lambda d: d["place_rank"].clip(upper=3))
                    .pivot_table(index="athlete_name", columns="place",
                                 values="event_id", aggfunc="count", fill_value=0)
                    .rename(columns={1: "1st", 2: "2nd", 3: "3rd"})
                    .rename_axis(index="Athlete", columns=None)
                    .reindex(index=board.index, columns=places, fill_value=0)
                )
                shown = board.astype(str)
                for c in places:
                    shown[c] = [
                        f"{fmt_n(t)} ({fmt_n(b)} {BUGGY_GLYPH})" if b else fmt_n(t)
                        for t, b in zip(board[c], bug[c])
                    ]
            st.dataframe(shown, width="stretch")

            st.divider()
    if section("Win/loss streaks", "t2_streaks"):
        st.caption(
            "Each runner's current run of wins or losses, and their best ever "
            "winning run. One row per runner; one column per company — any "
            "head-to-head, each one-on-one, and the three-way. A cell gives "
            "the current streak and the date it began, then the longest "
            "winning streak in the same company and the months it spanned. "
            "Green is a winning streak, red a losing one; the deeper the "
            "colour, the longer the streak, measured against the longest in "
            "the grid. **LIVE** means the current streak is that runner's "
            "record, so it runs to now. A win is 1st place; 2nd or 3rd is a "
            "loss, and a dead heat for 1st is a win for both. Counted over "
            "every head-to-head — the classification and year/season choices "
            "above do not apply. A hatched cell is a runner against themselves."
        )
        render_streak_heatmap(h2h, list(ATHLETE_COLORS))

    # ----- cumulative 1st-place finishes over the selected period ----- #
    st.divider()
    if section("Cumulative 1st-place finishes", "t2_trend"):
            if pick == "All":
                st.info(
                    "Pick a head-to-head classification above to see its "
                    "1st places add up over time."
                )
            else:
                period = period_text(yr, se)
                st.caption(
                    f"Running total of 1st places in **{pick}** over "
                    f"**{period}**. A shared 1st counts for both of them."
                )
                trend = cumulative_firsts(summ)
                pstart = summ["run_date"].min()

                fig4 = go.Figure()
                no_wins = []
                for name in [n for n in ATHLETE_COLORS if n in set(summ["athlete_name"])]:
                    w = trend[trend["athlete_name"] == name].sort_values("run_date")
                    color = ATHLETE_COLORS.get(name, "#888888")
                    if w.empty:
                        no_wins.append(name)
                        continue
                    # step line from a 0 baseline at the period start (no marker at 0)
                    fig4.add_trace(go.Scatter(
                        x=[pstart, *w["run_date"]], y=[0, *w["cum_firsts"]],
                        mode="lines", line_shape="hv", line=dict(color=color),
                        name=name, legendgroup=name, hoverinfo="skip",
                    ))
                    # markers only on real 1st places; hover names the winning parkrun
                    fig4.add_trace(go.Scatter(
                        x=w["run_date"], y=w["cum_firsts"], mode="markers",
                        marker=dict(color=color, size=8),
                        name=name, legendgroup=name, showlegend=False,
                        customdata=w[["short_name"]].to_numpy(),
                        hovertemplate=(
                            f"<b>{name}</b><br>"
                            "1st places: %{y}<br>"
                            "Date: %{x|%d/%m/%y}<br>"
                            "parkrun: %{customdata[0]}"
                            "<extra></extra>"
                        ),
                    ))

                if fig4.data:
                    fig4.update_yaxes(
                        dtick=_nice_dtick(int(trend["cum_firsts"].max())),
                        rangemode="tozero", tickformat=",d", title="cumulative 1sts",
                    )
                    fig4.update_layout(legend_title=None, hovermode="closest",
                                       margin=dict(t=10, b=0, l=0, r=0))
                    show_chart(fig4)
                    for name in no_wins:
                        st.markdown(f"_{name} has no 1st-place finishes in this selection._")
                else:
                    st.info(f"No 1st places in **{pick}** over that period.")

# =========================================================================== #
# TAB 3 — head-to-head detail
# =========================================================================== #
with tab3:
    st.header("🔎 Head-to-head detail")
    # Hiding "Choose a head-to-head" stops drawing its filters, and Streamlit
    # then drops their values — the result below jumped to the newest contest.
    keep_widget_state(("t3_class", "t3_year", "t3_season"))

    # A click on the calendar cannot write to the filter widgets directly —
    # Streamlit refuses to set a widget's state after that widget has been
    # created in the same run. So the click stashes what it wants here and
    # reruns, and the change is applied before the widgets exist.
    _pending = st.session_state.pop("t3_pending", None)
    if _pending:
        st.session_state.update(_pending)

    show_pick = section("Choose a head-to-head", "t3_pick")

    # Everything below is computed whether or not the picker is on screen: the
    # result section needs the selection, and hiding the controls must not also
    # hide what they last chose.
    pick3, yr3, se3 = (h2h_filter_row("t3", by_runner=True) if show_pick
                       else (st.session_state.get("t3_class", "All"),
                             st.session_state.get("t3_year", []),
                             st.session_state.get("t3_season", [])))
    pool = apply_filters(h2h, pick3, yr3, se3)

    cells = cal.h2h_calendar_frame(h2h)
    in_pool = set(zip(pool["run_date"], pool["event_id"]))

    # Changing a filter re-selects the most recent contest that matches it, and
    # drops any single-week focus — a filter change is a move away from the one
    # week you were looking at. The exception is a filter the calendar itself
    # moved: a click has just said exactly which contest it wants, and
    # re-selecting the newest would throw that away in the same breath.
    _fkey = (pick3, tuple(yr3), tuple(se3))
    if st.session_state.get("t3_filters") != _fkey:
        st.session_state["t3_filters"] = _fkey
        if not st.session_state.pop("t3_from_click", False):
            st.session_state.pop("t3_occ", None)
            st.session_state.pop("t3_focus", None)

    sel = st.session_state.get("t3_occ")
    if sel is not None:
        sel = tuple(sel)
        if sel not in set(zip(h2h["run_date"], h2h["event_id"])):
            sel = None

    # Focus: a second click on the already-selected square narrows everything
    # to that one week. `focus` is (iso_year, iso_week) or None.
    focus = st.session_state.get("t3_focus")
    focus = tuple(focus) if focus else None
    focus_row = None
    if focus is not None:
        m = cells[(cells["iso_year"] == focus[0]) & (cells["iso_week"] == focus[1])]
        if m.empty:
            focus, st.session_state["t3_focus"] = None, None
        else:
            focus_row = m.iloc[0]

    if focus_row is not None:
        # The week's own contests, still honouring the filters — a click can
        # only focus a week the filters already admit, so this is never empty.
        wk = [k for k in focus_row["occ_keys"] if k in in_pool] \
             or list(focus_row["occ_keys"])
        scope = h2h[[k in set(wk) for k in zip(h2h["run_date"], h2h["event_id"])]]
        if show_pick:
            c1, c2 = st.columns([4, 1])
            c1.info(
                f"Showing the week of "
                f"**{focus_row['occ_keys'][0][0]:%-d %b %Y}** — "
                f"{fmt_n(len(wk))} head-to-head{'s' if len(wk) != 1 else ''}. "
                "Tap that square again to go back to all weeks."
            )
            if c2.button("Show all weeks", key="t3_unfocus"):
                st.session_state.pop("t3_focus", None)
                st.rerun()
    else:
        scope = pool

    occ = None
    if scope.empty:
        if show_pick:
            st.info("No head-to-heads match those filters. Pick a square on "
                    "the calendar below and the filters will move to it.")
    else:
        occasions = (
            scope[["run_date", "event_id", "short_name", "classification"]]
            .drop_duplicates()
            .sort_values("run_date", ascending=False)
        )
        labels = {
            f"{r.run_date:%Y-%m-%d} — {r.short_name} ({r.classification})":
            (r.run_date, r.event_id)
            for r in occasions.itertuples()
        }
        keys = list(labels)
        # Sorted newest-first, so index 0 IS the most recent match — which is
        # what an unset or filtered-away selection falls back to.
        idx = next((i for i, k in enumerate(keys) if labels[k] == sel), 0)
        if show_pick:
            choice = st.selectbox(f"Head-to-head ({fmt_n(len(labels))} found)", keys,
                                  index=idx)
            # The dropdown comes before the calendar, so its value drives the
            # highlight in the same run — no rerun, and the box cannot lag.
            sel = labels[choice]
        else:
            sel = labels[keys[idx]]
        st.session_state["t3_occ"] = sel
        occ = scope[(scope["run_date"] == sel[0]) & (scope["event_id"] == sel[1])]

    if show_pick:
        # Focused: only the focused square is lit. Otherwise the filters dim,
        # and every week is still drawn, so a dimmed square remains the way out.
        if focus is not None:
            lit = {focus}
        else:
            lit = {(int(r.iso_year), int(r.iso_week))
                   for r in cells.itertuples()
                   if any(k in in_pool for k in r.occ_keys)}

        # The box goes on the week holding the selected contest, not on the
        # contest — the drawing is week-grained.
        sel_week = None
        if sel is not None:
            m = cells[[sel in k for k in cells["occ_keys"]]]
            if not m.empty:
                sel_week = (int(m.iloc[0]["iso_year"]),
                            int(m.iloc[0]["iso_week"]))

        _cal_svg, _cal_h = cal.render_h2h_calendar(
            cells, sorted(cells["iso_year"].unique()), "Winner's colour",
            lit=lit, selected=sel_week, clickable=True,
            # Both tallies are counted off `pool`, so they say what the filters
            # currently select — the same set the lit squares show.
            win_totals=cal.h2h_win_totals(pool), standings="legend",
            year_wins=cal.h2h_year_wins(pool), year_style="Share bar",
        )
        # Same treatment as tab 1: drawn at its designed size and swiped when
        # it does not fit, so a cell stays a square you can hit with a thumb.
        hit = cal.svg_component(cal.unscaled(_cal_svg), _cal_h, key="t3_cal")
        st.caption(
            "Every head-to-head in one place — one square per week they raced "
            "each other, coloured by who won it. Winning here means beating "
            "your own form target by the most, not finishing first.\n\n"
            "A square can stand for more than one parkrun. **A square split "
            "into two colours means two winners that week**: either a single "
            "head-to-head that ended level, or two head-to-heads taken by "
            "different people.\n\n"
            "The bar at the end of each year is that year's wins, split "
            "between them and hatched over the share won pushing a buggy, "
            "with the number of wins beside it. Both it and the totals "
            "underneath count only what the filters select.\n\n"
            "Tap or click a square to select it, and again to narrow the list "
            "to just that week; a third time goes back. Squares the filters "
            "exclude are faded but still work, and a filter only moves if it "
            "would otherwise hide what you picked."
        )

        # The component returns its last value on every rerun, so the click
        # counter is what says whether this is a NEW click or the same one
        # coming round again. It is also what makes a second click on the same
        # square visible at all — that gesture is the one that focuses it.
        if hit and hit.get("seq") != st.session_state.get("t3_cal_seq"):
            st.session_state["t3_cal_seq"] = hit["seq"]
            if apply_calendar_click(hit, cells, h2h, sel=sel, focus=focus,
                                    in_pool=in_pool, filters=(pick3, yr3, se3)):
                st.rerun()

    st.divider()
    if section("The result", "t3_result"):
        if occ is None:
            st.info("Nothing selected yet — open **Choose a head-to-head** "
                    "above and pick one.")
        else:
            render_occasion(occ, victory=True)

# =========================================================================== #
# TAB 4 — form (target time by Saturday)
# =========================================================================== #
with tab4:
    st.header("📈 Target time by Saturday")
    st.caption(
        "Each runner's form target on every Saturday, Christmas Day and New "
        "Year's Day — the midpoint of the 2nd and 4th-best of their latest 13 "
        "runs in the 182 days before it, to the nearest second (a half rounds up); the same target a head-to-head is "
        "scored against (back to 2017, though it was introduced on 23 Dec "
        "2026). Each line ends at the next parkrun. Higher is faster, and a "
        "break in the line is a stretch with no runs behind it."
    )
    sat = load_saturday_targets(_ver)
    if sat.empty:
        st.info("No form targets yet — run a refresh.")
    else:
        fc1, fc2 = st.columns(2)
        yr, se = year_season_filters(sat, "t4", fc1, fc2)
        st.caption(
            "Filter by year *or* season. Click a name in the legend to hide "
            f"that line — a runner's regular and {BUGGY_GLYPH} lines are "
            "separate entries — and the axes rescale to whatever is left."
        )
        sat_f = apply_filters(sat, cls="All", yr=yr, se=se)

        if sat_f.empty:
            st.info("No form targets in that year or season.")
        else:
            plot_df = _gap_filled_saturdays(sat_f)
            # One line per (athlete, mode): solid without a buggy, dotted with.
            # No phantom buggy trace for an athlete who has never used one —
            # the view's `n_window >= 1` filter already dropped those rows.
            has_modes = "mode" in plot_df.columns and (plot_df["mode"] == "buggy").any()
            line_kw = dict(
                line_dash="mode",
                line_dash_map={"nonbuggy": "solid", "buggy": "dot"},
            ) if has_modes else {}
            fig = px.line(
                plot_df, x="run_date", y="target_seconds", color="athlete_name",
                color_discrete_map=ATHLETE_COLORS,
                category_orders={
                    "athlete_name": list(ATHLETE_COLORS),
                    "mode": ["nonbuggy", "buggy"],
                },
                custom_data=(["target_fmt", "n_window", "mode"] if has_modes
                             else ["target_fmt", "n_window"]),
                labels={"run_date": "", "target_seconds": "target time",
                        "athlete_name": ""},
                **line_kw,
            )
            fig.update_traces(
                connectgaps=False,
                hovertemplate=(
                    "<b>%{fullData.name}</b><br>"
                    "Date: %{x|%d/%m/%y}<br>"
                    "Target: %{customdata[0]}<br>"
                    "runs in window: %{customdata[1]:.0f}"
                    "<extra></extra>"
                ),
            )
            if has_modes:
                # px names a combined trace 'Duncan, buggy'; say it in words.
                # px already gives every line its own legendgroup, so a
                # legend click hides that line alone — a runner's regular and
                # buggy lines separately. Do not regroup them per athlete.
                def _rename(tr):
                    name, _, mode = tr.name.partition(", ")
                    tr.name = name + (f" {BUGGY_GLYPH}" if mode == "buggy" else "")
                fig.for_each_trace(_rename)
                st.caption(
                    f"A dotted line is the target for runs **with the "
                    f"buggy** {BUGGY_GLYPH}. Where a runner has both, they "
                    f"had runs of each kind in the same 182 days."
                )
            # y-axis tick labels as mm:ss at 2-minute steps; autorange on both axes
            # so hiding an athlete via the legend rescales to those still shown.
            lo = int(sat_f["target_seconds"].min() // 120 * 120)
            hi = int(math.ceil(sat_f["target_seconds"].max() / 120) * 120)
            tickvals = list(range(lo, hi + 1, 120))
            fig.update_yaxes(tickvals=tickvals,
                             ticktext=[fmt_time(v) for v in tickvals],
                             title="target time", autorange="reversed")
            fig.update_xaxes(autorange=True)
            fig.update_layout(legend_title=None, hovermode="closest",
                              margin=dict(t=10, b=0, l=0, r=0))
            show_chart(fig)

# =========================================================================== #
# TAB 5 — where they meet, what each has run, where to go next
# =========================================================================== #
# Layout in where_next.py; only the shared head-to-head filter row lives here.
# It replaced the head-to-head-only map that held this position until 1 Oct
# 2026, whose pies are now its head-to-head view.
with tab5:
    st.header("🗺️ Where they meet — and where next")
    # Two views, each with only its own filters: the head-to-head map keeps
    # the classification / year / season row; the planner has its own.
    # Each view's filters are off screen while the other shows, so keep them —
    # bar the clear button and the maps, whose values cannot be set.
    keep_widget_state(("t5_",), skip=PLANNER_SKIP_KEYS)
    if view_toggle() == "Head-to-heads":
        pick5, yr5, se5 = h2h_filter_row("t5")
        render_h2h_view(_ver, None if pick5 == "All" else
                        apply_filters(h2h, cls=pick5, yr=yr5, se=se5))
    else:
        render_planner(_ver, h2h)


# =========================================================================== #
# TAB 6 — what the buggy estimator guessed, per run
# =========================================================================== #
# Layout lives in estimator_tab.py, following the buggy_handicap/method_impact
# convention: this file is already ~1,740 lines and docs/DEV.md's deferred
# refactor #4 wants its loaders lifted out, not added to.
with tab6:
    render_estimates(_ver)
