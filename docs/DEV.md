# Local development

How to make changes and preview them in a browser **without touching the live /
deployable version**.

## What "live" means here

There is no hosted preview (a deliberate choice). "Live" is the
**`main` branch** plus the tracked, deployable **`data/parkrun_snapshot.duckdb`**.
Local development is isolated from both:

| Concern | Isolation mechanism |
|---|---|
| Code changes | Work on the **`dev`** branch (or a feature branch), never `main`. |
| Data / experiments | The app runs against **`data/parkrun_dev.duckdb`** — a gitignored, parkrun-only copy of the snapshot. The tracked snapshot and the personal-finance dev DB are never written. |

## Run it

```bash
./scripts/run_local.sh
```

On first run this creates `data/parkrun_dev.duckdb` from the snapshot, activates
the project venv, and opens the app at http://localhost:8501. The app is
read-only, so previewing never mutates any database.

To point at a different DB (e.g. the full dev DB for the freshest data — it holds
`personal_finance` too, but the app only reads the `parkrun` schema):

```bash
PARKRUN_DB=~/Documents/duckdb/my_database.duckdb ./scripts/run_local.sh
```

## Refreshing the dev data

`data/parkrun_dev.duckdb` is a throwaway copy. To reset it to the current
snapshot, just delete it — the next `./scripts/run_local.sh` recreates it:

```bash
rm data/parkrun_dev.duckdb
```

A **new view** (e.g. `v_saturday_targets`) is defined once in the pipeline's
`ensure_views()`, then materialised into this dev DB by running that function
against it:

```bash
python -c "import duckdb, parkrun_pipeline as p; p.ensure_views(duckdb.connect('data/parkrun_dev.duckdb'))"
```

`build_snapshot()` also re-runs `ensure_views()`, so the view is folded into the
tracked snapshot on the next `python parkrun_pipeline.py snapshot` (for release).

## The estimates, and tab 6

`parkrun.model_estimates` holds what the estimator said about each run —
`is_buggy`, `p`, `confidence`, `n_train`, `half_life`, plus `status`
(`scored` | `unfittable`) and `basis` (`backfill` | `live`). Tab 6
(`estimator_tab.py`) shows it beside the label.

**A fresh dev DB has none.** Seeding brings across whatever the snapshot
carries, so a DB seeded from an older snapshot logs `model_estimates absent
from snapshot — seeded empty` and tab 6 renders its empty state. Fill it:

```bash
PARKRUN_PIPELINE_DB=data/parkrun_dev.duckdb \
  python parkrun_pipeline.py estimates --backfill
```

~33s for the 103 runs in scope (a buggy athlete's runs on or after their first
buggy-labelled one), at ~0.32s a run. **Idempotent** — the insert is an
anti-join, so a second run writes nothing and `--backfill` changes only the
`basis` value recorded and the log line. The refresh calls the same function
with no flag, which is why the subcommand exists at all: it puts that one-off
cost somewhere you can watch it rather than inside a Saturday cron.

Three things worth knowing before touching this:

* **Write-once, deliberately.** Nothing recomputes a stored row. That is what
  makes a later hand correction non-destructive — the correction rewrites
  `run_modes` and loses the model's confidence, while the estimate survives
  beside the corrected truth. If you want a run re-scored you must delete its
  row first, and you should be clear why you want to destroy a record.
* **It is not on `run_modes`, and must not move there.** `run_modes` cannot be
  rebuilt from anything; its guarantee is that no automated path is *capable*
  of changing an existing label, because no such UPDATE exists.
  `tests/test_buggy_estimator.py::test_nothing_updates_run_modes_but_the_source_migration`
  asserts exactly that, by reading the pipeline's source. If you add an
  `UPDATE {SCHEMA}.run_modes SET ...` for anything but the source rename, that
  test is what will stop you, and it is right to.
* **The estimator only runs in the pipeline.** `estimator_tab.py` imports no
  `buggy_estimator` and no scipy — the tab is a plain SELECT. Keep it that
  way: scoring on a page load would put a ~30s fit in front of a reader.

A stale dev DB is the trap here. One seeded before 5 Sep 2026 still has 681
`rule` rows where the current snapshot has them as `user`, and `rule` never
trains — so the backfill starves and reports a dozen spurious `unfittable`
rows. If the unfittable count is anything but **2** (each athlete's frontier
run, which has one class behind it), the DB is stale, not the model broken.
Delete it and re-seed.

## Tab 5 and the travel data

