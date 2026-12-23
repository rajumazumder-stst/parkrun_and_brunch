# To-do

Ideas and requests not yet built. Move an item out when it ships (to the
**Current status** list in `CLAUDE.md`); delete it if it is rejected, with a
line on why.

---

## Android install — check after merge

Deferred 2 Nov 2026. Commit `7210e4d` moves the install icons to GitHub raw
URLs, because Streamlit Cloud has answered every binary file under
`app/static/` with a 500 since 14 Oct 2026. Still to do:
1. Merge `dev` into `main` (Cloud redeploys from `main`).
2. On the phone: remove any old install, open the app in Chrome, wait a few
   seconds, ⋮ → Install app. Expect "p&b" and the egg icon.
3. Optional: report the 500s to Streamlit. Their own `/~/+/favicon.png`
   fails too. Once fixed, point `ICON_BASE` back at `./`.

---

## Buggy estimator — investigate updates

Requested 14 Nov 2026, after four wrong calls in two weeks: George at
Osterley on 7 and 14 Nov (called buggy, ran regular), Duncan at Lordship on
7 Nov (called buggy, ran regular) and at Rhos-on-Sea on 14 Nov (called
regular, pushed). In three of the four, course history
(`event_buggy_share`) outvoted the finishing time. At Osterley George would
have had to run 20:56 or faster, 31 s off his 20:25 PB, to be called regular.

**How the methods were tested.** A blind replay of every run after each
athlete's first buggy run (George 81, Duncan 36): each run scored only from
the runs before it, with the live estimator's machinery, and every stored
label taken as correct. The replay of the current model reproduces its
stored calls exactly. Results page, private:
<https://claude.ai/artifact/G8ZarshPzKPnm2nW6781pd>. The replay scripts were
throwaway and are not in the repo.

| Method | George, right of 81 | Duncan, right of 36 |
|---|---|---|
| Always say regular | 47 | **25** |
| Current model | 72 | 24 |
| Range model: + range question, course history from last 5 visits only | **75** | 24 |
| Range model, no course history | 74 | 25 |
| Median model: + median question, course history from last 5 visits only | 72 | **28** |
| Median model, no course history | 73 | **28** |
| Nearer-median rule: closer of last-10 regular / last-10 buggy median, no model | 66 | 22 |

The **range question** asks whether today's course-adjusted time is likelier
under the spread of his last 10 regular or last 8 buggy times. The **median
question** asks which of those two medians it is nearer.

Earlier, on a narrower scope (after each athlete's fifth buggy run: George
76, Duncan 19, counted as wrong calls): current 7 / 9; course history
weakened by shrinking toward the era rate with 10 or 30 pseudo-runs 8 / 9;
course history removed with nothing added 10 / 7; a crude two-range rule on
its own 9 / 13.

**What the replay showed**
- **Weakening course history by shrinkage does nothing.** The refit raises
  its weight to compensate. Only removing it, or capping its weight by hand,
  would change anything.
- **The range question suits George**, whose regular and buggy times barely
  overlap (since March, 20:57–22:39 against 23:13–26:49). It takes the
  Osterley calls to 2% and 0.2% buggy. **For Duncan every fit weights it
  backwards**, so for him it is noise.
- **The median question suits Duncan.** It catches all 11 of his buggy runs
  and is never wrong when it says regular (17 of 17). But the five buggy runs
  only it catches sit at 52–67%, and it calls two holiday runs buggy (Corner
  Brook 90%, Kovach 60%).
- **Course history earns at most one call per runner** once either question
  is in, in either direction.
- **Lordship on 7 Nov is wrong in every version.**
- **How a missing median is filled matters.** Filling it with "no evidence"
  (0) rather than the column median changed every fit, not just the runs that
  had no median. That is the right choice, and any build must keep it.

**Leading candidate:** drop course history; the range question for George,
the median question for Duncan. Not yet replayed as that combination.

**Open questions**
- **Choosing the question per runner.** Fixed by hand, or picked by the
  walk-forward itself so it can change as the data does?
- **Untuned constants.** 10 regular / 8 buggy recent runs, the 2% spread
  floor, and the course adjustment (median offset at the course, else a slope
  on `course_diff`).
- **Duncan's sample** is 36 runs, 11 buggy. One or two calls either way
  reorder the table.
- **The feedback loop.** The replay took every stored label as correct, but
  `model` labels train later fits. Re-measure the uncorrected bound
  (`walk_forward(uncorrected=True)`) for any candidate.
- **On shipping:** rewrite `docs/MODEL.md`, keep `model_estimates` write-once
  (old calls stay as they were made), and decide whether tab 6 marks which
  model made each call.

---

## Visualisation ideas

Unscoped. Carried over from the *Future ideas* line that used to close
`CLAUDE.md` § Visualisations. Four have since shipped and were removed on
20 Sep 2026: **attendance timeline** (the participation calendars, tab 1 and
tab 3), **fastest times** (the personal-bests block, tab 2), **form (target)
over refreshes** (tab 4) and **age-grade progression** (dropped, not wanted).

- PB progression
- Event frequency

---

## Tests explainer (artifact)

Requested 8 Oct 2026. Publish an artifact that explains every test the suite
runs (251 cases across eight files), for someone who does not read pytest
output: what each file guards, which tests encode a *decision* rather than
mechanics (the ones `docs/DEV.md` § Tests already singles out), and which
contracts are cross-module (one definition of the window, the label
vocabulary, the cohort; no raw `st.plotly_chart`; the thousands comma).

**Open questions**
- **Audience.** Raju only, or something George and Duncan could read?
- **Static or generated.** A hand-written page goes stale the day a test is
  added. A `pytest --collect-only` pass could build it from the docstrings,
  at the cost of the docstrings having to be good enough to read.

