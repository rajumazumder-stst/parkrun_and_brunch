# Parkrun Athlete Comparison Web App

## Objective

Build a web application that visualises and compares the parkrun histories of
three specific athletes. The first phase is a reliable data extraction and
loading pipeline; the visual analytics layer follows once the pipeline is stable.

This document is both the project brief **and** the agreed data-pipeline
specification. The spec sections reflect decisions made during design review —
where they differ from the original brief, **the spec wins**.

---

## Current status

- ✅ Extraction validated — `pd.read_html` works directly; the All Results table
  is the **last `<table>`** on each athlete page (server-rendered, no JS/API
  workaround needed). See `scrape_athlete()` in `parkrun_pipeline.py`.
- ✅ Global event list sourced and flattened (`data/parkrun_events.csv`).
- ✅ Country code → name lookup built (`data/country_lookup.csv`).
- ✅ Athlete lookup built (`data/athletes_lookup.csv`).
- ✅ Name → event_id resolution validated (see spec below).
- ✅ DuckDB loader / reconcile pipeline — built (`parkrun_pipeline.py`); bootstrap
  + refresh (Path A/B) tested against the live site. Data lives in the `parkrun`
  schema of `~/Documents/duckdb/my_database.duckdb`.
- ✅ Analytics layer — `v_overlap`, `v_head_to_head`, `v_saturday_targets` views
  and the `current_targets` table, built and wired into refresh (see Analytics
  layer below).
- ✅ Streamlit front end — `parkrun_app.py`, **6 tabs** (overlap/Venn · head-to-head
  summary · head-to-head detail · form target-time by Saturday · where they
  meet — head-to-head map and next-parkrun planner · what the model guessed). Deployable: `parkrun_ui.py` resolves the DB via `PARKRUN_DB` env var > Streamlit
  secret > a bundled read-only snapshot (`data/parkrun_snapshot.duckdb`), so it
  can be hosted (e.g. Streamlit Community Cloud) from the repo alone.
  `requirements.txt` pins the runtime deps.
- ✅ Deployed to Streamlit Community Cloud (serves the bundled read-only
  snapshot; auto-redeploys on push to the deployed branch). One route,
  <https://parkrun-and-brunch.streamlit.app/> — the six tabs
  (`parkrun_app.py`), behind `app.py`'s one-page `st.navigation`. The second
  route, `/buggy-handicap`, was removed on 8 Oct 2026 (below).
- ✅ MotherDuck migration — `python parkrun_pipeline.py motherduck` (re)seeds a
  **parkrun-only** cloud DB (`md:parkrun_snapshot`; catalog name ≠ the `parkrun`
  schema so `parkrun.v_overlap` stays unambiguous). Was the runtime source of
  truth 18 Jul – 23 Aug 2026; **retired but kept documented** as the fallback
  if a non-laptop refresh host ever appears (`docs/DEPLOY.md`).
- ✅ Scheduled refresh — **launchd on the Mac** (Sat 14:30 + Sun 11:00 local,
  plus a missed-weekend login prompt), proven end-to-end on 19 Jul 2026.
  GitHub Actions was tried first and abandoned: parkrun's WAF 405-blocks
  GitHub-hosted runner IPs (the workflow was deleted 19 Jul 2026; history and
  rationale in `docs/DEPLOY.md`).
- ✅ **Local DuckDB is the source of truth** (23 Aug 2026). The scheduled
  refresh targets `~/.config/parkrun/parkrun_local.duckdb` — created on first
  run by `python parkrun_pipeline.py seed` from the committed snapshot (not a
  file copy: the snapshot has no primary keys, so a proper `ensure_schema()` DB
  is filled row-for-row, preserving `current_targets` history). The audit-file
  push is the delivery step, so it is **fatal on failure** and the freshness
  stamp is written only after it succeeds. The hosted app's `PARKRUN_DB` /
  `motherduck_token` secrets are removed — it serves the bundled snapshot
  again (`docs/DEPLOY.md` § History).
- ✅ **Buggy mode — promoted and live** (2 Sep 2026). George and Duncan
  sometimes run pushing a buggy, which parkrun records nothing about, so their
  times were being pooled into a single form target. Because that target is a
  **median**, a minority of slow buggy runs barely shifted it, so the pooled
  target sat close to ordinary form and the buggy runs were judged against a
  time they could not hit. Measured on median `pct_diff` (the mean is unusable
  — one 54:20 walk at +117% moves it several points), George's buggy runs read
  **+7.3% pooled against +2.7% per-mode** and Duncan's **+8.8% against +4.4%**,
  while their ordinary runs were flattered by 0.2pp and 0.0pp. Shipped: the `run_modes` label store,
  `course_difficulty` and `buggy_handicap` tables, the `current_targets` primary
  key migration, the mode-aware views (`v_results_moded` + per-mode targets and
  the symmetric handicap bridge), the review-sheet export/import tooling, and
  the whole UI surface. The estimator that labels future runs automatically
  followed on 5 Sep 2026 — see below.
- 📕 **`/buggy-handicap` — removed** (8 Oct 2026). The page script
  (`handicap_page.py`) and its route are gone, and the deploy snapshot no
  longer ships the frozen pre-buggy views (`build_snapshot` stopped calling
  `ensure_legacy_views(force=True)`; the committed snapshot drops them at the
  first refresh after merging). The two analyses survive, unchanged, in the
  dev-only `label_impact.py` over `buggy_handicap.py` / `method_impact.py`.
  The link George and Duncan were sent now shows Streamlit's "Page not found"
  and opens the main app. History of the page, kept for context:
- 📕 **Buggy handicap hosted at `/buggy-handicap`** (2 Sep 2026) — the working
  behind each athlete's handicap, on the main app's own domain, so it is
  shareable rather than a screenshot of `localhost:8502`. `app.py` became a
  router: `st.navigation([...], position="hidden")` over `parkrun_app.py` (the
  tabs, at `/`) and `handicap_page.py`. Hidden navigation is the point —
  a `pages/` directory gives the same URLs but forces a nav list into the
  sidebar, putting a statistical argument about two named people in front of
  every visitor who came for parkrun results. The page was **unlisted, not
  access-controlled**. The analysis lived in `buggy_handicap.py`, imported by
  both it and `label_impact.py`. The page carried **two tabs** — what the buggy
  costs, and what labelling changed (the pre-buggy method against the current
  one). That second tab read `v_head_to_head_legacy`, so **the deploy snapshot
  then shipped the frozen pre-buggy views** (`build_snapshot` called
  `ensure_legacy_views(force=True)`). That was a deliberate reversal: those
  views hold a retired method, and the guard against someone reading them as
  current became presentation — every column and caption says old-against-new —
  rather than their absence.
- ✅ **Participation calendars — live** (10 Sep 2026). A GitHub-contributions
  grid of who ran which week on tab 1, and the same drawing as tab 3's
  head-to-head picker, both from `parkrun_calendar.py` (see **Visualisations**
  § Participation calendars). Three things are worth knowing before touching
  them: weeks are counted from **1 January**, not by the ISO calendar; the
  week-53 square is drawn only in the years its 1-2 day leftover could hold a
  parkrun; and tab 3's picker is a **declared component** rather than a plotly
  chart, because `st.plotly_chart`'s selection never fires on touch — a tap
  fired plotly's click event and Streamlit dropped it, so on a phone the picker
  could not be used at all. `calendar_proto.py` (port 8503) is the bench where
  the alternatives are compared; it is dev-only and nothing imports it.
- 🧪 Local dev/test workflow: work on the `dev` branch, `./scripts/run_local.sh` serves
  the app against an isolated `data/parkrun_dev.duckdb` (built through
  `pipeline seed`, gitignored) so previews never touch `main` or the deploy
  snapshot. `PARKRUN_LABEL_AUDIT=1` additionally starts `label_impact.py` on a
  second port. See `docs/DEV.md`.
- ✅ **Label sources renamed and widened** (5 Sep 2026). `manual`/`estimated`/
  `default` became **`user`/`model`/`rule`**, named for who said so — which is
  what `source` means. `migrate_label_sources` renames old values in place and
  is idempotent. At the same time the 681 former `default` rows became `user`
  evidence: neither George nor Duncan had a buggy before 2025 and Raju never
  has, so those are blanket confirmations about an era rather than assumptions,
  and they now train the estimator. Folding them in lifted George's walk-forward
  recall 0.78 → 0.93 (precision 0.78 → 0.74, accuracy unchanged at 0.83) and
  left Duncan unchanged. `apply_rule_labels` runs every refresh so Raju's new
  runs get a `rule` row without anyone doing anything.