Tab 5 ("Where they meet", `where_next.py`) was built as a trial tab 7 and
replaced the old head-to-head-only map in fifth position on 1 Oct 2026; its
widget keys are `t5_*`. A toggle switches between the planner (the default)
and the head-to-head view. The markers are settled (30 Sep 2026): "Row, lit" lamps with a top-25 number
inside the housing, and a black circle for a parkrun none of them has run.
Driving times come from OpenRouteService only (chosen 30 Sep 2026; see
`parkrun_travel.py` for why OSRM was dropped). No dev-only selectors remain:
the filters sit behind a "⚙️ Filters" button, and runners left out of the
ranking are grey and italic on the map and in the table. A tapped marker on a
touch screen opens the bottom sheet; a mouse gets a tooltip. Test phone
behaviour with Playwright's `is_mobile=True, has_touch=True` (and an iPhone
`user_agent=`), or on a phone via the LAN URL `streamlit run` prints.

Drive times come from `parkrun.travel_times`. Every refresh tops it up, and
the deploy snapshot ships it. A seeded dev DB gets the snapshot's rows; to
route into one yourself:

```bash
# once: the homes file, OUTSIDE the repo (chmod 600)
#   ~/.config/parkrun/homes.csv  ->  athlete_id,latitude,longitude
# once: the ORS key, also outside the repo (chmod 600)
#   ~/.config/parkrun/ors_key  (or the ORS_API_KEY env var)
#   free account at openrouteservice.org -> dashboard -> Request a token

PARKRUN_PIPELINE_DB=data/parkrun_dev.duckdb \
  python parkrun_pipeline.py travel          # ~11s: 6 requests (2 per home, ≤500 places each)
```

* **Incremental.** A second run routes nothing. It routes a pair only when that
  pair has no row, or when the event has moved more than 200 m since it was
  routed. `--athlete ID --force` re-routes one athlete who has moved.
* **Shipped, from neighbourhood centroids.** `travel_times` is in
  `SNAPSHOT_TABLES` (since 1 Oct 2026). It holds no origin, only results and
  the *event's* coordinates; `tests/test_where_next.py` asserts both. The
  centroids live in `~/.config/parkrun/homes.csv`, never in git.
* **In every refresh** (`apply_travel_times`, first in `_finalize`). It is
  non-fatal and logs nothing coordinate-shaped. `PARKRUN_TRAVEL=off` skips
  it. A machine with no homes file or no ORS key skips it quietly.
* **A running app notices a `travel` run by itself.** `load_travel` is keyed on
  `travel_version()` (row count and latest `routed_at`), not on `data_version`,
  which only watches results and labels.
* **What is routed** is `parkrun_core.routable`: mainland GB plus a Europe
  box (since 2 Oct 2026, adopted from `adhoc/drive_distances`). ORS's matrix
  endpoint cannot avoid ferries, and the OSRM demo server tried first
  rejected `exclude=ferry` ("Exclude flag combination is not supported"). Both
  fold a ferry into the time without saying so — so rather than excluding
  crossings, the app flags them: `parkrun_core.crosses_water` is anything but
  a UK parkrun that `is_mainland` (named boxes). Country 97 also contains the
  Falklands, St Helena, Cayman and Gibraltar, and `is_mainland` alone says
  yes to Dublin, which is why the country test comes first. The tests pin
  the awkward neighbours (Lymington, Dunoon, Crinan, Skye).
* **The planner's markers are built in the browser** (`JsMarkers`). ~2,400
  folium Markers would be several MB of generated script. Instead, one compact
  point list is sent and each distinct icon is defined once (eight done-patterns,
  plus one per recommendation number). Tooltip strings are built in Python,
  with every name HTML-escaped, and inlined through `_js`, which writes every
  `<` as `\u003c` so no parkrun name can end or confuse the script block.
* A **seeded** dev DB has no travel rows, because seeding copies the snapshot.
  Re-run `travel` after re-seeding.

## Promoting to "live"

When a change is ready: commit on `dev`, merge to `main`, and (if the change
touched the data model/views) regenerate `data/parkrun_snapshot.duckdb` via
`python parkrun_pipeline.py snapshot` so the deployable snapshot matches.

## The streaks bench

`streaks_proto.py` on **port 8504**, dev-only, imported by nothing:

```bash
PARKRUN_DB=data/parkrun_dev.duckdb streamlit run streaks_proto.py --server.port 8504
```