---

## dbt with DuckDB

Requested 8 Oct 2026. Plan to use dbt (`dbt-duckdb`) for this project. Unscoped:
nothing below is decided.

**Learning materials: `docs/learn-dbt/`** (2 Nov 2026), twelve lessons for
building it by hand. Each open question below gets a proposed answer there:
scope in lesson 0, the window's one definition in 5, the read-only snapshot
in 9, legacy views and deploy in 11. The decisions are still yours.

What it could take over: the analytics views (`v_results_moded`, `v_overlap`,
`v_head_to_head`, `v_saturday_targets`) are SQL strings inside
`parkrun_pipeline.py`, rebuilt by `ensure_views()` on every connection. They
are the natural models, and dbt tests could replace some of what the pytest
suite checks against the committed snapshot.

**Open questions**
- **Scope.** Views only, or the loaded tables too? The tables (`results`,
  `run_modes`, `current_targets`, `model_estimates`) hold state that cannot be
  rebuilt from anything (`CLAUDE.md` § Data model), so they should stay
  outside dbt's drop-and-recreate.
- **Views are recreated on every connection, including the hosted app's
  read-only one.** dbt materialises into a database, so the read-only
  snapshot must be built by dbt in the refresh, not by the app. How that
  interacts with `build_snapshot` needs working out.
- **Legacy and dev-only views** (`v_head_to_head_legacy`) are built by
  `ensure_legacy_views` for the dev DB only: keep outside dbt, or a dev target?
- **One-implementation rules.** The target's look-back and run count
  (`TARGET_LOOKBACK_DAYS`, `TARGET_RUNS`) live once in `parkrun_core.py` and
  are formatted into the SQL, through `latest_runs_sql` / `pair_mid_sql`. A dbt `var` would be a
  second definition unless it is read from there.
- **Deploy.** Streamlit Cloud installs `requirements.txt`; dbt is a pipeline
  dependency, so it belongs in the pipeline section, like `scipy`.

---

## Planner: default country for an unranked list

Left over from the drive-times-everywhere work, which went live on 2 Oct
2026 (`parkrun_core.routable`: mainland GB plus a Europe box; crossings
flagged ⛴ with an "Include sea crossings" toggle). **Still open:** the
planner's default country. Moot while the planner opens ranked, it matters
for an unranked list, which runs to ~2,000 parkruns worldwide in A–Z order.
The original plan is in git history (`TODO.md` before 8 Oct 2026).

## Tab 5 — parkrun challenge filters

Requested 1 Oct 2026. Add a **Challenges** group to the planner's
⚙️ Filters popover (`where_next._planner_filters`). Each challenge narrows the
candidates to the parkruns that would count towards it. The group is built so
that more challenges slot in later. Planner only; the head-to-head view keeps
its own filters.

### First: the alphabet challenge (filter by first letter)

A parkrun for every letter, A–Z except X (no parkrun starts with X).

- **The filter.** A letter picker: a multiselect, with the empty-means-all rule
  every other filter uses (`docs/STYLE.md`). Each option carries its count of
  candidates, like tab 6's filters.
- **The useful shortcut.** "Letters still needed by …" with one choice per
  athlete, or by everyone selected. It preselects the letters that athlete has
  no parkrun for yet, read from `done_table`. That is what the challenge is
  actually for: where to go for the letters you are missing.
- **Progress line.** Per athlete, e.g. "George 19/25 — missing J, Q, U, V, Y,
  Z", as a stat slot, in each athlete's colour.
- **Letter rule.** Start from the one `adhoc/alphabet_challenge/` settled: the
  literal first character of `short_name`, with no accent folding and no
  stripping of "The". Put it in **one** function (in `where_next.py`, or in
  `parkrun_core.py` if the adhoc topic should share it), with tests.
- **Interaction with drive times.** Ranking still works inside the filter, so
  "nearest parkruns for my missing letters" falls out of the existing total-time
  sort. Note that **no live UK parkrun starts with Z** (found by the alphabet
  topic; the nearest is Zuiderpark, Den Haag). A UK-only Z search therefore
  returns nothing, and the drive-times-everywhere item above is what makes Z
  rankable — live since 2 Oct 2026, Zuiderpark is routed.

**Open questions**
- **Accents.** 10 live parkruns start with Ś, Ż, Ł, Ō or Ö (checked 1 Oct
  2026). Should they count as S, Z, L, O and O? Folding adds Polish Ż
  parkruns, which might be the nearest Z for someone in Europe. What
  rule do the community's alphabet trackers use? Check before choosing; the
  adhoc topic chose literal characters to keep the arithmetic simple, not
  because it is the rule.
- **"The …" names.** 18 live `short_name`s start with "The" (The Leas, The
  Ponds, The Lost Gardens of Heligan, …). Does the challenge count them as T,
  or by the next word?
- **Which name.** `short_name` (e.g. "Bushy Park") or `long_name` ("Bushy
  parkrun")? For 93 live parkruns they start with different letters, so this
  choice changes results.
- **Who is "done".** Any visit by that athlete counts, from `results`; buggy
  runs count too.

### Later challenges (unscoped — confirm each definition before building)

Candidates that are a filter on *which* parkrun, so they fit here. Challenges
about times (e.g. stopwatch bingo) or counts (tourist totals) do not.
- **Compass** — names containing North, South, East and West.
- **Pirates** — seven Cs and an R ("arrr").
- **Name badge** — spell an athlete's name in first letters.
- **Specific venues** — e.g. Bushy Park, the first parkrun.

Each one reuses the same parts: a predicate on the event, a "still needed by"
shortcut and a progress line.