- ✅ **Buggy estimator live** (5 Sep 2026). `apply_model_labels` runs every
  refresh, between the rule labels and `update_current_targets` — a label
  decides which form target a run belongs to, and `current_targets` is a frozen
  snapshot nothing recomputes, so labelling later would freeze the wrong number.
  Four features, per-athlete fits, walk-forward George 0.85/0.93/0.90 and
  Duncan 0.45/0.83/0.74. **Every call is written, both directions, no
  abstention** — a withheld call is indistinguishable downstream from a
  confident "regular". The risk taken knowingly is the feedback loop: `model`
  rows train later fits, so an uncorrected wrong label is evidence for the next
  one. Measured with every prediction fed back and never corrected, George
  falls 0.90 → 0.47 (his `event_buggy_share` is high-leverage, so a mislabel at
  a course he frequents breeds more) while Duncan is stable at 0.78. That bound
  overstates — write-once means every `user` label is a permanent anchor the
  model cannot overwrite — but it names the direction. **Both athletes' buggy
  calls need review, for different reasons**: Duncan's are wrong more often
  (6 of his 11, against George's 5 of 33) and each misstates a past result,
  while George's are wrong far less often but compound. Neither is the safe
  one, and it was for a while specifically the *buggy* calls — but **that rule
  broke on 12 Sep 2026** and should not be relied on again. Duncan's Cassiobury
  run was called `regular` at 0.52 and confirmed buggy by hand: the first
  `regular` error either model has made, and Duncan's first false negative
  (recall 1.00 → 0.83, his `regular` calls 15 of 15 → 15 of 16). The durable
  reading is the weaker one — a `regular` call is *usually* safe (94-95%) and
  a `buggy` call is not — plus the caveat the exception supplies: **confidence
  is what matters, not direction.** That call sat at 0.52 with his other
  `regular` calls at a median of 0.92, and of the two calls his model has ever
  made below 0.60, both were wrong. The notification is the countermeasure: every
  call reaches the phone the same day with its confidence and that call type's
  measured reliability, and each refresh logs the walk-forward accuracy twice —
  training on `user`+`model`, and on `user` only. Those two agreeing is what
  says the loop is still harmless; the first drifting above the second is the
  model scoring well against its own opinions.

- ✅ **Tab 6 — what the model guessed** (20 Sep 2026). The estimator had been
  labelling runs unattended since 5 Sep and nothing in the app showed what it
  said; its confidence reached a person once, in the Saturday notification, and
  only for runs it labelled. Now `parkrun.model_estimates` records every
  in-scope call — 103 rows backfilled, 101 scored — and tab 6 shows them beside
  the label. Two deliberate reversals, recorded so they do not read as
  inconsistency: it sits in the **main app**, not the unlisted `/buggy-handicap`
  route where the handicap analysis lived (removed 8 Oct 2026), and it is the one place the UI
  **separates estimated from confirmed**, which everywhere else it refuses to
  do. The table is write-once, which is what makes a later hand correction
  non-destructive. Measured reliability at the backfill: George 90% overall
  (buggy calls 29/34, regular 37/39), Duncan 71% (buggy 5/11, regular 15/17) —
  which is why the two directions are reported separately and never pooled.
  A merged-into-`run_modes` design was worked through and rejected; the reasons
  are in § Data model.
- ✅ **Tab 5 — where they meet, and where next** (built 30 Sep 2026 as a trial
  tab 7 beside the old head-to-head-only map; **replaced it in fifth position
  on 1 Oct 2026**, keys renamed `t7_*` → `t5_*`, the old map's code removed).
  Driving
  times are live too (1 Oct 2026), routed from each athlete's neighbourhood
  centroid. A database without `travel_times` rows still works: the planner
  then shows matches in A–Z order, in an unnumbered layer. `where_next.py`: a toggle between two views of one
  Folium map, each with only its own filters; **Planner** is the default.
  **Head-to-heads**: the old tab 5's pies,
  with classification / year / season. **Planner**: every regular parkrun
  (~2,400, markers built in the browser) in a **layer tree whose layers
  overlap** (2 Oct 2026; before, each parkrun was in exactly one):
  **top recommendations** holds the top 25, numbered; **parkruns done (min 1
  person)** is a parent checkbox over **parkruns done by George / Raju /
  Duncan**, each drawn as a "Row, lit" traffic-light housing with a lamp per
  athlete; **parkruns not done by anyone** shows a black circle. A parkrun
  is in every layer it belongs to — a recommendation nobody has run is in
  the top layer and the not-done one — and the numbered marker sits above
  the plain one. A recommendation keeps its kind's look plus its number:
  inside the black circle, or inside the housing to the left of the lamps.
  The planner **opens** on parkruns nobody has run, ranked by George's and
  Duncan's drives. **Clear all filters** does *not* return there: it sets
  the neutral state — miles, ranked on driving time by all three, anyone,
  any head-to-head, full driving ranges, every country, nothing left out,
  sea crossings in — leaving only the view alone. The layer tree has no
  base-map radio (there is one background map); the head-to-head view has
  no layer box at all.
  **On a phone**: the layer box folds to its icon and closes again on a map
  tap or its Close row, and a tapped marker's details rise in a bottom sheet
  that matches the calendars' (`MapSheet`, built in the parent document,
  calendar theme colours). Filters: who has run it, which head-to-head
  classifications have happened there, an **"Include sea crossings ⛴"**
  toggle, two-ended driving-time and -distance ranges with number boxes
  (distance in 0.1 mi/km; capped at 12 h / 800 mi / 1,300 km where the data
  runs further, the right-hand end then meaning "or more"; **on one line on
  a phone**, `RANGE_ROW_CSS`), then country and "leave out these parkruns". Matches rank by total driving **time or distance** (a toggle; the
  other breaks ties) for 1–3 chosen athletes, and a runner left out of the
  ranking is shown grey and italic, tagged "not ranked", on the map and in
  the table. The table leads with the total it ranked on, bold and headed
  "(ranked)", then a **Country** column showing only the flag (the name is
  its tooltip) — the **child country's** flag (`event_countries`; Northern
  Ireland's is the Ulster Banner, drawn as SVG); the country filter puts the
  flag before each name, each parent followed by its children. It is an
  HTML table (`st.html`, sortable, resizable, scrolling) because
  `st.dataframe` cannot draw italic or style a header. The filters sit behind a **"⚙️ Filters" button** (a popover
  that belongs to tab 5, unlike the sidebar every tab shares). The panel
  is a **draft**: nothing changes on the map until **Apply filters** at its
  foot (`t5_apply`), which copies the panel into `t5_state_applied` and closes it;
  "Changes not applied yet." shows while the two differ, and Clear all
  filters resets and applies in one press. The panel's values are also
  applied without a press on the first run (the opening defaults) and
  whenever the data or the driving times change under the session
  (`apply_draft`, stamped with both versions), since an applied set from
  before a refresh may name parkruns, ranges or a ranking the new data
  lacks. The map
  opens on the **top recommendations alone** — or the matches, where
  nothing is ranked — with the done / not-done layers one tap away in the
  layer box. Hover text says only what is there. A parkrun nobody has run
  shows its name and country. Runs and last visit are listed for whoever has
  run it. Head-to-heads appear only where one happened. A recommendation adds
  everyone's driving times, to 0.1, and ⛴ with a "sailing time only" note
  where the drive crosses water. Both views open **zoomed to fit the markers they open with that lie on
  mainland Great Britain** — the top 25, or every head-to-head venue — so a
  recommendation in Belfast or Europe never widens the view (London before
  2 Oct 2026). The fit runs in the browser once the map has a size
  (`FitWhenSized`), since a map in a hidden tab is 0 px wide. A live "k of n
  in view · m outside" counter follows the view. Drive times live in `travel_times`
  (`parkrun_travel.py`), routed by every refresh and shipped in the deploy
  snapshot, to every parkrun reachable by road, Channel Tunnel or ferry
  (`parkrun_core.routable` — mainland GB plus a Europe box; adopted from
  `adhoc/drive_distances` on 2 Oct 2026, mainland GB only before); the
  origins are neighbourhood centroids in a file outside the repo, never
  stored. The same change made Year/Season **multiselect** everywhere, locked
  zoom on every plotly chart (`show_chart`), and rebuilt tab 6's tiles as
  **stat slots** (label above value, the PB-box anatomy). All of it is recorded
  in `docs/STYLE.md`.
- ✅ **Tab 5 changes of 2 Oct 2026 — live.** The fitted opening view,
  opening defaults, explicit Clear, layer tree, crossings, HTML table, flags
  and phone range rows above were merged to `main` on 2 Oct 2026, and a
  manual refresh the same night routed the new parkruns into the source of
  truth (475 per athlete, one unreachable — Inis Meáin; `travel_times`
  2,517 → 3,942 rows) and shipped them in the snapshot.
- ✅ **Child-country flags — live** (built 4 Oct 2026, merged 8 Oct 2026). Tab 5 flags a parkrun
  by where it is, not by the site parkrun files it under: 🏴󠁧󠁢󠁥󠁮󠁧󠁿 / 🏴󠁧󠁢󠁳󠁣󠁴󠁿 / 🏴󠁧󠁢󠁷󠁬󠁳󠁿,
  the Ulster Banner for Northern Ireland (drawn — there is no emoji), the
  Crown Dependencies and overseas territories their own, and 🇳🇦 / 🇸🇿 for the
  parkruns parkrun files under South Africa. The country filter becomes
  parent then children. Data: `event_countries` (§ Data model). The
  snapshot did not carry that table until the first refresh after merging —
  a manual one, 8 Oct 2026, run the same night once the hosted planner was
  seen still showing parent countries; until a refresh loads it, the app
  falls back to parent countries in the filter, table and map alike.
- ✅ **Tab 1 matrices, PB runs filter, draft planner filters — live**
  (8 Oct 2026). Tab 1 ends with two tables: the **milestone matrix**
  (`milestone_matrix.py`) and beneath it **Different parkruns**
  (`venue_matrix.py`) — see the Repository files rows. Tab 2's personal
  bests gain a runs filter (All runs · Regular · Buggy 🛒); tab 3's
  classification dropdown offers **Involving <runner>**; tab 4's legend hides
  a runner's regular or 🛒 line alone; tab 5's filter panel is a draft applied
  by a button. On the hosted app a phone can **pinch-zoom** again — Cloud's
  wrapper page sets `user-scalable=no`, which the app now lifts — and the
  home-screen icon and manifest go into the wrapper's page as well as the
  app's (`parkrun_app.py`, `_PARENT_DOCS_JS`). `static/dev-cloud-wrapper.html`
  (gitignored) recreates the wrapper locally for testing on a phone; checked
  there on Android Chrome 154. The fix runs once the app has loaded, so on a
  first visit pinch-zoom waits a few seconds. The manifest's `start_url` is
  `/`: it resolves against the manifest's own address, and the `.` it had
  sent an Android install to `/app/static/`, a 404 — harmless while the app's
  manifest never reached the top page, live the moment it did.
- ✅ **New logo, installed name "p&b", title icon** (9 Oct 2026). The
  egg-and-runners logo (`assets/app_icon_black_bg.jpg`, made outside the
  repo; a cream twin beside it) replaces the toast as favicon and home-screen
  icon. `scripts/build_app_icon.py` builds every size and the manifest
  (`short_name` **p&b**, `name` still "parkrun & brunch"); iOS takes the
  label from an injected `apple-mobile-web-app-title` meta instead, so the
  two are kept in step by hand. `build_logo.py` now writes SVGs only, so it
  cannot overwrite the live icons. Tab 1's title loses its ☕ and gains the
  icon at its right (`render_title`): black in a dark theme, cream in a light
  one, never taller than the title text — one line on a wide screen, two on a
  phone, where the title breaks after "parkrun" and its font shrinks to fit.
  An already-installed shortcut keeps the old icon and name until it is
  removed and re-added.
- ✅ **Head-to-head target is M5** (built and merged 23 Dec 2026, live from that night's manual refresh). The target moved from the
  median of the same-mode runs in the 91 days before to **the midpoint of the
  2nd and 4th-best of the latest 13 same-mode runs in the 182 days before**
  (3 runs: 2nd and 3rd · 2: best and 2nd · 1: that run), with handicaps
  **George 12% (`measured`), Duncan 5% (`agreed`)**, the method proposed to
  George and Duncan on the "Targets from your good days" page
  (`adhoc/target_methods`) and agreed by both. Every head-to-head back to 2017
  is recalculated (views); `current_targets` rows before 23 Dec 2026 keep the
  old median and are **not** recomputed — the date is the boundary, there is
  no method column. M5 was chosen knowing the fairness review's caveats (buggy
  runs win 55–62% where 45–46% is fair; a weekly runner beats a 3-weekly one
  39–41%), which M6/M7 would have fixed — do not re-propose them. Duncan's 5% is
  `agreed`, not `measured`: his estimates disagree on sign (raw +6.7%,
  same-course −0.1%), which fails `buggy_handicap.py`'s bar. The SQL is
  `pair_mid_sql` / `latest_runs_sql` in the pipeline, `pair_ranks` in
  `parkrun_core` for the app; `tests/test_targets.py` asserts they agree, and
  `adhoc/target_methods` `check_app` reproduced it row for row (463 rows, 219
  head-to-heads; to 5 Dec: George 94, Raju 96, Duncan 28). The estimator's
  form window stays at 91 days (`TARGET_WINDOW_DAYS`) so the switch did not
  change a model feature. **Fixed on `dev` the same day:** `latest_runs_sql`
  kept the all-NULL row a LEFT JOIN with no match produces (`list()` keeps
  NULLs), so an empty window read as one run with no target — every
  athlete × mode × Saturday got a `v_saturday_targets` row, and tab 4 drew an
  empty "Raju 🛒" line. The fragment now filters NULL times itself; the
  head-to-head was unaffected (its FILTER already excluded them).
- ✅ **Target for the next parkrun** (built and live 23 Dec 2026). Tab 2 states each target as **"Target for {date}"** — the next
  parkrun day after the later of the latest run and the last Saturday on or
  before the latest refresh; a parkrun day is a Saturday, **Christmas Day or
  New Year's Day** only (`parkrun_core.target_day`, SQL twin
  `parkrun_pipeline.target_day_sql`, `tests/test_target_day.py` asserts they
  agree). Under each time a muted change line, `▲ 9s faster than 2 runs/4 weeks
  prior` — against the target just before its last change; the runs are that
  mode's runs since then, the weeks counted from that day and rounded up (▲ faster, ▼ slower, "new" after a gap;
  `parkrun_ui.target_change`).
  In the runs-behind-it tables a muted **⌛** after the date marks a run that
  will not count for the parkrun day after: over 182 days old by then, or —
  only if none ages out — the oldest of a full 13, which leaves if they run
  that kind of run (`parkrun_ui.leaving_runs`; reason in the tooltip and a
  caption). Tab 4's y-axis is reversed, faster at the top, and each line ends
  at the target day.
- ✅ **Targets to the nearest whole second, a half rounding up** (decided
  23 Dec 2026, live the same night; reverses a same-day "keep half
  seconds"). Fractions .0 to <.5 round down, .5 to <1 up
  (`round_target_sql`: `floor(round(x, 6) + 0.5)` — the `round` guards a
  DOUBLE handicap, 1075 × 1.12 = 1204.0000000000002). Applied **once**, to
  the final target: `pair_mid_sql` rounds for `v_saturday_targets` and
  `current_targets`, while the head-to-head takes the exact midpoints
  (`rounded=False`) and rounds after any handicap bridge. A same-mode
  midpoint is only ever .0 or .5, so in practice it rounds the half up — the
  easier target; only a bridged target can round down (Duncan 7 Mar 2026:
  1505.175 → 1505). Every target is a whole second, shown with `fmt_time`.
  Measured on all 219 head-to-heads: 211 of 463 targets rose by 0.5 s, one
  bridged fell 0.175 s, `pct_diff` eased 0.02–0.08 pp on the rest, **two of Raju's wins over George became dead heats** (East
  Grinstead 18 Aug 2018, Bushy Park 27 Jul 2024; George 94 → 96 firsts),
  streaks unchanged. The rounding favours the faster runner slightly (about
  −0.037 pp a half-second for George, −0.022 for Raju). This changes the
  method George and Duncan agreed on the proposal page, which still
  describes the exact midpoint. Live from the manual refresh of 23 Dec 2026,
  which rewrote that day's `current_targets` rows (same `refresh_date`), so
  no stored row holds a half second.