Four ways to draw the win/loss streaks — scorecards, diverging bars, a
timeline, a heatmap — one per tab plus an "All four" tab, every one fed by the
same `streaks.win_streaks()` that tab 2 uses, so they can differ only in how
they draw. The "Stress-test long names" switch swaps in long athlete names to
show what wraps; `?embed=true&embed_options=light_theme` shows light mode.
The **heatmap** was chosen (3 Oct 2026) and is what tab 2 ships. The bench
stays while that choice might be revisited; delete it after — the app does not
import it.

## The calendar bench

`calendar_proto.py` on **port 8503**, dev-only, imported by nothing:

```bash
PARKRUN_DB=data/parkrun_dev.duckdb streamlit run calendar_proto.py --server.port 8503
```

It draws the same calendars the app does, from the same `parkrun_calendar.py`,
with every alternative side by side: the five head-to-head colour schemes, the
three phone layouts, and the five per-year tally treatments crossed with the
three places the standings can sit. The app ships one of each; this is where
the choice gets made by looking rather than arguing, and where the rejected
ones stay visible. It also carries the data checks (822 athlete-weeks, 206
contests over 205 weeks, the two split cells) — a mismatch there means the
frames are wrong, not that the drawing is.

Add `--server.address 0.0.0.0` and open `http://<your-LAN-IP>:8503` to judge the
phone layouts on an actual phone, which is the only way to judge them.

Delete the file once those choices stop being revisited; the app will not
notice.

**Streamlit does not reload an imported module.** Editing `parkrun_calendar.py`
and refreshing the browser shows the *old* drawing — the file watcher reruns the
script, not its imports. Restart the server. This has looked like "my change did
nothing" twice; it is not a caching bug in the app.

## The label-impact app (dev-only)

Two tabs, two questions about the hand-written labels:

| Tab | Module | Question |
|---|---|---|
| What the buggy costs | `buggy_handicap.py` | how much slower is a buggy run? |
| What labelling changed | `method_impact.py` | what did labelling do to the record? |

**Dev-only**, at `localhost:8502` (`label_impact.py`) — the hosted copy at
`/buggy-handicap` (`handicap_page.py`) was removed on 8 Oct 2026. Started by:

```bash
PARKRUN_LABEL_AUDIT=1 ./scripts/run_local.sh
```

which runs the real app on `:8501` and `label_impact.py` on `:8502`
(`PARKRUN_PORT` / `PARKRUN_LABEL_PORT` to move them). It is layout only over
the two shared modules, driven against an isolated dev DB.

### What the buggy costs

For every athlete with a buggy label: the runs between their first and last
buggy run, split by mode, with mean/SD/median, density curves over a rug of the
real runs, and three estimates — the raw difference in means, the same-course
estimate (course fixed effects, which keeps only courses run both ways), and the
same with a linear form-drift term. It recommends a value only when the
estimates agree in sign, the raw interval clears zero, and there are at least 8
buggy runs; otherwise it says hold the default, and why. Nothing is hardcoded:
correct a label and every number moves.

Runs beyond Q3 + 3·IQR are set aside and listed. Three IQRs, not the usual 1.5,
because a parkrun field legitimately contains slow days — only a run that is not
a race at all should fall out.

### What labelling changed

The live head-to-head against `v_head_to_head_legacy` — the frozen pre-buggy
method (one pooled 91-day median, no mode split, no handicap bridge). Per
occasion it reports whether the winner, the places, the ranked roster or just
the margin moved, and stacks the old and new victory charts on a shared x-axis
for whichever contest you pick. Two checkboxes filter it — what changed, and
what used the handicap bridge — ANDed rather than exclusive, because "a bridged
target that changed the result" is the cell worth looking at.

**These are retired numbers.** From 2 Sep to 8 Oct 2026 the legacy views
shipped in the deploy snapshot so the hosted `/buggy-handicap` page could show
this tab. With that page removed they are dev-only again (`run_local.sh` under
`PARKRUN_LABEL_AUDIT=1`), and `ensure_legacy_views` lost its `force` bypass.
What guards against misreading them is still the framing — the tab title, the
`Old winner` / `New winner` columns, the docstring in `method_impact.py`.

`run_local.sh` still builds the views into a dev DB under
`PARKRUN_LABEL_AUDIT=1`, because `pipeline seed` copies tables and rebuilds
views from `ensure_views` alone. They are **not** built into the source of
truth. If they are missing, the tab says so and returns — never `st.stop()`,
which would take the other tab down with it.

**A `Lost` occasion should be impossible** — the bridge only ever makes *more*
contests rankable — and one is called out in red if it appears.

Historical note: while `run_modes` was empty this tab had to report every
occasion `Unchanged`. That was the zero-label equivalence check as a live page,
and it is spent — the confirmed buggy labels ended it, which is what the tab now
exists to show.

scipy is pinned in `requirements.txt`, in the pipeline section, for the
estimator (`buggy_estimator.py`). The refresh only warns if it is missing, so
the estimator would stop labelling runs without failing anything. No hosted
module imports it since `/buggy-handicap` was removed (8 Oct 2026);
`buggy_handicap.py` still needs it, for the dev-only `label_impact.py`.
Streamlit Cloud installs it anyway, because there is one requirements file.

## Fake labels — removed

There was a `scripts/dev_fake_labels.py` that fabricated plausible buggy labels
so the buggy-mode UI had something to show before the real ones existed. It
labelled runs that were slow relative to each athlete's trailing form, and
marked a quarter of them `estimated` so the old `🛒 (est.)` marker could be
seen on screen.

Both reasons are spent. The review sheet came back on 2 Sep 2026, so the deploy
snapshot now ships **161 real labels, 37 of them buggy** — a dev DB seeded from
it has plenty for the UI to render. And the `(est.)` marker was deleted rather
than wired up: an estimate is checked in the database (`docs/DATA.md`), not read
off the page.

It is not worth reviving to test the estimator, either. It planted "slow
relative to form" as its buggy signal, which is close to what the estimator
looks for, so a model tested against it would score well for circular reasons.
The walk-forward over real labels is the honest measure. Recover it from git
history if some future need proves otherwise.

## Tests

```bash
python -m pytest tests # from the repo root — 254 cases (without `tests`, 10 more from adhoc/), 40-75s (bare `pytest` misses the repo on sys.path)
pytest -q tests/test_buggy_estimator.py
pytest -q tests/test_calendar.py       # fast: no model fitting
pytest -q tests/test_where_next.py     # fast: planner, markers, routable/crossings, travel
pytest -q tests/test_streaks.py        # fast: win/loss streaks
pytest -q tests/test_milestones.py tests/test_milestone_matrix.py tests/test_venue_matrix.py
pytest -q tests/test_ui.py             # zoom lock, stat slots, conventions, one app smoke run
```

**pytest is a dev tool, deliberately not in `requirements.txt`** — same
convention as `openpyxl` for the review sheet and `fontTools` for the retired
SVG logos. The
hosted app must stay deployable without it. Install it into the project venv:

```bash
pip install pytest
```

`tests/test_buggy_estimator.py` needs no database — every case builds its own
frame. The ones worth knowing about, because they encode decisions rather than
mechanics:

* **causality** — appending a later run must leave every earlier row's features
  byte-identical. This is the property the whole walk-forward rests on; break it
  and the model quietly scores itself using answers it could not have had.