- ✅ **Refresh from saved pages** (1 Jan 2027). Parkrun's WAF began answering the
  Mac's athlete-page fetches with a CAPTCHA (405, `x-amzn-waf-action:
  captcha`). `PARKRUN_SAVED_PAGES=~/Downloads scripts/parkrun_refresh.sh` reads
  pages saved by hand in a browser instead (`read_saved_page`; steps in
  `docs/DEPLOY.md`). Do not script around the CAPTCHA. Scheduled refreshes
  still fetch directly, so they fail while it is up.
- 📕 **Fake dev labels — removed** (5 Sep 2026). `scripts/dev_fake_labels.py`
  fabricated plausible buggy labels so the buggy-mode UI had something to render
  before the real ones existed, a quarter of them `estimated` so the old
  `🛒 (est.)` marker could be seen. Both reasons are spent: the review sheet came
  back on 2 Sep and the snapshot now ships 161 real labels (37 buggy), and the
  `(est.)` marker was deleted rather than wired up. Deliberately **not** kept for
  testing the estimator — it planted "slow relative to form" as its buggy signal,
  which is close to what the estimator looks for, so a model tested against it
  would score well for circular reasons. `docs/DEV.md` § Fake labels records it;
  git history has the script.
- 📕 **Zero-label equivalence — spent** (2 Sep 2026), as designed. While
  `run_modes` was empty the mode-aware views reproduced the old ones **row for
  row** (verified: `v_head_to_head` 433 = 433, `v_saturday_targets` 1185 = 1185,
  zero rows either way), and that survived a full `default` backfill since those
  rows are all `FALSE`. The first confirmed **buggy** labels ended it: 175 of
  205 occasions unchanged, 6 winners flipped, 3 with places reordered, 0 lost.
  The check cannot be re-run against live data — it is kept documented because
  it is the reason the promotion was safe to make in stages, and
  `label_impact.py` still renders the comparison it was built on.
- ✅ **Labels imported; handicaps set** (2 Sep 2026). George and Duncan returned
  the review sheet fully answered — 160 `manual` labels (George 31 buggy / 44
  not, Duncan 5 / 80), the remaining 681 runs `default`. Measured from the runs
  between each athlete's first and last buggy run: **George 0.13**
  (`measured`, 31 labels — raw +12.0%, course fixed effects +15.3%, +12.7% once
  form drift is allowed for; 0.13 is inside all three intervals), **Duncan held
  at the 0.15 `default`** — five buggy runs, an interval crossing zero, and his
  one course run both ways pointing the other way (−3.7%), which is the course
  confound rather than the buggy. Zero-label equivalence is now **spent**: 175
  of 205 occasions unchanged, 6 winners flipped, 0 lost. *(Counts as at the
  import. Duncan gained a sixth buggy label by hand on 5 Sep 2026 — see
  `docs/DATA.md` — which does not move him off the default.)*

---

## Athletes

Tracked parkrun athlete IDs: **5672, 5462426, 3087156**.

Source URL: `https://www.parkrun.org.uk/parkrunner/{athlete_id}/all/`

Athlete metadata (name, DOB) is hand-maintained in `data/athletes_lookup.csv`.

---

## Data sources

| Source | URL | Used for |
|---|---|---|
| Athlete results | `parkrun.org.uk/parkrunner/{id}/all/` | The All Results table per athlete |
| Global events | `https://images.parkrun.com/events.json` | Event catalogue (id, name, location, coords, country) |

`events.json` is GeoJSON: `events.features[]` (one per event) plus a `countries`
block. **The `countries` block contains only `url` + `bounds` — no country
name** (verified), which is why a hand-maintained `country_lookup` exists.

---

## Design decisions (agreed in review)

1. **DuckDB is the runtime source of truth.** CSVs in `data/` are tracked
   seeds/snapshots; raw `events.json` is a transient download (never tracked).
2. **Results store `event_id`, not the event name.** Names are resolved to IDs
   at load time.
3. **Name → event_id is a join on `EventShortName`, filtered to `seriesid = 1`.**
   Validated: across all 2,364 seriesid=1 events the short name is globally
   unique, and all 197 distinct scraped names resolve to exactly one ID. The
   `seriesid = 1` filter is required so a name can't match an adult + junior
   event. The join **must never filter on `live`** — defunct events still need
   to resolve historical results.

   **Known issue — not fixed, deliberately deferred (1 Sep 2026).** That
   uniqueness is *validated but not enforced*. `resolve_event_ids` builds the
   name → id map with last-write-wins over an **unordered** `SELECT`, so if two
   `seriesid = 1` events ever share a short name (a new event taking a defunct
   one's name is the realistic route — the join never filters on `live`), which
   id wins can flip between refreshes with no data change at all. It logs
   `WARN: duplicate short_name … ambiguous match` and resolves anyway.

   Because every refresh re-resolves **all** historical names from scratch and
   the UPSERT keys on `(athlete_id, run_date, event_id)`, a flipped id does not
   move the existing row — it **inserts a second row for the same physical
   run**, and nothing deletes the first. One run then counts twice in `results`,
   `v_overlap` and potentially both sides of a head-to-head. Curation changes
   (editing `short_name` in `parkrun_events.csv`, the Victoria Dock manual row,
   or any future name-matching work) can trigger the same thing deliberately.

   Fixes when it is worth doing: (a) treat `dupes` in `resolve_event_ids` as
   fatal, or route those names to the unmatched report — never resolve a name
   that maps to more than one id; (b) `ORDER BY event_id` so the map is at least
   deterministic; (c) a refresh-time check for one athlete holding two rows with
   the same `run_date` **and** `run_number`, which is unambiguous evidence of a
   re-keyed duplicate (two rows for one `(athlete_id, run_date)` is *legal* —
   decision 7 allows same-day doubles at different events — so `run_number` is
   the tell; but `run_number` is the *event's* run number, so on its own it
   repeats across dates: 119 such pairs in the data on 2 Nov 2026).
4. **Country is stored as `country_code` (FK) on `events` only**, not on results.
   Names come from `country_lookup`.
5. **Soft delete, never hard delete.** Events dropping out of `events.json` are
   flagged `live = FALSE`, not removed.
6. **Events reconcile and results scrape are independent paths.** A failed
   events fetch must **not** block the results scrape.
7. **Full scrape + UPSERT, no incremental-by-date.** The `/all/` page returns the
   entire history in one request, so date-windowing saves nothing and risks
   missing same-day doubles and retroactive corrections.
8. **Victoria Dock parkrun (a former event, not in `events.json`)** is carried as
   a manual row: `event_id = 1868`, `source = 'manual'`, `live = FALSE`. Its ID
   is genuine (no clash risk). `source = 'manual'` protects curated rows during
   reconcile.

---

## Data model (DuckDB)

### `events`
Seeded from `data/parkrun_events.csv`; reconciled against live `events.json`.

| Column | Notes |
|---|---|
| event_id | PK |
| eventname | URL slug (e.g. `bushy`) |
| short_name | Display/join key (e.g. `Bushy Park`) |
| long_name | e.g. `Bushy parkrun` |
| location | Free text |
| country_code | FK → `country_lookup` |
| country_url | e.g. `www.parkrun.org.uk` |
| longitude, latitude | Coordinates |
| seriesid | 1 = main (Saturday 5k), 2 = junior |
| source | `events_json` or `manual` |
| live | Loader-managed: in latest good `events.json`? |
| first_seen | Loader-managed: date first stored |
| last_seen_live | Loader-managed: last reconcile it appeared live; NULL if never seen (e.g. manual rows) |

### `results`
Natural key: **`(athlete_id, run_date, event_id)`** — `event_id` (not name) and
allows >1 result per athlete per day at different events.

| Column | Notes |
|---|---|
| athlete_id | |
| event_id | Resolved from scraped name (see decision 3) |
| run_date | Event date |
| run_number | |
| position | |
| time | Raw scraped text (`MM:SS` or `H:MM:SS`) — kept for fidelity |
| time_seconds | INTEGER — `time` parsed to elapsed seconds (for sorting / averages / pace) |
| age_grade | |
| pb_flag | |
| scrape_timestamp | |

Note: all INSERT/COPY statements use **explicit column lists**, so physical
column order is irrelevant (a migrated DB may have `time_seconds` last while a
fresh bootstrap places it after `time`).

### `country_lookup`
Hand-maintained (`data/country_lookup.csv`). 21 rows.

| Column | Notes |
|---|---|
| country_code | PK |
| country_url | |
| country_name | Maintained by hand (not in `events.json`) |

### `athletes`
Hand-maintained (`data/athletes_lookup.csv`).

| Column |
|---|
| athlete_id (PK) |
| athlete_full_name |
| athlete_name |
| date_of_birth |

### `current_targets`
Materialised by the refresh: each athlete's current-form target **per mode** as
of the refresh date (a snapshot — recomputing live would silently drift). Keyed
on `(refresh_date, athlete_id, mode)` so form history accumulates over refreshes.

| Column | Notes |
|---|---|
| refresh_date | PK part; the date the snapshot was taken |
| athlete_id | PK part |
| mode | PK part; `buggy` or `nonbuggy` |
| target_seconds | M5 (since 23 Dec 2026): midpoint of the 2nd and 4th-best, to the nearest second (a half up) from that night, of the latest 13 same-mode runs in `[refresh_date−182, refresh_date−1]`; before that date, the 91-day median. NULL if no runs in window |
| n_window | Runs the target was taken over, at most 13 (target valid when ≥ 1) |

Only athletes who actually use a buggy get a `buggy` row — Raju never does, so
storing a permanently empty row for him would be noise in a table that grows
every refresh. George and Duncan **do** get an empty buggy row when they have no
buggy runs in the window: that is a real "none in the last 182 days", not an
impossibility. The app filters on `n_window >= 1`.

Historic rows (pre-mode) were migrated as `mode = 'nonbuggy'` and **not
recomputed** — they record what the targets *were* on those dates, which is the
entire reason this is a table and not a view. Likewise the rows before
23 Dec 2026 hold the old 91-day median, not M5: the switch date is the
boundary, deliberately with no method column.

### `run_modes`
The per-run buggy label. One row per run once backfilled; **an absent row means
non-buggy** and `is_buggy` is `NOT NULL` — there is no third state.

| Column | Notes |
|---|---|
| athlete_id, run_date, event_id | PK — same natural key as `results` |
| is_buggy | NOT NULL |
| source | `user` \| `model` \| `rule` — **not interchangeable**, see below |
| confidence | `max(p, 1−p)`; NULL for `user`/`rule` |
| reason | Free text |
| set_at | When the label was written |

| `source` | Written by | Trains the estimator? |
|---|---|---|
| `user` | You — the review sheet, a hand SQL correction, or a blanket assertion about an era | **yes** |
| `model` | `buggy_estimator.py`, on runs with no label | **yes** |
| `rule` | A deterministic rule, no judgement involved — Raju has never pushed a buggy | **no** — a statement about the rule, not evidence about the run |

Renamed from `manual` / `estimated` / `default` on 5 Sep 2026, and named for
**who said so**, which is what `source` means. `parkrun_pipeline.migrate_label_sources`
renames old values in place and is idempotent. `rule` rows are excluded from
training but still used for **features** — a real run with a real time belongs
in a form window and a course baseline whoever labelled it; it is only its
label that carries no information.

Exported to `data/parkrun_run_modes.csv` on every refresh, so labels have a
diffable git history rather than living only inside a binary DB. **That CSV has
one writer and no readers** — nothing seeds from it, no app opens it, and it
must stay that way: a file nothing reads cannot become a competing source of
truth. It exists because `git diff` on a DuckDB file says `Bin 2633728 ->
2633728 bytes` and nothing else, so without the export there is no way to ask
when a run became buggy or who said so. That matters more since the estimator
went live — most labels are now written unattended, and the CSV diff is the
only reviewable trace of what it did.

### `model_estimates`
What the estimator said about a run — a **record**, not a derivation. One row
per in-scope run (a buggy athlete's runs on or after their first buggy-labelled
one), written once and never recomputed.

| Column | Notes |
|---|---|
| athlete_id, run_date, event_id | PK — same natural key as `results` |
| is_buggy | The call; NULL unless `status = 'scored'` |
| p | P(buggy) |
| confidence | `max(p, 1−p)` |
| n_train, half_life | What the fit had to work with |
| status | `scored` \| `unfittable` |
| basis | `backfill` \| `live` |
| computed_at | |

**Its own table rather than columns on `run_modes`, and that is the whole
point.** `run_modes` cannot be rebuilt from anything — 844 of its rows came out
of a review sheet George and Duncan filled in by hand. Its guarantee today is
*structural*: no automated code path is **capable** of changing an existing
`is_buggy`, because no such UPDATE statement exists. Estimate columns would
need one (a backfill writes rows that already exist), weakening that to "a
statement exists and its SET list happens not to include `is_buggy` today".
Keeping them apart also leaves the `parkrun_run_modes.csv` git diff meaning
exactly one thing: a label changed. `tests/` asserts the property directly.

**Write-once is what makes a hand correction non-destructive.** Correcting a
label rewrites its `run_modes` row and loses the model's `confidence`; the
estimate is untouched, so the original call survives beside the corrected
truth. That is the gap this table closes — before it, Duncan's 12 Sep 2026
Cassiobury call (0.52, wrong) existed only in a git diff.

A row exists only once scoring was **attempted**; there is no `pending` status
and no eligibility flag. Which runs are in scope is a fact about the estimator
(`BUGGY_ATHLETES`, and each athlete's first buggy run), not about the run, so
storing it would freeze a copy of the configuration that goes stale the moment
the scope changes.

Backfill once with `python parkrun_pipeline.py estimates --backfill` (~33s for
the 103 runs in scope today); every refresh then scores only the week's new
ones. Both paths are the same function and the same anti-join, so they cannot
drift apart and a second run inserts nothing.

### `travel_times`
Drive time and distance from each athlete's **neighbourhood centroid** to
every live 5k parkrun reachable by road, Channel Tunnel or ferry
(`parkrun_core.routable`: mainland GB plus a Europe box — about 1,310 per
athlete), for the tab 5 planner. **Shipped** in the
deploy snapshot since 1 Oct 2026 (`SNAPSHOT_TABLES`), so the hosted app shows
drive times; what they can give away is a neighbourhood, which is what was
agreed. Written by every refresh (`apply_travel_times`, the first step of
`_finalize` — incremental, non-fatal, skipped where there is no homes file or
ORS key, off with `PARKRUN_TRAVEL=off`) and by `python parkrun_pipeline.py
travel [--athlete ID] [--force]` for a re-route when someone moves. The table
belongs to `parkrun_travel.ensure_table`, which `ensure_schema` calls, so
every DB has it.

| Column | Notes |
|---|---|
| athlete_id, event_id, provider | PK; provider is `ors` (a column so a future router is a new value, not a migration) |
| duration_s, distance_m | Free-flow driving; NULL when the router found no route |
| reachable | FALSE when the router found no route |
| dest_lat, dest_lon | The **event's** coordinates when routed, for move detection (> 200 m re-routes) |
| routed_at | |

**No origin column, by design.** The homes are neighbourhood centroids
(since 1 Oct 2026, not exact addresses), read from
`~/.config/parkrun/homes.csv` (outside the repo), and are never stored or
logged. ORS error bodies repeat the coordinate they reject, so the code logs
only the status and ORS's error code, scrubs coordinate-shaped numbers from
any other error text, and reports a bad homes row by line number, never by
value. A crossing is **not stored**: ORS's matrix endpoint folds it into the
time without saying so, so it is derived where it is shown
(`parkrun_core.crosses_water` — anything but a UK parkrun that
`is_mainland`, named boxes; the country test comes first because
`is_mainland` alone says yes to Dublin). That holds while every home is on
mainland GB.

### `event_countries`
Where each parkrun actually is, inside the country parkrun files it under:
the **child country**, for tab 5's flags and its two-level country filter.
United Kingdom's children are England, Scotland, Wales, Northern Ireland,
Isle of Man, Guernsey, Jersey, St Helena, Gibraltar, Falkland Islands and
Cayman Islands; South Africa's are South Africa, Namibia and Eswatini. Every
other country has none — no row means the child is the parent.

| Column | Notes |
|---|---|
| event_id | PK |
| child_country | e.g. `Wales`, `Namibia` |
| placed_by | `boundary` \| `nearest-boundary` \| `manual` (from the CSV) \| `nearest-parkrun` |

Seeded from `data/event_countries.csv` (1,665 rows, 5k and junior), placed
once on 4 Oct 2026 by point-in-polygon against Natural Earth 1:10m map units
— `nearest-boundary` for a beach pin just offshore, `manual` for Kambaku Golf
Club, which the 1:10m border puts 180 m into Mozambique. `apply_event_countries`
rebuilds the table every refresh (and `python parkrun_pipeline.py countries`):
the CSV, then every event it does not cover yet in a country with children
takes the child of the **nearest parkrun** it does cover, logged by name so a
new parkrun near a border can be checked and given a CSV row. Own table, not
a column on `events`, for the `course_difficulty` reason below. Shipped in
the deploy snapshot; the app falls back to child = parent on a database
without it.

### `course_difficulty`
External per-course difficulty score, used as a covariate by the buggy
estimator. Deliberately **its own table, not a column on `events`** —
`reconcile_events` inserts into `events` *positionally* inside a try/except that
only logs, so a 15th column would become a silent weekly "reconcile rolled back"
and new parkruns would stop appearing.

| Column | Notes |
|---|---|
| event_id | PK |
| parkrun_name | Name as published by the source |
| difficulty | 0.8 – 11.6 on a 0–12 scale; 12 = hardest |
| speed_rank | 1 = fastest; reference only |
| source, fetched_at | |

### `buggy_handicap`
Each athlete's multiplicative cost of pushing a buggy — the bridge used by
`v_head_to_head` when one mode has no runs in the window.

| Column | Notes |
|---|---|
| athlete_id | PK |
| handicap | `0.15` = a buggy costs 15%; since 23 Dec 2026 George 0.12, Duncan 0.05 (M5) |
| n_buggy_labels | Labels the measurement was based on |
| method | `default` (the placeholder) \| `measured` \| `agreed` (set by agreement, below the measured bar — Duncan) |
| computed_at | |

`migrate_m5_handicaps` (run by every seed and migration) moves George and
Duncan to the M5 values, but only from their exact pre-switch values, so a
later re-measurement is never overwritten.

Seeded with one row per athlete at the placeholder, `INSERT OR IGNORE` so a
measured value is never overwritten. The row **must** exist: a missing one would
NULL a head-to-head target and silently drop that runner from the contest.

---

## Analytics layer

The comparison features are **derived from `results`**. They are deterministic
from the stored data, so they are DuckDB **views** (`v_results_moded`,
`v_overlap`, `v_head_to_head`, `v_saturday_targets`) — always live, no
duplication, no staleness; only the date-anchored `current_targets` is
materialised.

`v_results_moded` is the base view the mode-aware queries read: `results` plus
`coalesce(is_buggy, FALSE)` and a `mode` of `buggy`/`nonbuggy`. It is created
**first** in `ensure_views()` — DuckDB resolves a view body at creation time, so
anything referencing it must come after. The `coalesce` is deliberate: a missing
label degrades to the old non-buggy behaviour rather than NULLing a mode.
Created/refreshed by `ensure_views()` and `update_current_targets()`. The cohort
is fixed (3 athletes); `ATHLETE_NAMES` in the pipeline is the single source for
the per-athlete column names. The **cumulative 1st-place trend** (Tab 2) and the
**head-to-head map** (Tab 5's head-to-head view, `where_next.py`) are derived
from `v_head_to_head` (+ `events` coordinates for the map) — no extra views.

### Feature 1 — participation overlap (`v_overlap`)
A **shared occasion** is a unique `(event_id, run_date)` (same event, same day =
physically together). The view is occasion-level with `has_<name>` boolean flags
+ `n_athletes`. From it the app derives:
- **Venn** — the 7 **exclusive** regions (A-only, …, A&B-not-C, …, all three).
  Regions partition all occasions and sum to the total.
- **Per-athlete breakdown** — for each athlete: solo / +one other / +both
  ("alone" = relative to the three tracked athletes, not "only runner present").

### Feature 2 — head-to-head (`v_head_to_head`)
A **head-to-head** is an occasion where ≥ 2 of the cohort ran. Placing is
**form-adjusted**, not actual finish order (the three differ hugely in pace):

1. **Target** per participant (M5, since 23 Dec 2026) = the **midpoint of the
   2nd and 4th-best, to the nearest second, a half rounding up** (since
   23 Dec 2026; a bridged target is rounded once, after the handicap) of their **latest 13** runs in `[date−182, date−1]` **of
   the same mode** (buggy / non-buggy — see `run_modes`), min **1** run; with
   3 runs the 2nd and 3rd, 2 the best and 2nd, 1 that run. Window excludes the
   event day; a same-day double cut at the 13th keeps the slower. Until
   23 Dec 2026 it was the median of the same-mode runs in `[date−91, date−1]`.
2. **Handicap bridge** — when that mode has **no** runs in the window, the
   target is bridged from the *other* mode using the athlete's `buggy_handicap`
   `h`: a buggy run gets `× (1 + h)`, a non-buggy run `÷ (1 + h)`. Division, not
   `× (1 − h)`: only division makes the two directions compose back to the
   starting value. `target_basis` records which of the four cases applied —
   `buggy`, `nonbuggy`, `nonbuggy+handicap`, `buggy-handicap`.
3. **`pct_diff` = round((actual − target) / target × 100, 2)** — faster than form
   is negative. **Unchanged** by the mode split.
4. **Placing** = `rank()` over `pct_diff` **ascending** (most-beat-your-form = 1st);
   **standard competition ranking** (ties share a rank, e.g. 1-1-3). **Unchanged.**
5. **Demote rule** — only participants with a valid target are ranked. Need ≥ 2
   rankable for a contest; a 3-way where one lacks a target becomes a 2-way
   (and `classification` reflects the ranked set). **Unchanged**, but it now
   bites far less often — see below.

The change is scoped to **the target only**. Steps 3–5 are the same arithmetic
they always were.

Each row carries `classification` (e.g. `George vs Raju`, `George vs Raju vs
Duncan`: names in display order, `list_position` over `parkrun_core.ATHLETE_IDS`,
not alphabetical since 2 Nov 2026), `n_ranked`, `actual_seconds`, `target_seconds`, `n_window`, `pct_diff`,
`place_rank`, `is_buggy`, `target_basis`. The app shows a per-head-to-head table
+ a 1sts/2nds/3rds leaderboard.

**The bridge makes *more* contests rankable, not fewer.** Previously a
participant with no same-mode history had `n_window = 0` and was demoted; now
they get a bridged target instead. Only a participant with **no runs at all** in
the window is still demoted.

**Labelling a past run retroactively changes the record.** A new `run_modes` row
changes that run's target, therefore its `pct_diff`, possibly its `place_rank`,
and therefore the head-to-head leaderboard and the cumulative-1sts curve — back
to 2023. This is intended (the old numbers pooled buggy and non-buggy runs into
one target, which penalised buggy runs by ~4.5pp and flattered non-buggy ones
by ~0.2pp — the median barely moves for a slow minority), but it
means head-to-head results are **not** immutable. The tab-2 explainer says so.

Note: `v_overlap` counts **all** co-participations; `v_head_to_head` counts only
**rankable** ones — so the two totals can differ (occasions where a participant
has no runs at all in the window). Bridged targets narrow that gap without
closing it.

Caveat (accepted): the target averages across all courses in the window, but a
head-to-head is at one specific course — **course difficulty is still not
adjusted for here.** `course_difficulty` exists, but it is a covariate for the
buggy *estimator*, not an adjustment to the head-to-head target. Do not read the
table's presence as a fix for this.

### Feature 3 — Saturday form targets (`v_saturday_targets`)
Each athlete's current-form **target per mode** evaluated on **every parkrun
day** — every Saturday plus 25 Dec and 1 Jan — from the first run to the
**target day** (the next parkrun day after the later of the latest run and the
last Saturday on or before `max(current_targets.refresh_date)`; no
CURRENT_DATE). The last row is tab 2's "Target for {date}"; the name is kept
for its readers. Evaluated using the **same M5 rule** as the head-to-head target: the
2nd/4th-best midpoint, to the nearest second (a half up), of the latest 13 same-mode runs in `[Saturday−182,
Saturday−1]` (excludes the day), valid when ≥ 1 run in the window. Saturdays with no runs in the window are
omitted (the Form-tab line breaks there, never drops to zero). Columns:
`athlete_id`, `athlete_name`, `run_date` (the Saturday), `mode`,
`target_seconds`, `n_window`.

That `n_window >= 1` filter is also what stops an athlete who has never pushed a
buggy getting a phantom buggy line — no special-casing by athlete is needed.

**The handicap bridge is deliberately NOT applied here** (nor in
`current_targets`). Bridging every Saturday would draw an imaginary buggy form
line back to 2017, for a buggy that did not exist. A bridge is a device for
judging one specific contest fairly, not a claim about historical form. So this
view equals `v_head_to_head.target_seconds` on shared athlete/date pairs **only
where the head-to-head used a same-mode target** (`target_basis` of `buggy` or
`nonbuggy`); on a bridged row the two legitimately differ.

---

## Refresh pipeline spec

Triggered on a schedule (**Sat 14:30** and **Sun 11:00** Mac-local, via the
launchd agents, plus a missed-weekend login prompt) **and** ad-hoc
(`scripts/parkrun_refresh.sh`, or the pipeline CLI directly) — every trigger
runs the identical process. The two paths are independent.

### Path A — events reconcile (Transaction A)

1. Download live `events.json`.
2. **Corruption gate** — abort the reconcile (keep existing data, log a visible
   warning) unless ALL hold:
   - HTTP 200;
   - valid JSON with `countries` + non-empty `events.features`;
   - sampled feature has `id` + `properties.EventShortName`;
   - feature count ≥ **95%** of the stored event count (guards truncated
     downloads). *Skipped on first run — no prior count exists.*
   - A failed gate **does not block Path B.**
3. If the gate passes, in one transaction:
   - Insert new events (`live=TRUE`, `first_seen=today`, `last_seen_live=today`).
   - Update changed fields on existing events.
   - Matched events → `live=TRUE`, `last_seen_live=today`.
   - Missing events → `live=FALSE`. **Never touch `source='manual'` rows or
     overwrite curated fields** (only flip flags).
   - Unknown `country_code` → **warn only**, resolve name to `Unknown`; never
     block the load. Add the missing row to `country_lookup.csv` by hand later.

Notes: `live` may legitimately flap (event vanishes one week, returns the next) —
accepted, no hysteresis. `last_seen_live` means "last reconcile seen," not "last
Saturday" (a skipped gate doesn't advance it).

### Path B — results upsert (Transaction B, all 3 athletes together)

1. For each athlete, scrape `/all/`; parse the last `<table>`.
2. Resolve each scraped event name → `event_id` via `short_name` join
   (`seriesid = 1`). Unmatched names are flagged in an **unmatched-names report**
   (today only Victoria Dock, handled by its manual row).
3. UPSERT all rows on `(athlete_id, run_date, event_id)` — insert new, update
   changed (catches retroactive time/age-grade/PB corrections).
4. Wrap all three athletes in **one** transaction; if any athlete's page fails,
   roll back all three and retry (results stay internally consistent).

After Path B, the refresh runs `apply_travel_times()` (routes any routable
parkrun missing a drive time, or one that has moved — most weeks nothing;
never fatal), then `apply_course_difficulty()` and `apply_event_countries()` (both from cached CSVs, no network), then `apply_rule_labels()` (labels any unlabelled run whose answer follows from a rule rather than a judgement — Raju has never pushed a buggy; write-once, so a correction always outranks it), then `apply_model_labels()` (the estimator, on George's and Duncan's unlabelled runs — **forward-only**: a run behind an athlete's label frontier is logged for hand review, never back-filled, because rewriting a head-to-head settled months ago would show up nowhere. `PARKRUN_ESTIMATOR=off` disables it, and an ImportError only warns — the refresh is the delivery path for the whole app and must not die for a missing optional dependency), then `build_model_estimates()` (records what the estimator makes of every in-scope run it has not scored yet — **write-once**, so the call survives a later hand correction instead of being erased by it; ~0.32s per run, so at most a second a week once backfilled), then `update_current_targets()` (snapshots today's
current-form targets), exports the results snapshot CSV and rebuilds
`data/parkrun_snapshot.duckdb`; `scripts/parkrun_refresh.sh` then commits and
pushes both — that push is what deploys the new data. The analytics views
are (re)created on every connection via `ensure_views()`.

### Bootstrap (empty DB)

1. Create schema (tables + analytics views).
2. Seed `events` from `data/parkrun_events.csv` (includes the Victoria Dock
   manual row); init `live`/`first_seen`/`last_seen_live` (manual row →
   `live=FALSE`, `last_seen_live=NULL`).
3. Seed `country_lookup` and `athletes` from their CSVs.
4. Full results scrape for all 3 athletes (no incremental shortcut).
5. Snapshot `current_targets`.
6. Corruption gate skips the 95% check on this first run.

---

## Version control

| Tracked (git) | Ignored |
|---|---|
| `data/parkrun_events.csv` (incl. Victoria Dock) | `*.duckdb` (binary source of truth) |
| `data/parkrun_results.csv` (versioned snapshots) | `data/events.json` (transient download) |
| `data/parkrun_run_modes.csv` (label audit trail) | |
| `data/course_difficulty.csv` (cached scores + aliases) | |
| `data/event_countries.csv` (child country per event) | |
| `data/country_lookup.csv` | |
| `data/athletes_lookup.csv` | |
| `data/parkrun_snapshot.duckdb` (read-only, deploy snapshot) | |
| `requirements.txt` | |
| `components/calendar/` (component static files) | |
| Python scripts | |

`parkrun_results.csv` is tracked deliberately: parkrun only serves *current*
results, so re-scraping cannot reproduce a past state — the committed snapshots
are the only historical record, and diffs form a per-refresh audit trail.

`data/parkrun_snapshot.duckdb` is a tracked **exception** to the `*.duckdb`
ignore (`!data/parkrun_snapshot.duckdb` in `.gitignore`). It is what a hosted
app serves, so it must be **parkrun-only** — built from scratch (parkrun tables
+ views copied across) so it can never carry the `personal_finance` schema that
lives in the dev DB `~/Documents/duckdb/my_database.duckdb`. Its catalog name
must differ from the `parkrun` schema (hence `parkrun_snapshot`, not
`parkrun.duckdb`) or `parkrun.v_overlap` becomes an ambiguous reference.
`bootstrap` and `refresh` rebuild it automatically (`build_snapshot()`);
`python parkrun_pipeline.py snapshot` rebuilds just that file. Commit + push the
regenerated snapshot to redeploy (Streamlit Cloud auto-redeploys on push).

---

## Repository files

| Path | Purpose |
|---|---|
| `parkrun_pipeline.py` | Loader: `bootstrap` / `refresh` / `status` / `snapshot` / `seed` / `motherduck` (Path A/B, DuckDB) + analytics views/targets + deploy-snapshot build + parkrun-only MotherDuck upload (`build_motherduck`). Also owns scraping (`scrape_athlete`) and time parsing (`time_to_seconds`). |
| `app.py` | **Entrypoint only.** `st.set_page_config` (one call is legal per run) + a one-page `st.navigation([...], position="hidden")` mapping `/` → `parkrun_app.py`. It routed `/buggy-handicap` → `handicap_page.py` too until 8 Oct 2026; kept as `st.navigation` so a second page is one `st.Page` away with no sidebar nav list |
| `parkrun_app.py` | Streamlit front end (6 tabs: overlap + personal bests · head-to-head summary · head-to-head detail · form/target-time · where they meet (head-to-head map + planner, layout in `where_next.py`) · what the model guessed) reading the `parkrun` schema read-only; DB path resolved via `PARKRUN_DB` env/secret (incl. `md:` MotherDuck), else the bundled snapshot. Auto-reloads on new data via the shared `data_version()` cache key (**`parkrun_ui.py`** — see that row); 🔄 Reload button clears the cache manually. A page script: no `set_page_config` of its own |
| `where_next.py` | Tab 5, "Where they meet": the view toggle, the head-to-head view and the planner (overlapping layers in a tree, `LayerTree` over folium's `TreeLayerControl`, drawn browser-side by `JsMarkers`; `done_marker` / `open_marker` with the recommendation number; the in-view counter; `range_filter`, a two-ended slider kept in step with two number boxes, one line on a phone via `RANGE_ROW_CSS`; the opening defaults and `planner_cleared`; `results_table_html`, the sortable HTML results table) and its pure `plan_candidates`. Also home of `_pie_svg` / `h2h_venues`, the head-to-head pies, which moved here from `parkrun_app.py` when this tab took over from the head-to-head-only map |
| `parkrun_travel.py` | Pipeline-side only (imports `requests`): routes each home to every road-reachable parkrun (`parkrun_core.routable`) via OpenRouteService (OSRM was tried and dropped), incrementally, into `travel_times`. Homes from `~/.config/parkrun/homes.csv`, ORS key from `ORS_API_KEY` or `~/.config/parkrun/ors_key` |
| `docs/STYLE.md` | **The style guide** — stat slots (label above value above note, the shared `stat_*` helpers), the chart zoom lock, the filter conventions. Read it before adding a number, a chart or a filter |
| `buggy_estimator.py` | The per-run buggy estimator: four causal features (same-course excess via the shared `add_baselines` cascade, 91-day form residual, course difficulty, and the athlete's buggy share at *this* event since their first buggy run — shrunk toward their era-wide rate by `EVENT_RATE_PRIOR` pseudo-runs, so a first visit to a course asserts nothing rather than 0%). A same-sign residual streak and a trailing buggy rate were built and then **removed** on evidence: the streak fitted with opposite signs for the two athletes, and the trailing rate proved a near-substitute for the per-event share, keeping both being worse than keeping either — the reasoning is kept beside `FEATURES`, an L2 logistic regression per athlete fitted with `scipy.optimize`, and a walk-forward harness that scores every run from its own past only. **Class balancing is required, not optional** — at a 7% base rate the unbalanced fit never fires once. The half-life for recency decay is tuned inside the walk-forward on log-loss (accuracy is degenerate at a low base rate) and floored on effective positives. The per-event share is exempt from z-scoring (`RAW_FEATURES`) — it sits at exactly 0 for the pre-buggy decade, so standardising against that makes every in-era value an outlier. Imports no streamlit, so `scripts/export_buggy_review.py` can share `add_baselines` and the sheet and the model see identical evidence. **Writes nothing itself** — `score_unlabelled` returns the calls and `parkrun_pipeline.apply_model_labels` does the insert, so the model stays side-effect free and testable without a database |
| `streaks.py` | **The win/loss streak arithmetic**, imports only pandas: `win_streaks(h2h)` — one row per athlete × scope (each classification, plus `Any`): the current streak, the best-ever win streak (ties go to the latest) and `live` when the current streak is that record — plus `uk_date` ("3 Oct 2026"). Derived from `v_head_to_head`, no view of its own, so a buggy relabel moves a streak as it moves the placings. One implementation for the app and the bench |
| `milestone_config.py` | **The milestone list and the official milestone colours**, defined once (stdlib only). 10 is junior-only; columns above 500 appear only once someone has reached them or is next to. `FIRST_RUN_OUTLINE` for the "1st" column. A test fails if another module writes a milestone colour out again. Also `UNIQUE_STEP` / `UNIQUE_MILESTONES` (50, 100 … 2,000), the unofficial ladder `venue_matrix.py` reads, which carries no colours |
| `milestones.py` | The milestone arithmetic, pure (no streamlit, no DB): `milestone_summary(run_dates, junior=, today=, ladder=)` → total, first/last, days since each, days from first to latest run, every milestone reached (date, days since first, days since the previous milestone) and the next one with runs to go. The Nth run is the Nth sorted date, **never `run_number`**, which is the *event's* run number. `ladder` replaces the official list (the unique-parkruns matrix passes `UNIQUE_MILESTONES`), and `junior` is then ignored |
| `milestone_matrix.py` | Tab 1's **milestone matrix** (beneath the company section; the unique-parkruns matrix follows it): one row per runner in `ATHLETE_COLORS` order, each buggy runner followed by an indented `↳ with buggy 🛒` **junior row** — their buggy runs counted as the child's own tally, the only rows that can reach the 10. An `st.html` table (per-cell borders and tooltips), scrolling sideways on a phone with names pinned. Theme colours use CSS `light-dark()`, reading the `color-scheme` Streamlit sets on `.stApp`, because `st.context.theme` can disagree with the page; the server's guess is only the fallback. Also home of what both tab 1 matrices share — `load_milestone_runs` and the table pieces `table_css(prefix, …)`, `table_html`, `name_cell`, `reached_body`, `togo_body`, `ring_badge` — one copy, so a layout fix lands in both |
| `venue_matrix.py` | Tab 1's **unique-parkruns matrix**, beneath the milestone matrix: when each runner first ran their 1st, 50th, 100th … different parkrun (`UNIQUE_MILESTONES` in `milestone_config.py`, multiples of 50), the parkrun named in each tooltip, and their latest new one. Same `milestone_summary` arithmetic fed first-visit dates and that ladder; formatting helpers shared with `milestone_matrix.py`. **Neutral greys, never the official milestone colours** — these are not parkrun milestones. One row per runner, no junior rows. Section "Different parkruns". Columns: the count with "of N runs" beneath (from the milestone matrix's own frame, `load_milestone_runs`, so the two totals agree), the 1st (date and venue), each multiple of 50 up to the furthest anyone has reached or is next to (the next one dashed, with new parkruns to go), and the latest new parkrun (name and date) |
| `h2h_streaks.py` | Tab 2's win/loss streaks heatmap: layout only (an `st.html` table), over `streaks.py` |
| `streaks_proto.py` | Dev-only design bench on port 8504 (`docs/DEV.md`): four candidate streak views — scorecards, diverging bars, timeline, heatmap — side by side, with a long-names stress test. Nothing imports it |
| `estimator_tab.py` | Tab 6 — what the estimator guessed, per run. Reads `model_estimates` joined to the label; four `st.multiselect` filters on one empty-means-all rule, each option carrying a count of what the *other* filters leave. The filters **split in two and the split is the design**: year/parkrun choose which runs, so the reliability tiles answer to them; model-call/review select on the outcome, so the tiles ignore them — an accuracy computed after "wrong only" reads 0% by construction. Imports no `buggy_estimator` and no scipy: scoring happened in the refresh, this is a plain SELECT |
| `buggy_handicap.py` | The handicap measurement, imported by the dev-only `label_impact.py` (and by the hosted `handicap_page.py` until it was removed, 8 Oct 2026): per athlete, the runs between their first and last buggy run, split by mode — mean/SD/median, density curves with a rug of the real runs, and three estimates (raw difference in means, course fixed effects, the same plus a form-drift term). Recommends a value only when the estimates agree in sign, the raw interval clears zero, and there are ≥ 8 buggy runs. **One implementation only** — the `_winning_margin` rule applies: a second copy would make a method difference indistinguishable from a rounding one. Needs `scipy` |
| `method_impact.py` | The pre-buggy head-to-head method against the current one: per-occasion verdicts (filterable to what changed and/or what used the handicap bridge) and paired victory charts. Imported by `label_impact.py` (dev-only). Reads `v_head_to_head_legacy` — **retired numbers**, which is why every column and caption here says old-against-new |
| `parkrun_core.py` | **Facts every part of the project must agree on**, and the one module that imports nothing but the standard library — that constraint is why it exists. The cohort (`ATHLETE_NAMES`, `BUGGY_ATHLETES`), the 91-day `TARGET_WINDOW_DAYS` (the estimator's form window), the head-to-head target's `TARGET_LOOKBACK_DAYS` (182) / `TARGET_RUNS` (13) and `pair_ranks`, the `LABEL_SOURCES`/`TRAINING_SOURCES` vocabulary, and `resolve_db`. `parkrun_pipeline.py` owns these naturally but imports `requests` and `bs4`, and the hosted app installs neither — so before this each side kept its own copy and `TARGET_WINDOW_DAYS` was written out three times, kept in step by a test that read the pipeline's *source text*. Anything only one module needs stays in that module |
| `parkrun_calendar.py` | **The calendars** (see Visualisations): the week scheme, the SQL and frames behind it, every renderer, and the two ways a drawing is embedded — `embed_svg` for a read-only grid and `svg_component` for tab 3's clickable one. Imports streamlit but no plotly. Holds more schemes than the app ships (five head-to-head colourings, three phone layouts) because `calendar_proto.py` compares them; the app picks one of each |
| `components/calendar/` | The declared Streamlit component behind tab 3's picker — `index.html` (the postMessage protocol, hand-written, no build step) and `detail.js` (the bottom sheet and the floating label, **shared** with the read-only calendars so the two cannot behave differently). Static files, committed, served by Streamlit from the app's own origin — which is what lets the sheet reach the parent document |
| `calendar_proto.py` | Dev-only design bench on port 8503 (`docs/DEV.md`). The only place the five head-to-head colour schemes, the three phone layouts and the five per-year tally treatments can be seen against each other. Nothing imports it; deleting it costs the app nothing |
| `parkrun_ui.py` | Shared UI layer imported by **both** apps: DB resolution, `data_version`, `ATHLETE_COLORS`/`MEDAL`, `fmt_time`, `fmt_n` (every displayed number, thousands comma — docs/STYLE.md § Numbers), `flag` / `COUNTRY_ISO`, the buggy display helpers (`BUGGY_GLYPH`, `mode_suffix`, `mode_text`, highlight colours), `_h2h_headline`, `_victory_fig` and `_winning_margin`, plus `show_chart` (every plotly chart, zoom-locked), `closable_popover` (every popover, with a Close button on a phone) and the `stat_*` slot helpers (docs/STYLE.md). **`data_version` is the cache key for both apps** — `max(scrape_timestamp)` plus `max(set_at)` and `count(*)` from `run_modes`, since labels are edited out of band and never move the scrape timestamp; 60s TTL. It lives here for the `_winning_margin` reason: two copies that drifted would have the two apps disagreeing about whether the data had changed. `_winning_margin` must exist **once only** — `label_impact.py` diffs old against new, so a second copy of that arithmetic would make a method difference indistinguishable from a rounding one |
| `label_impact.py` | **Dev-only** (its own port): *What the buggy costs* and *What labelling changed*, over the shared modules, driven against an isolated dev DB. Was the twin of the hosted `/buggy-handicap` page until that page was removed (8 Oct 2026); now the only place these analyses are drawn. Layout only |
| `scripts/run_local.sh` | Local dev launcher: venv + isolated `data/parkrun_dev.duckdb` (built via `pipeline seed`, **not** `cp` — the committed snapshot carries only the views it had when last rebuilt) + `streamlit run`. Under `PARKRUN_LABEL_AUDIT=1` it also builds the legacy views and starts `label_impact.py` on a second port (see `docs/DEV.md`) |
| `scripts/parkrun_refresh.sh` | Master refresh from this Mac (manual or scheduled — the one code path): pull clone → seed the local source-of-truth DB if absent → pipeline → audit-file push (fatal; this is the deploy) → freshness stamp → notification. The success notification carries the estimator's calls for the week, read from `$STATE_DIR/last_estimates.txt` (the `last_refresh_epoch` pattern) — one line per call with its confidence and the measured reliability of that *kind* of call. `notify_lines` exists because AppleScript has no `\n` escape and a real newline in `osascript -e` is a parse error, so lines are joined with `return`; quotes are escaped first, since a parkrun name is free text |
| `scripts/parkrun_autorefresh.sh` | Scheduling policy calling the master (launchd agents run self-syncing deployed copies at `~/.config/parkrun/`, Sat 14:30 + Sun 11:00 + missed-weekend login prompt — see `docs/DEPLOY.md` § Scheduled refresh) |
| `scripts/sync_working_copy.sh` | `sync_working_copy()` — sourced by `parkrun_refresh.sh` (after the freshness stamp) and by `run_local.sh` (`--fetch-only`). Always fetches the `~/Documents` working copy; fast-forwards it only when the tree is clean **and** the branch is `main`. Every path returns 0 — it can never fail a refresh. No-op under launchd (TCC blocks `~/Documents`) |
| `scripts/fetch_course_difficulty.py` | One-off fetch of the published UK course-difficulty scores to `data/course_difficulty.csv`. Run by hand; the refresh applies the cached CSV and never touches the network for it |
| `scripts/export_buggy_review.py` | The buggy review sheet: **export** (one tab per athlete, evidence only — no estimate), **`--import`** a returned workbook, **`--backfill`** every unreviewed run as `rule` (largely superseded — the refresh now applies rule labels itself). Dry-run by default, writes only with `--apply`, never overwrites an existing label, refuses to write to the deploy snapshot. Needs `openpyxl`, deliberately not in `requirements.txt` |
| `scripts/build_app_icon.py` | Builds the **app icons and web app manifest** from `assets/app_icon_black_bg.jpg` (since 9 Oct 2026): `static/apple-touch-icon.png` 180, `logo-192.png`, `logo-512.png`, and `manifest.json` (`short_name` **p&b**, theme/splash `#1f1e19` sampled from the source). The egg sits inside Android's maskable safe circle, so `purpose: "any maskable"` crops only background. Needs Pillow (already installed by streamlit). The iPhone label comes from the `apple-mobile-web-app-title` meta that `parkrun_app.py` injects — keep it in step with `SHORT_NAME` |
| `assets/app_icon_black_bg.jpg` | 1024×1024 raster source, **active** logo: three runners in the athletes' colours round a fried egg, a buggy, a finish flag and `p&b`, on black |
| `assets/app_icon_cream_bg.jpg` | The same logo on cream — used only for tab 1's title icon in a light theme |
| `scripts/build_logo.py` | Builds the two **retired** vector logos as SVGs only (it rasterised `toast` into `static/` until 9 Oct 2026; it no longer writes there, so running it cannot overwrite the live icons). Lettering is DejaVu Sans Bold converted to SVG paths. Needs `fontTools` + `matplotlib`, deliberately **not** in `requirements.txt` |
| `assets/logo-toast.svg` | Retired logo: `PR&B` on a slice of toast, letters in the three athletes' colours (generated) |
| `assets/logo-runners.svg` | Retired alternative: three runners in `ATHLETE_COLORS` on a fried egg (generated) |
| `static/logo-512.png` | `page_icon` source (the browser-tab favicon) and the manifest's 512 icon |
| `static/logo-192.png` | The manifest's 192 icon |
| `static/manifest.json` | Web app manifest Android installs from (generated by `build_app_icon.py`). Since 2 Nov 2026 its icons, and the injected apple-touch-icon, are absolute `raw.githubusercontent.com` URLs to `static/` on `main` (`ICON_BASE`): Streamlit Cloud has answered every binary file under `app/static/` with a 500 since 14 Oct 2026, which silently stopped Android installs. The manifest itself is JSON and still served. Revert to `./` once Cloud serves PNGs again |
| `static/apple-touch-icon.png` | 180×180 for the iOS "Add to Home Screen" icon, served at `/app/static/` |
| `static/title-icon-dark.jpg`, `static/title-icon-light.jpg` | 320×320 icons beside tab 1's title (`render_title` in `parkrun_app.py`), black for a dark theme and cream for a light one, swapped by a `light-dark()` mask so they follow the theme actually shown. One title line tall on a wide screen; on a phone the title is set as two fixed lines with the font scaled to fit, and the icon is two lines tall (generated by `build_app_icon.py`) |
| `.streamlit/config.toml` | `enableStaticServing = true` so `static/` is reachable at `/app/static/` |
| `tests/` | pytest suite, run from the repo root. **pytest is dev-only, deliberately not in `requirements.txt`** (same convention as `openpyxl` and `cairosvg`). 288 cases (23 Dec 2026; `test_targets.py`, 23: the M5 SQL against `pair_ranks` at 1–15 runs, NULL with no runs, the same-day cut); only `test_ui.py`'s app smoke runs read a database (the committed snapshot, read-only). `test_where_next.py` (124: planner, the two-level country filter and child-country flags, the nearest-parkrun placement, head-to-head filter, range ends and caps, the lamp and circle markers, the overlapping layer tree, the GB opening view, the results table, mainland boxes, `routable` / `crosses_water`, travel top-ups with a fake HTTP session, and the privacy contracts that `travel_times` ships with no origin column and that a failed travel step logs no coordinates), `test_ui.py` (17: no `st.plotly_chart` outside `show_chart`, no `st.popover` outside `closable_popover`, no count written without its thousands comma (`fmt_n`), a flag for every country in the lookup and every child country, the stat-slot order, newest-first years, the smoke run — which also checks tab 5's opening defaults, that the filter panel is a draft until Apply, Clear and the phone range rows — that filters survive being off screen, and that the web app manifest's `start_url` opens the site root, locally and behind Cloud's `/~/+/`, that the install icons point off Cloud and exist, and one athlete order — George, Raju, Duncan — with no alphabetical sort anywhere in the UI), plus: `buggy_estimator` (51 — four of them cross-module contracts, that `TARGET_WINDOW_DAYS`, the label vocabulary and the cohort each have exactly one definition in `parkrun_core.py`; six covering `score_runs`, and one that reads the pipeline's source to assert nothing UPDATEs `run_modes` but the vocabulary rename) the win/loss streaks (20: a three-way 2nd is a loss, a dead heat a win for both, "Any" pooling in date order, best-ever ties to the latest, a single result, all wins, `live`, UK dates, the heatmap columns and `best_period`'s "–now"), the milestone arithmetic (`test_milestones.py`, 14: zero and one run, a total exactly on a milestone, the junior-only 10, same-day doubles, day counts against today, and one definition of the list and colours — no other module writes a milestone colour out), the milestone matrix (`test_milestone_matrix.py`, 7: the junior row beneath a buggy runner, the adult 10 dash, reached-cell tooltips, the dashed next cell, the first-to-latest column, columns above 500 only when reached or next, UK formats), the unique-parkruns matrix (`test_venue_matrix.py`, 5: the multiples-of-50 ladder, a custom ladder leaving the default alone, rows and columns, the tooltip naming the venue in no official colour, first visits from the milestone frame), and the calendar week scheme (16, including a parity check that the Python rule and `WEEK_SQL` agree, run against an in-memory DuckDB) |
| `docs/DEV.md` | Local dev workflow (incl. `PARKRUN_LABEL_AUDIT=1` for the label-impact app). Also **§ Deferred refactors** — streamlining that has been identified and costed but not done, each with value/risk/size, so the analysis is not redone every time the code looks tidyable. **Read it before starting a cleanup**; two items in it were considered and deliberately rejected. Also **§ Open decisions** — unsettled data-safety questions (the pipeline's default write target, whether the dev DB still needs a `parkrun` schema, a shrink gate on the committed artefacts), each with the options and what they cost |
| `docs/DATA.md` | The buggy labels: what each `source` means, how the training set grows, how to correct a label by hand |
| `docs/MODEL.md` | The estimator as built: the four features and why each survived, the fitted coefficients, every constant, class balancing and recency, the walk-forward numbers, and the features that were removed on evidence. **The fitted numbers move every refresh** — the reasoning is what is durable |
| `docs/learn-dbt/` | Twelve lessons for moving the derived layer (the `v_*` views) to dbt-duckdb by hand, each tied to this repo's SQL, with parity checks and folded solutions. Learning material only: no `dbt/` project exists yet (`TODO.md` § dbt with DuckDB) |
| `docs/DAG.md` | Three Mermaid DAGs: what starts a refresh, the pipeline's step order (Path A ∥ Path B, then `_finalize()`), and source → table → view → app tab lineage. **Hand-kept** — update it in the same change as a new `_finalize()` step, table or tab dependency |
| `docs/refresh-checks.html` | Every check a refresh runs, in order (shell start, Path A, Path B, `_finalize()`, delivery, scheduler), each tagged by what a failure does — stops the refresh, skips a step, warns only, or prevents a bad write — plus what nothing checks. Open it in a browser. **Hand-kept** snapshot of `2955487`: update it in the same change as a check is added or removed |
| `docs/test-suite.html` | The pytest suite by file, every test as a sentence with its docstring, searchable, with counts and timings from one run (15 Dec 2026, 254 passed). **A snapshot** — it was generated once and the generator is not in the repo, so a new test does not appear until it is rebuilt |
| `docs/DEPLOY.md` | Deploy/ops: local source-of-truth DB + snapshot delivery, scheduled refresh, rebuilding/seeding, retired MotherDuck path (secret flip, tokens, re-seed) |
| `TODO.md` | The to-do list: unscoped visualisation ideas plus concrete requests, each with its open questions. An item moves to **Current status** when it ships |
| `requirements.txt` | Pinned deps: the web app, then the pipeline (requests, bs4, lxml, html5lib, and scipy for the estimator). One file, so Streamlit Cloud installs the pipeline's too |
| `data/parkrun_events.csv` | Event catalogue (events.json dump + Victoria Dock) |
| `data/country_lookup.csv` | country_code → country_name |
| `data/athletes_lookup.csv` | Athlete names + DOB |
| `data/parkrun_results.csv` | Results snapshot exported by the pipeline (keyed on event_id) |
| `data/parkrun_run_modes.csv` | Buggy labels exported by the pipeline — the audit trail for labels, most of them now written by the estimator. **Write-only: one writer, no readers** |
| `data/course_difficulty.csv` | Cached course-difficulty scores + hand-maintained `alias_of` column |
| `data/event_countries.csv` | Child country per event (England, Namibia ...) for tab 5's flags; hand-maintained after the 4 Oct 2026 placement — add a row when the refresh logs a nearest-parkrun guess |
| `data/parkrun_snapshot.duckdb` | Read-only, parkrun-only DuckDB the deployed app serves |
| `adhoc/` | One-off investigations using the parkrun data but **outside the app** — see `adhoc/README.md` |

**`adhoc/` is not part of the app.** Nothing there is imported by `parkrun_app.py` or
`parkrun_pipeline.py`, nothing runs on the scheduled refresh, and its extra
dependencies stay in per-topic `requirements.txt` files rather than the root one
— the app must remain deployable if the whole folder is deleted. Each topic
tracks its README, changelog, scripts and small `results/`; generated artefacts
(`output/`) and cached API responses (`.cache/`) are gitignored.

Run the pipeline: `PARKRUN_PIPELINE_DB=<target> python parkrun_pipeline.py refresh`
(auto-bootstraps an empty DB). **Always name the target.** With the variable
unset the pipeline writes `~/Documents/duckdb/my_database.duckdb`, and against
an empty schema there `refresh` silently becomes a full re-bootstrap whose
`_finalize()` overwrites three committed artefacts — including
`data/parkrun_run_modes.csv`, which nothing reads back. See `docs/DEV.md`
§ Open decisions.
Run the app locally against the full dev DB: `PARKRUN_DB=~/Documents/duckdb/my_database.duckdb streamlit run app.py`.
Run the app against the bundled snapshot (as hosted): `streamlit run app.py`.

---

## Technology stack

Python · requests · pandas · BeautifulSoup4 · lxml · DuckDB. Front end:
Streamlit · plotly · matplotlib-venn · folium/streamlit-folium (map) ·
hand-emitted SVG (the calendars) with one hand-written Streamlit component
(`components/calendar/`, no build step, no JS toolchain).

### Environment

- Python 3.14 venv: `~/Documents/Python scripts/env` (has requests, pandas,
  bs4, lxml, html5lib, duckdb 1.5.4; front end: streamlit, plotly, matplotlib,
  matplotlib-venn, folium, streamlit-folium).
- DuckDB database: `~/Documents/duckdb/my_database.duckdb`.

---

## Visualisations

**Built (`parkrun_app.py`, 6 tabs)** — plus, dev-only, `label_impact.py` on its
own port (2 tabs: *What the buggy costs* · *What labelling changed*), layout
over the shared `buggy_handicap.py` / `method_impact.py` (`docs/DEV.md`). The
hosted `/buggy-handicap` page that showed the same two tabs was removed on
8 Oct 2026:
- **Tab 1** the title with the app icon at its right (`render_title`; never
  taller than the title text — one line, or two on a phone) + the
  **participation calendar** ("When do they run?" — see below) +
  participation overlap / Venn (`v_overlap`) + per-athlete company +
  **personal bests + latest run** (see below; moved from tab 2 on 2 Nov
  2026) + the **milestone matrix** (`milestone_matrix.py`; buggy runs as junior rows) +
  the **unique-parkruns matrix** (`venue_matrix.py`; 1st then every 50th
  different parkrun, neutral greys).
- **Tab 2** form-adjusted head-to-head summary (`v_head_to_head`,
  `current_targets`): the
  head-to-head explainer, current-form targets (see **Buggy mode in the UI**),
  latest head-to-head, record leaderboard (3rd place shown only for the 3-way /
  All, each placing annotated with how many were run with a buggy), the
  **win/loss streaks heatmap** (`h2h_streaks.py` over `streaks.py` — one row
  per runner, columns any / vs each runner / three-way, own cell hatched; each
  cell the current streak spelled out with its start date, then the best-ever
  win streak by month and year, a live record marked LIVE and running "to
  now"; green wins, red losses, depth relative to the longest current streak;
  a win is 1st, a dead heat a win for both; ignores the classification and
  year/season filters; swipes sideways on a phone with names pinned), and a
  **cumulative 1st-place finishes** trend (requires a head-to-head; year/season
  filterable; hover names the winning parkrun).
- **Tab 3** head-to-head detail (drill into a single contest): the filters
  (the classification dropdown here also offers **Involving <runner>** —
  every head-to-head that runner was ranked in, two- or three-way;
  the options are tab 3's only (`CLASS_OPTS_BY_RUNNER`, matched by
  `class_matches`) — tab 2 and tab 5 keep the plain list), the
  **head-to-head calendar picker** (see below), then — for the chosen contest —
  a scoreline one-liner (winner, % vs form, winning margin, note on any
  3rd-placed finisher — all 2 dp), a **victory lollipop chart** (raw `pct_diff`
  per athlete from the on-form baseline, x-axis reversed so faster-than-form
  points right, 1st–2nd winning margin bracketed, winner on top), then the
  results table.
- **Tab 4** **form — target time by Saturday** (`v_saturday_targets`): one line
  per **(athlete, mode)** — solid regular, dotted with a buggy — mm:ss axis
  **reversed, faster at the top**, each line ending at the target day,
  year/season filter, line breaks across >182-day gaps, axes rescale when a
  line is hidden via the legend (one `legendgroup` per line, so a click hides
  a runner's regular or 🛒 line alone).
- **Tab 6** **what the model guessed** (`estimator_tab.py`, `model_estimates`):
  per athlete, a reliability strip, a **confidence chart** — every call placed
  on a 50-100% axis in two lanes by direction, wrong calls drawn last as open
  rings so they sit above the crowd — and the table of calls. Four shared
  multiselect filters. No threshold line on the chart: both calls ever made
  below 60% were wrong, but that is n=2, and drawing it would assert a rule the
  data does not support.
- **Tab 5** **where they meet — and where next** (`where_next.py`; Folium +
  OpenStreetMap): see Current status. Two views, both opening zoomed to their
  opening markers on mainland Great Britain. The
  **planner** (the default) shows every regular parkrun and recommends the
  next one. The **head-to-head** view draws one pie marker per venue, sized by
  count and split by wins per athlete, once a classification is selected.
  Its tooltips count buggy wins **per athlete** (`George 2 (1 🛒)`), since a
  trailing total would be ambiguous about whose wins it counted.

### Participation calendars

GitHub-contributions grids, drawn as hand-emitted **SVG** by
`parkrun_calendar.py` and shared by two surfaces: tab 1's overview and tab 3's
head-to-head picker. SVG rather than plotly because the look *is* a fixed
geometry (11px cell, 3px gutter) and plotly sizes markers in pixels while
sizing axes in fraction-of-container, so a 53-column grid drawn with markers is
correct at exactly one window width.

**Weeks are counted from 1 January**, not by the ISO calendar: week 1 is 1-7
Jan and every week after is a fixed 7 days, so every year has exactly 53
columns and the last is a **leftover** — 31 Dec alone, or 30-31 Dec in a leap
year. ISO weeks were the first choice and were wrong here: they put a run on 1
January in the previous year's row and give some years 53 weeks and others 52,
which needed a caveat under every calendar. The rule exists twice, once per
language — `week_of_year` / `week_of_year_series` in Python and `WEEK_SQL` for
DuckDB — and `tests/test_calendar.py` asserts they agree. `floor(...)::INT`,
never a bare `::INT`: DuckDB's cast **rounds**, which silently pushed late-
December runs into week 53 the first time these numbers were computed.

**The week-53 square is drawn only where it could hold a parkrun** — where the
leftover contains a Saturday, or where somebody ran in it anyway
(`stub_visible_years`). Across 2007-2026 that is 2011, 2016 and 2022, so 11 of
13 year rows lose a column that could never be filled. It was drawn half width
for a while to mark it as a stub; that is unnecessary now it only appears where
it is real, and a runt column read as damage rather than as meaning.

**Tab 1 — "When do they run?"** One square per athlete-week, in that athlete's
colour, hatched when the week included a buggy run. *Side-by-side* stacks all
three inside each year; *Individual* gives each their own grid starting at
their first parkrun (a jump in the year sequence gets real space and a label —
years missed *after* starting stay as empty rows, because those are real
absences). A **year multiselect** defaults to the most recent year; clearing it
shows every year. Break rows are suppressed whenever the year set is a
selection rather than the whole span — a gap the reader made is not a gap in
anyone's running. End-of-row totals count parkruns, not squares.

**Tab 3 — the picker.** One row per year, filled only where a head-to-head
happened, coloured by who won and split diagonally when a week had two winners
(either a dead heat or two contests taken by different people). It carries the
filter state: weeks the filters exclude are **faded, not dropped** (a dimmed
square stays clickable, which is how you leave the current filter), the
selected contest's week is boxed, and clicking runs select → focus that week →
back. Beside each year is a **share bar** of that year's wins, hatched over the
share won pushing a buggy; underneath is the standings legend. Both count only
what the filters select. A year's tallies are **wins**: a dead heat credits
both runners, so 2022 reads 24 against 23 head-to-heads and the standings sum
to 207 against 206 — which is why no row shows a "total" beside them.

**On a phone both grids swipe.** The SVG is drawn at its designed cell size and
the strip scrolls sideways (`unscaled`) rather than being squeezed to the
window: 53 columns across 390px is 4.9px a cell, a quarter of a 44px touch
target. Tapping a square raises a **bottom sheet**, built in the *parent*
document — a `position: fixed` element inside the frame is fixed to the frame,
which is only as tall as the drawing — and positioned off `visualViewport`, so
it stays on the bottom edge of what is actually being looked at and at a
constant apparent size however far the page is pinch-zoomed. A pointer that can
hover gets the floating label instead; the sheet is armed only where
`(hover: hover)` is false.

**Tab 3's calendar is a declared component** (`components/calendar/`), not
`st.plotly_chart` and not `components.html`. It has to return clicks to Python
— they drive the dropdown, the filters and the focus state — and the two
built-in options both failed: an html iframe cannot talk back at all, and
plotly's click-to-select never runs on touch, so a **tap fired plotly's click
event and Streamlit dropped it** and the picker could not be used on a phone.
The component posts `{year, week, seq}`; `seq` is a click counter and is
load-bearing, because Streamlit discards a component value identical to the
last one and *clicking the same square twice is a real gesture here*.

**Sections.** Tabs 1-3 wrap each block in `section()` — a heading plus a small
Hide/Show button pinned to the right margin, on the heading's own line at every
width (Streamlit stacks columns below 640px; a media query scoped to the
`st-key-sec-*` container opts just those rows out). A button rather than
`st.expander` because Streamlit forbids nesting expanders and tab 2 already has
one. Tabs 4 and 5 have no toggle: each is a single block, so collapsing it is
what switching tabs already does.

**Personal bests** (Tab 1, `load_personal_bests()` + `render_personal_bests()`
in `parkrun_app.py` — no view; the SQL lives in the loader). Each athlete's **fastest**
run in three scopes — **All time**, **Last 12 months**, **Last 3 months** — with
the parkrun and the date. Both rolling windows are calendar intervals anchored
on `max(refresh_date)` and **inclusive of the anchor day**, so a run earlier
today counts; ties on time break to the earliest date. Note the 3-month window
is deliberately *not* the head-to-head's target window (latest 13 runs in 182 days) — these answer
different questions (best single run vs. baseline for a contest).

A **runs filter** above the boxes (`t1_pb_runs`, a segmented control: All
runs · Regular · Buggy 🛒) narrows the three scopes for all three runners
alike — under Buggy, Raju's slots read "no buggy runs".
`load_personal_bests(version, runs_filter)` is one cached query per value, the
value choosing a fixed `WHERE` fragment from `PB_FILTERS` (key → button label,
clause). The boxes, like the streaks heatmap, are in the fixed display order
(`ATHLETE_COLORS`: George, Raju, Duncan; by all-time best until 2 Nov 2026),
so switching the filter never reshuffles the boxes or drops a runner. Under Buggy the
times carry no 🛒, since the filter already says so. The latest run ignores
the filter.

Beneath the scopes, behind a rule and spanning the box, is that athlete's
**latest run** — time, parkrun, date, and 🛒 if it was pushed. It is ranked by
date, not time, so it needs its own window function rather than a fourth branch
of `scoped`; a same-day double breaks to the faster of the two. It is a strip
rather than a fourth column for two reasons: a fourth column squeezes the time
until the glyph wraps, which breaks the fixed-height alignment the whole block
depends on; and "most recent" is a different kind of fact from "fastest", so
sitting it in the same row would invite reading it as a fourth PB.

All four slots — the three scopes and the latest run — carry 🛒 when that run
was pushed (except under the Buggy filter, where `_timed(..., glyph=False)`
leaves it off), from one `_timed()` helper so they cannot disagree. The glyph is
set off by an explicit `PB_GLYPH_GAP` margin rather than a space: a space is set
in the time's tabular figures, which are wide enough that the glyph reads as a
sixth digit. A fastest run is rarely a buggy run, so the scope columns usually
show a bare time — that is the mark being an exception, not a bug.

The scope / time / date stack is the app's **stat slot** (`docs/STYLE.md`); tab
6's reliability tiles use the same helpers.

Layout: one bordered box per athlete (George, Raju, Duncan), the three
scopes side by side inside it — **on a phone too**. Streamlit stacks every
column below its own 640px breakpoint, which turned the three scopes into a
vertical list; the scope row is therefore wrapped in
`st.container(key=f"pb-scopes-{name}")` and a media query keyed on the emitted
`st-key-pb-scopes-…` class opts *just that row* back out (`flex-wrap:nowrap`
plus `flex:1 1 0` / `min-width:0` — Streamlit's per-column min-width is what
actually forces the wrap, so `flex-wrap` alone does nothing). The athlete boxes
themselves still stack on a phone — three of those side by side would be
unreadable — and no other column layout in the app is touched.

**Phone type sizing hangs off the whole block** (`st-key-pb-block`), not off the
scope rows: the latest-run strip sits outside those rows, so scoping the sizes
there left it at desktop size while the scopes shrank, and the four slots
disagreed. One selector covers all four — `STAT_PHONE_BIG` / `STAT_PHONE_SMALL`,
sized so three times fit across 393px with the glyph — and a slot added later
inherits it rather than having to be remembered. The rule and bottom spacer
tighten at that breakpoint too, since they were spaced for desktop type. Every line is fixed-height — the venue block is
pinned to `PB_VENUE_LINES` (2) lines and clamps a longer name with an ellipsis,
keeping the full name in the `title` tooltip — so times, venues and dates sit on
the same levels across all three boxes and the boxes match in height. Scope
label and venue/date share one type size (`STAT_SMALL`); the time is larger
(`STAT_BIG`) with tabular numerals, both from the shared stat-slot helpers in
`parkrun_ui.py`. The three scope labels reserve two lines (`stat_label(...,
lines=2)`), since "Last 12 months" wraps on a mid-width desktop and would
otherwise drop its time below its neighbours'. The block sat at the top of
tab 2 until 2 Nov 2026, as the motivation for the head-to-head (their bests
sit minutes apart, so ranking a shared parkrun by finish time would be
meaningless); tab 2's explainer still makes that point, pointing to tab 1.

### Buggy mode in the UI

One glyph everywhere: **🛒**. The rule is that it marks the *exception*, and
that a label is only shown for an athlete who actually uses a buggy — Raju's UI
is unchanged from before the feature, as is everyone's on a database with no
labels.

- **Current-form targets** (Tab 2) — one bordered box per athlete, George, Raju,
  Duncan. For George and Duncan: **Regular** target, its popover, then **With
  buggy 🛒** target, its popover. An athlete with no buggy runs shows a single
  time with no label: a label would imply a second target exists.
- **Runs behind it** — *one popover per target* (since 23 Dec 2026; one per
  athlete before), listing only that mode's runs — the latest 13 in 182 days.
  A sortable HTML table (`window_runs_table` over `where_next.results_table_html`,
  which gained `wrap` and `row_style`): **Rank** (1 = fastest of these runs),
  Date, parkrun, Time. Only parkrun wraps, so on a phone that column narrows
  instead of the table scrolling sideways (checked at 300 px). The pair whose
  midpoint is the target is highlighted — 🟨 regular, 🟦 buggy — the 2nd and
  4th-best, or the nearest pair with fewer than 4 runs.
- **Tables** carry no Mode column: 🛒 goes after the runner's name in the
  head-to-head table; the runs-behind-it tables are one mode each, so they
  need no mark. A
  column earns its width only if most rows use it.
- **Scorelines and charts** — 🛒 after the name in the `_h2h_headline` sentence
  and on the victory chart's axis labels; the hover names the mode and the
  target basis, so a **bridged** target (form borrowed from the other mode via
  the handicap) is never mistaken for a measured one. `render_occasion` also
  prints a note in words whenever a target was bridged.
- **Estimated labels look identical to confirmed ones.** `mode_suffix` /
  `mode_text` once carried a `🛒 (est.)` variant, unreachable because no caller
  ever passed `source` and `v_head_to_head` drops `mode_source` anyway. It was
  **deleted rather than wired up**: verification is a database activity (the
  review query in `docs/DATA.md`), not something the page carries. The app's
  one acknowledgement is a line of prose in the tab-2 explainer.
- Words, not the glyph, in the **explainer prose**, the bridged-target note and
  the `title` tooltip that explains the glyph — those are read rather than
  scanned.

All date-filtered tabs share one mutually-exclusive Year/Season control
(`year_season_filters`): two **multiselects**, empty meaning all, and choosing
in one empties the other. "Season" is year-qualified (e.g. `2018/19 Winter`,
Dec–Feb). Every plotly chart is zoom-locked through `parkrun_ui.show_chart`, so
a swipe scrolls the page rather than panning the chart; legend clicks still
filter. Conventions for numbers, charts and filters: **`docs/STYLE.md`**.

The **sidebar** shows three update markers (UK local time) above the 🔄 Reload
button: **Latest parkrun** (most recent `run_date`), **Pipeline last run** (when
the data was last scraped, `max(scrape_timestamp)` — a server-side fact), and
**App last refreshed** (when this session last pulled data — `data_fetched_at`,
stamped on each version-keyed refetch).

Future ideas and requests live in `TODO.md`.

---

## MVP goal

1. Download the three athlete pages. ✅ (`parkrun_pipeline.py`)
2. Extract the All Results tables. ✅
3. Load into DuckDB with the reconcile pipeline above. ✅
4. Prevent duplicates via `(athlete_id, run_date, event_id)`. ✅ (UPSERT verified)
5. Support scheduled + manual refreshes. ✅ (launchd on the Mac Sat/Sun +
   login catch-up, proven 19 Jul 2026; manual via `scripts/parkrun_refresh.sh`
   — see `docs/DEPLOY.md`)

The MVP is complete end-to-end (pipeline, scheduler, analytics, front end).
The scheduled-refresh ops question is settled: GitHub-hosted runners are
405-blocked by parkrun's WAF, so launchd on the Mac is the scheduler of record
(`docs/DEPLOY.md`). That removed MotherDuck's original rationale (off-Mac
refreshes), so on 23 Aug 2026 the source of truth moved back to **local
DuckDB**: the refresh updates `~/.config/parkrun/parkrun_local.duckdb`, then
commits and pushes the rebuilt snapshot, which Streamlit Cloud redeploys. The
MotherDuck setup remains documented in `docs/DEPLOY.md` should a non-laptop
refresh host ever emerge.