* **`rule` rows never train** — a `rule` row records what a rule dictates, not
  what anyone observed (`CLAUDE.md`'s three-source rule). They *are* still used
  for features: a real run with a real time belongs in a form window whoever
  labelled it.
* **effective positives ignores class balancing** — balancing rescales the
  positives to match the negatives, so folding it in would hide exactly the
  loss the half-life floor exists to catch.
* **the form window matches the pipeline's `TARGET_WINDOW_DAYS`** — the
  estimator cannot import the pipeline (it pulls in requests and bs4), so both
  read `parkrun_core`, and the test asserts no other module redefines the
  constant. Three of its siblings do the same for the label vocabulary and the
  cohort.

* **`score_runs` carries the natural key** — `walk_forward` drops the ids
  because a report only needs `(name, date, event)`; anything *storing* a score
  needs the key to write it against. The same tests check that scoring a run
  cannot see past it, and that `unfittable` is a status rather than an
  exception — every athlete's frontier run has one class behind it.
* **nothing UPDATEs `run_modes` but the source rename** — this one reads
  `parkrun_pipeline.py`'s own source text, in the same spirit as the
  `TARGET_WINDOW_DAYS` check. The labels cannot be rebuilt from anything, and
  their protection is that no automated path is *capable* of rewriting one. A
  test is the only thing that can notice that guarantee being given up.

`tests/test_calendar.py` covers the week scheme, and needs no project database
either — the SQL case builds its own in-memory DuckDB from a range of dates.
The one that matters is **`test_sql_matches_python`**: the rule for "which week
is this date in" is written once per language, and the two drifting is not a
theoretical risk — DuckDB's `::INT` **rounds**, so the first version of the SQL
pushed late-December runs into week 53 and the calendars disagreed with the
picker about where a run belonged.

## Screenshots

Playwright drives the running app for phone-sized captures (390×844, 3×), which
is the only reliable way to see the layout as it lands on a phone — the tabs,
popovers, legend isolation and map tooltips all need real interaction. Install
it into a throwaway venv rather than the project one; it is not a runtime
dependency:

```bash
python3 -m venv .scratch/shotenv        # NOT /tmp — it gets cleaned out mid-session
.scratch/shotenv/bin/pip install playwright
.scratch/shotenv/bin/playwright install chromium
```

Hide Streamlit's own chrome first, or the shots look like a dev session rather
than the app:

```python
p.add_style_tag(content='[data-testid="stToolbar"],[data-testid="stDecoration"],'
                        '.modebar-container{display:none!important}')
```

Gotchas, all of which have cost an hour each:

* `full_page=True` gives you only the viewport — Streamlit scrolls an inner
  container, not the document — so scroll the target into view (or screenshot
  the element) and take a normal screenshot.
* **Every tab's DOM is present at once.** Scope selectors to visible elements or
  you will click a control on a hidden tab and wait 30 seconds for a timeout.
* A button rendered with `help=` has an **invisible 0×0 twin** inside its
  tooltip wrapper. `querySelector('button')` finds the twin; filter on
  `getBoundingClientRect().width > 0`.
* Tab 3's calendar lives in a **component iframe** — find it by `/component/`
  in the frame URL, and re-fetch the frame after every rerun, because Streamlit
  replaces it and the old handle detaches.
* To test a tap rather than a click, use a touch context
  (`is_mobile=True, has_touch=True`) and `page.touchscreen.tap`. A `mouse.click`
  would have passed against the very bug that made tab 3 unusable on a phone.
* Pinch-zoom can be simulated with CDP `Emulation.setPageScaleFactor`, which is
  how the bottom sheet's fixed apparent size was checked at 1×, 2× and 3×.
* To test the app as hosted — pinch-zoom, the home-screen icon — open
  `static/dev-cloud-wrapper.html` (gitignored), a local copy of Streamlit
  Cloud's wrapper page with the app in an iframe. Run locally there is no
  wrapper, so neither fix has anything to do.


## Open decisions

Recorded 13 Sep 2026, for the same reason as § Deferred refactors below: so the
analysis is not redone every time someone reads the code. Unlike that section
these are **data-safety** questions rather than tidiness ones, and none of them
is settled. They were found while asking a much smaller question — whether the
`parkrun` schema still needs to exist in the personal dev DB.

### The hazard: the pipeline has a default write target

`parkrun_pipeline.py:59` names `~/Documents/duckdb/my_database.duckdb` as
`DB_PATH`, and `main()` falls back to it whenever `PARKRUN_PIPELINE_DB` is unset
(`:1704`). A bare `python parkrun_pipeline.py` with no argv at all defaults to
`refresh` (`:1699`). So the least deliberate command you can type writes the
least deliberate destination.

That is safe **only because that schema currently holds data**:

```
python parkrun_pipeline.py            # no argv -> "refresh"
  -> PARKRUN_PIPELINE_DB unset -> the dev DB          (:1704)
  -> ensure_schema() recreates any missing schema     (:1709)
  -> is_bootstrapped() counts parkrun.events          (:881)
  -> events > 0 today, so refresh takes the safe path (:1685)
```

Empty that schema and every step still runs, but the last one inverts:
`is_bootstrapped` returns `False`, `refresh` calls `bootstrap`, and a full
re-scrape from zero ends in `_finalize()` (`:1653-1669`), which overwrites
**three committed artefacts** in sequence with no guard between them —
`data/parkrun_results.csv`, `data/parkrun_run_modes.csv` and
`data/parkrun_snapshot.duckdb`.

Two details make it worse than it first looks. `ensure_schema` is
`CREATE SCHEMA IF NOT EXISTS` plus `CREATE TABLE IF NOT EXISTS`, so a **dropped
schema is invisible** — it is silently recreated as empty tables and looks
identical to a brand-new DB. And `build_snapshot()` has no preconditions and no
row-count check: its temp-file + `os.replace` (`:1451-1483`) protects against a
crash mid-build, not against a *successful* build from empty data, which yields
a valid empty snapshot committed atomically over the good one.

The unrecoverable loss is `run_modes`. Nothing reads `parkrun_run_modes.csv`
back in — `seed_static_tables` loads only `country_lookup.csv` and
`athletes_lookup.csv`, and the CSV is write-only by design. So a re-bootstrap
discards every `user` label *and then* overwrites the only diffable copy of
them. Git history would still hold it; the database would not.

Related, same family, also unguarded: nothing rejects
`PARKRUN_PIPELINE_DB=data/parkrun_snapshot.duckdb`, which opens the committed
snapshot read-write and runs `ensure_migrations` against it — including the
`current_targets` primary-key rebuild (`:313-330`). The predicate to refuse that
already exists at `scripts/export_buggy_review.py:98-104`; it simply is not
applied here.

Note the asymmetry that has kept this quiet: every automated path sets the
variable explicitly — `scripts/parkrun_refresh.sh:136,145` and
`scripts/run_local.sh:64` — so the unset default is exercised **only** by
hand-typed commands.

### 1. Does the dev DB still need a `parkrun` schema?

Measured 13 Sep 2026: 820 results last scraped 2026-07-11 against the snapshot's
844 at 2026-09-05, `run_modes` empty, and a `current_targets` that is a strict
subset of the snapshot's with identical values. It is two months stale, predates
the buggy feature, and holds **no unique data**. Nothing reads it — the hosted
app serves the bundled snapshot, the scheduler targets `parkrun_local.duckdb`,
`run_local.sh` builds `data/parkrun_dev.duckdb`, and the tests use no database.

Its one remaining job is cross-schema SQL in DBeaver — parkrun beside `cricket`
or `personal_finance` in a single connection. `data/parkrun_dev.duckdb` covers
everything else and is always current.

Dropping it is reversible offline in one command:

```bash
PARKRUN_PIPELINE_DB=~/Documents/duckdb/my_database.duckdb   python parkrun_pipeline.py seed
```

**Open**, and coupled to decision 2: dropping the schema is what arms the hazard
above, so the guard should land first either way.

A **rename to `parkrun_dev`** was assessed and is not recommended. `parkrun.` is
hardcoded in SQL across seven files — `parkrun_app.py`, `parkrun_ui.py`,
`parkrun_calendar.py`, `buggy_estimator.py`, `buggy_handicap.py`,
`method_impact.py`, `scripts/export_buggy_review.py` — and the `SCHEMA` constant
(`parkrun_pipeline.py:60`, `parkrun_core.py:26`) is not what that SQL uses. So
the rename breaks the very recipe it means to preserve, would need `SCHEMA`
threaded through every query, and still leaves the default-target problem:
`ensure_schema` would recreate `parkrun` *alongside* `parkrun_dev`. It buys a
warning label where deletion removes the thing needing the warning.

### 2. What should the pipeline's default target be?

| Option | For | Against |
|---|---|---|
| **No default** — unset `PARKRUN_PIPELINE_DB` is a hard error naming the valid targets | Kills the class, not the instance: nothing can write a DB nobody chose, and `ensure_schema`'s silent recreate stops mattering. `DB_PATH` is used at exactly one line, so the diff is tiny | Costs the bare-`refresh` shorthand and contradicts the docstring at `:29`. No gain for automated paths, which already set the variable |
| **Default to `parkrun_core.LOCAL_DB`** | A bare `refresh` does what you almost always mean, and the pipeline would finally share the app's notion of "the DB" — `resolve_db` was already centralised for this reason (§ Deferred refactors item 1) | Raises severity while lowering frequency: a mistyped command writes the *source of truth* rather than a scratch DB |
| **Leave it** | Zero diff | The hazard stays armed the moment the dev schema is emptied — including by the reseed in decision 1 |

**Open.** Leaning "no default".

### 3. Should the committed artefacts have a shrink gate?

The project already has the idiom — Path A's 95% corruption gate on
`events.json` (`CLAUDE.md`) — so reusing its vocabulary costs a reader nothing
new. Applied here it would compare the source DB's row counts against what the
committed artefacts already hold and refuse a materially smaller write.

Two things it would have to get right. It must check **up front in
`_finalize()`**, not one gate per writer: a gate firing partway through leaves
the three artefacts inconsistent with each other. And it needs an escape hatch
for a deliberate rebuild — a `--force` flag (explicit, scriptable, leaves a
trace in shell history), an interactive `y/N` (safer by hand, but needs a
non-TTY branch or it would hang launchd), or none at all (simplest code, most
friction when the rebuild is genuine).

Worth noting it pays for itself independently of decision 1: it catches an empty
or truncated source DB *however* it arises — a WAF block mid-scrape, a dead
network, a partial parse — not just this footgun. The comparison is a pure
function of two counts and a threshold, so it is testable with no database,
which is exactly the kind of target § Deferred refactors item 2 rates "Value:
high. Risk: none."

**Open**, including whether to gate all three artefacts or the snapshot alone.
Gating the snapshot alone protects the *recoverable* artefact and leaves
`parkrun_run_modes.csv` — the only trace of the labels outside the binary DB —
exposed, which is the wrong asymmetry.

### 4. One source for the current-form targets and the Saturday targets?

Asked 2 Nov 2026. This one is about **duplication**, not data safety. Tab 2's
*Current form targets* reads `current_targets`, and tab 4's *Form — target
time by Saturday* reads `v_saturday_targets`. Could they read one thing?

**What each is.** They use the same formula: M5 since 23 Dec 2026 (the
2nd/4th-best midpoint, to the nearest second (a half up), of the latest 13 same-mode runs in `[date − 182,
date − 1]`; the 91-day median before), with no handicap bridge.

| | `current_targets` (table) | `v_saturday_targets` (view) |
|---|---|---|
| Dates | each refresh date, any weekday | every Saturday in the data span |
| Computed | once, at the refresh, then **frozen** | live, on every read |
| Rows with no runs in the window | kept (`n_window = 0`, NULL target) | dropped |
| Raju's buggy row | never written | generated, then dropped by `n_window ≥ 1` |
| Read by | `load_targets`, **latest `refresh_date` only** | tab 4 |

**Where they disagree** for the same athlete, mode and date:
- a label, result or handicap changed after the refresh (frozen against live);
- the rows from before buggy mode, migrated as pooled `nonbuggy`;
- every refresh that is not on a Saturday, which has no view row at all.

**The app never reads the history**, which is the reason `current_targets` is a
table at all (`CLAUDE.md` § `current_targets`). Tab 2 shows only the latest
date, and on that date the table and a live computation agree unless something
was relabelled since the refresh.

**The target arithmetic is written out three times:** `v_head_to_head`'s
`win` CTE, `v_saturday_targets` and `update_current_targets`. Since the M5
switch (23 Dec 2026) all three build the target from the shared
`latest_runs_sql` / `pair_mid_sql` fragments; the mode filter and the window
bounds are still copied by hand.

| Option | For | Against |
|---|---|---|
| **One view, `v_form_targets`**, over every Saturday plus the latest refresh date. Tab 2 reads the max date and tab 4 the Saturdays. `current_targets` stays as a write-only history | One definition for both tabs, and a target method change (`adhoc/target_methods/`) lands once instead of twice. The history survives | Tab 2 becomes live rather than frozen, so a relabel moves it the same day. That is arguably more correct. The view needs the refresh date, which it can read from `max(refresh_date)` |
| **The same, and retire `current_targets`** | One fewer table and one fewer writer in `_finalize` | Loses the only record of what the targets *were*. That cannot be rebuilt once a label changes |
| **Tab 4 reads `current_targets`** | No new view | History starts on 27 Jun 2026 (40 refresh dates to 1 Nov), the dates are irregular, and the frozen values contradict the live head-to-heads |
| **Leave it** | Zero diff | The three copies stay |

**Open. Leaning the first option, and after the target-method decision**, so
the merge is written once in whichever method wins. A shared SQL fragment
for the target (one Python string formatted into all three, as
`TARGET_WINDOW_DAYS` already is) would remove the hand copies. If dbt takes
over (`docs/learn-dbt/`), that fragment becomes a macro or an intermediate
model.


## Deferred refactors

Streamlining that has been *identified and costed* but not done, so the
analysis is not repeated every time someone reads the code and thinks "this
could be tidier". Ordered by value for the risk taken.

Already done, for contrast: `data_version()` deduplicated into `parkrun_ui.py`,
the dead `mode_badge()` removed, and the two `fmt_time` copies aligned
(`ca8ccf6`). Two known issues are documented elsewhere and are **not** repeated
here — the `resolve_event_ids` duplicate-`short_name` hazard (`CLAUDE.md`,
design decision 3) and the shell `log()` duplication (considered and rejected
in `ca8ccf6`: sourcing a file for one `printf` adds a failure mode to a
scheduled path that must not break). The data-safety questions raised by the
pipeline's default write target are **open**, not deferred, and live in § Open
decisions above — they are unsettled choices rather than costed tidying.

### 1. ~~The 91-day window is a magic number in the app~~ — DONE

**Done**, the shared-module way rather than the comment way, because the
estimator made it worse: `TARGET_WINDOW_DAYS` had reached three copies, and two
tests were reading `parkrun_pipeline.py`'s *source text* to check the constants
still matched.

`parkrun_core.py` now holds the single definition and imports nothing but the
standard library, which is what lets the pipeline (requests, bs4), the hosted
app (neither) and the estimator all read from it. The same move deduplicated
the cohort ids, the label vocabulary, and `resolve_db`. Both text-scraping
tests were replaced with real imports, plus a guard asserting no module
redefines the window.

### 2. Test coverage is thin

**Partly addressed.** `tests/test_buggy_estimator.py` covers the estimator (51
cases) and `tests/test_calendar.py` the calendar week scheme (16, including a
parity check that the Python rule and the SQL one agree — the bug that check
would have caught, DuckDB's `::INT` rounding rather than truncating, was
actually shipped and then found by hand). Since then the planner
(`test_where_next.py`), the streaks, the milestone arithmetic and both tab 1
matrices have tests too, plus `test_ui.py`'s conventions and one app smoke run
against the committed snapshot. Still untested: the pipeline's views, the
head-to-head arithmetic, `_winning_margin`, the handicap gate. The reasoning
below still applies to those.

The project leaned on verification narratives instead — the zero-label equivalence check, the label-impact
comparison — and those were genuinely good, but they were one-off and are now
spent.

The highest-value targets are the pure functions, which need no database:
`time_to_seconds`, `fmt_time` (both copies, as a parity test — that is exactly
the bug that was found), `_winning_margin`, and the handicap gate logic in
`buggy_handicap.py`. After that, the views: seed a temporary DuckDB with a
handful of rows and assert `v_head_to_head` ranks and bridges as documented.

**Value: high. Risk: none. Size: medium, and splittable.**

### 3. `parkrun_pipeline.py` is 2,000 lines

Scraping, schema, migrations, views, reconcile, upsert, snapshot build and the
MotherDuck push all live in one file. The natural seams are already visible in
its own section comments. A split into `pipeline/` submodules would make each
piece testable in isolation (see 2).

Against it: one file means one place to look, the CLI is a single entry point,
and the current structure has not actually caused a bug. Worth doing *with* the
tests, not before them.

**Value: medium. Risk: medium. Size: large.**

### 4. `parkrun_app.py` mixes data access and rendering

1,840 lines holding eight `@st.cache_data` loaders and every render function.
Lifting the loaders into a `queries.py` would leave the app file as layout, and
would let the loaders be tested without Streamlit.

**Value: medium. Risk: low-medium. Size: medium.**

### 5. Long render functions

`render_impact` (194 lines), `render_personal_bests` (136), `ensure_views`
(163). Conventional advice says split them. The counter-argument is real: these
are cohesive, heavily commented, and `CLAUDE.md` explains the shape of several
of them, so a split trades one kind of readability for another and produces a
diff too large to review line by line.

**Value: low. Risk: medium. Size: large.**

### 6. Inline styles in `parkrun_app.py`

Twenty-one hand-built `unsafe_allow_html` style strings. A shared style helper
or one stylesheet would centralise them. It touches every visual in the app,
which is why it has not been done casually — a subtle rendering regression here
is easy to ship and hard to notice.

**Value: low. Risk: high. Size: large.**

### 7. `_read_sql` opens a connection per call

Roughly twenty call sites, each opening and closing its own DuckDB connection.
This is deliberate — the app never holds a write lock — and at this data size
it costs nothing measurable. Listed only so the next reader knows it was a
choice rather than an oversight.

**Value: none today. Leave it.**

### 8. ~~Trivia~~ — DONE

`requirements.txt` named `handicap_app.py`, a file that never existed; it was
corrected to `handicap_page.py`, and since 8 Oct 2026 names no page at all
(scipy is commented for the estimator).

### 9. `parkrun_calendar.py` holds the app's renderers and the bench's

1,500 lines: the week scheme, the frames, seven renderers, the embed helpers
and the component wrapper — plus four head-to-head colour schemes and three
phone layouts that only `calendar_proto.py` draws. Splitting the bench-only
material into its own module would leave the app's drawing layer smaller.

Against it: the bench-only schemes share `_split_cell`, `_legend_item`,
`_rect` and the geometry with the shipped ones, so a split either duplicates
those or invents a third module to hold them. And the extra schemes are the
reason a choice can be revisited by looking — the module comment says which of
them the app actually ships.

**Value: low. Risk: low. Size: medium. Revisit when the bench is deleted.**

