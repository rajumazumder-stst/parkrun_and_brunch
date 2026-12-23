# Data notes — the buggy labels

What cannot be read off the schema. For the schema itself see the data-model
tables in `CLAUDE.md`; for the method see *Feature 2 — head-to-head* there.

## Where things stand (12 Sep 2026)

`run_modes` holds **847** rows — every run the three athletes have, with none
left unlabelled:

| `source` | `is_buggy` | Rows |
|---|---|---|
| `user` | TRUE | 38 (George 31, Duncan 7) |
| `user` | FALSE | 805 |
| `rule` | FALSE | 2 (Raju) |
| `model` | FALSE | 2 (George, 5 + 12 Sep) |

The estimator has now written three labels and **one of them has been
corrected**. Duncan's 12 Sep Cassiobury run was called `regular` at a
confidence of 0.52 — the least confident verdict either model has produced —
and was confirmed buggy by hand the same day, which is why his `user`/TRUE
count reads 7. See *A regular call has now been wrong* below.

Two things produced the `user` rows. 161 came from the review sheet, answered
run by run. The other 681 were a **blanket assertion about an era** — neither
George nor Duncan had a buggy before 2025, and Raju never has — which is a
confirmation, not an assumption, and so trains the estimator. Before 5 Sep those
were `default` rows excluded from training; folding them in lifted George's
recall from 0.78 to 0.93 and left Duncan unchanged.

Handicaps measured from these labels — **George 0.13 (`measured`)**, Duncan and
Raju on the `0.15` default; Duncan's seven buggy runs are below the 8-per-class
gate, his raw interval crosses zero and his course-controlled estimates point
the *other* way. Note that gate is a disjunction — the count is only one of
three reasons, and removing it alone would change nothing. The working is in the
dev-only `label_impact.py`, recomputed live (it was also hosted at
`/buggy-handicap` until 8 Oct 2026).

Labelling changed the record, as it was always going to: 175 of 205 occasions
unchanged, 6 winners flipped, 3 with places reordered, none lost.

## Why labels exist

George and Duncan sometimes run pushing a buggy. parkrun records nothing about
it, so their times are slower for a reason the data cannot see. Every
form-adjusted comparison in the app was built on a 91-day median (until the
M5 switch on 23 Dec 2026), so without a
label buggy and non-buggy runs pool into one target. The target is a median, so
a slow minority barely moves it: the buggy runs get judged against ordinary form
and are penalised (~4.5pp on median `pct_diff`), while the ordinary runs are
flattered slightly (~0.2pp). `parkrun.run_modes` is the label store.

## The three `source` values are not interchangeable

| `source` | Written by | Trains the estimator? |
|---|---|---|
| `user` | You — the review sheet, a hand correction, or a blanket assertion about an era | **yes** |
| `model` | `buggy_estimator.py`, on runs with no label | **yes** |
| `rule` | A deterministic rule — Raju has never pushed a buggy | **no** |

Renamed from `manual` / `estimated` / `default` on 5 Sep 2026, for who said so.

`rule` is excluded from training on purpose: it records what a rule dictates,
not what anyone observed about that run, so it would add hundreds of rows of no
information. It is still used for **features** — a real run with a real time
belongs in a form window and a course baseline whoever labelled it.

## Importing the review sheet

```bash
# export the sheet for George and Duncan
python scripts/export_buggy_review.py

# bulk catch-up: label every unreviewed run 'rule' non-buggy. Largely
# superseded — the refresh now applies rule labels itself.
python scripts/export_buggy_review.py --backfill          # dry run
python scripts/export_buggy_review.py --backfill --apply

# import a returned sheet
python scripts/export_buggy_review.py --import buggy_review_2026-09-01.xlsx
python scripts/export_buggy_review.py --import ... --apply
```

Import and backfill both print what they would do and write only with
`--apply`. They **never overwrite an existing `run_modes` row**, so a hand
correction outranks a re-import permanently and re-running is a no-op.

Writes are refused against the deploy snapshot: it is rebuilt from the source of
truth on every refresh, so a label written there would be silently destroyed.

Rule labels are applied automatically now: `apply_rule_labels` runs on every
refresh and gives Raju's new runs a `rule` row. That keeps the table dense,
which is what lets the estimator's anti-join scope itself to genuinely new runs
rather than re-examining history.

## The training set grows two ways

1. **What you have already asserted** — the review sheet run by run, plus the
   blanket era assertion above. 842 rows, seeded once.
2. **Your corrections, thereafter.** The refresh notification lists the week's
   calls. A wrong one is corrected by hand to `source='user'`, which outranks
   the estimate permanently.

**A correction is worth far more than an agreement.** An estimated label agrees
with the model by construction, so it adds sample size without moving the
decision boundary. A correction lands exactly where the boundary is wrong. This
is why the notification is the whole review step — reading it is the mechanism.

## Reviewing what the estimator wrote

The app does not mark an estimate — it looks exactly like a confirmed label. The
check is a query against the **source of truth**, prompted by the Saturday
notification:

```bash
duckdb ~/.config/parkrun/parkrun_local.duckdb
```

```sql
-- Every estimate, newest first, with the evidence a reviewer needs.
SELECT a.athlete_name, m.run_date, e.short_name, r.time,
       m.is_buggy, round(m.confidence, 2) AS confidence, m.reason
FROM parkrun.run_modes m
JOIN parkrun.results  r USING (athlete_id, run_date, event_id)
JOIN parkrun.athletes a USING (athlete_id)
JOIN parkrun.events   e USING (event_id)
WHERE m.source = 'model'
ORDER BY m.run_date DESC
LIMIT 20;
```

Narrow it to the last refresh with `AND m.set_at > now() - INTERVAL 8 DAY`, or
to one athlete with `AND m.athlete_id = 5462426`.

Two things to know when reading `confidence`. It is `max(p, 1−p)`, so 0.5 is a
coin flip and 1.0 is certainty — but it is only as trustworthy as the model that
produced it, and the two athletes differ sharply. Treat a high-confidence
**buggy** call from the athlete with few labelled buggy runs as the one worth
checking; the refresh log prints each call's historical hit rate beside it for
exactly this reason.

Anything wrong gets corrected below, which outranks the estimate permanently.

## Correcting a label by hand

Edits go to the **source of truth**, never to a dev copy or the snapshot:

```bash
duckdb ~/.config/parkrun/parkrun_local.duckdb
```

```sql
UPDATE parkrun.run_modes
   SET is_buggy = TRUE,               -- the correct answer
       source   = 'user',             -- outranks any estimate, permanently
       confidence = NULL,
       reason   = 'corrected by hand',
       set_at   = now()
 WHERE athlete_id = 5462426           -- Duncan
   AND run_date   = DATE '2026-03-14';
```

`UPDATE`, not `INSERT OR REPLACE`. A REPLACE supplies *every* column, so it
silently nulls anything you forget; an UPDATE touches only what it names. The
row must already exist — `run_modes` is dense, every run has a label — and if
it somehow does not, the UPDATE affects 0 rows and tells you, which is the
better failure.

To record that you checked a call and the model was **right**, write the same
statement with the label unchanged and `reason = 'confirmed model call'`. There
is no separate confirmation flag: a confirmation is a person asserting the
truth, which is what a `user` label is. It also promotes a `model` row to a
`user` one, growing the human-only training set that `acc_user` is measured on
— so reviewing sharpens the diagnostic that detects the feedback loop.

Either way the model's own call is **not** lost: it lives in
`parkrun.model_estimates`, which nothing rewrites. Tab 6 shows the two side by
side and derives the review state from them (`source = 'user'` and
`set_at > computed_at` means a person weighed in after the model spoke).

Changing a `rule` row to `user` is how a rule becomes evidence — one statement,
and it starts training the estimator.

The change reaches the deployed app at the next refresh, which rebuilds
`data/parkrun_snapshot.duckdb` and pushes it. `data/parkrun_run_modes.csv` is
exported on every refresh, so the edit also shows up as a reviewable diff.

**DuckDB is the source of truth; the CSV is a photocopy, filed.** The export is
a full overwrite of the table, ordered so the diff is readable, and nothing in
the repo reads it back. See `docs/MODEL.md` for what the estimator writes into
that table and why.

## Changing a label from chat

The SQL above is the mechanism; this is the process built around it, agreed
12 Sep 2026. Ask Claude in chat — *"mark Duncan's 12 Sep run as buggy"* — and
the sequence is fixed:

1. **Read back before writing** — athlete, date, event, and what the label
   currently is. A wrong date is caught before the write, not after.
2. **Write** it with the `INSERT OR REPLACE` above, against the source of truth.
3. **Report the knock-on** — `v_head_to_head` re-queried for that date, with the
   recomputed `target_basis`, `pct_diff` and placings. A label rewrites past
   results, so the row alone is not the answer.
4. **"Refresh the app now?"** — asked every time.
5. **On yes**, `scripts/parkrun_refresh.sh` runs and the result is reported.

Step 4 exists because the write and the delivery are different things. The
label is in `parkrun_local.duckdb` the moment it is written, but the hosted app
serves `data/parkrun_snapshot.duckdb` **from `origin/main`** — so a correction
is invisible to everyone else until a refresh rebuilds that file and pushes it.
On 12 Sep 2026 a corrected label sat undelivered for exactly that reason, which
is what prompted this.

Re-running the refresh the same day is safe, and deliberately so:
`update_current_targets` windows on `[refresh_date−182, refresh_date−1]`, which
**excludes the current day**, so a run labelled today cannot retroactively move
today's frozen targets; `apply_model_labels` is write-once and forward-only, so
a run that now carries a `user` row can never be re-scored; Path B is an
idempotent UPSERT; and the lockdir stops a manual run colliding with a
scheduled slot.

Two guards worth knowing. If the run is not uniquely identifiable — a same-day
double at two events, an ambiguous date — it is **asked about, never guessed**.
If the label already says what you are asking for, the write is **skipped**:
churning `set_at` would make a no-op appear as a correction in the
`parkrun_run_modes.csv` diff, and that diff is the only reviewable trace of who
changed what.

## Things that will surprise you

- **Labelling a past run changes past results.** A label changes that run's
  target, so its `pct_diff`, possibly its `place_rank`, and therefore the
  head-to-head leaderboard back to 2023. Intended, but not obvious.
- **Labels are write-once.** The estimator never re-scores a run that already
  has a row. A run scored on the Saturday it happened had only a backwards-
  looking window and keeps that verdict unless you correct it.
- **The handicap is recomputed every refresh**, and it feeds targets, so it can
  shift past head-to-heads even though the labels themselves are fixed. The
  blast radius is limited to runs whose target was bridged from the other mode.

## How a label is shown

One glyph, **🛒**, everywhere a run's mode is surfaced — target boxes, the
head-to-head table, the runs-in-window table, the chart legend and the map
tooltips. It marks the **exception**: a regular run carries nothing, and an
athlete with no buggy runs is never labelled either way, so Raju's UI (and
everyone's, before the first label) is unchanged from before the feature.

**An estimated label looks identical to a confirmed one.** There was once a
`🛒 (est.)` variant, unreachable because no caller ever passed the label's
`source`, and it has been removed rather than wired up: the distinction is a
database fact, checked with the query below, not something the page carries.
The app's own caveat about this lives in the tab-2 explainer.

Words rather than the glyph in prose — the tab-2 explainer, the note under a
head-to-head table saying a target was bridged, and the tooltip that explains
the glyph itself.

## Course difficulty

`data/course_difficulty.csv` caches the published UK course-difficulty scores
(835 courses, 0–12 where 12 is hardest, from median finish times over roughly
1 Jan 2023 – 25 Jan 2025). `scripts/fetch_course_difficulty.py` fetches it; the
refresh only ever applies the cached CSV, so the scheduled path needs no network.

It is a **covariate for the buggy estimator**, not an adjustment to the
head-to-head target. A head-to-head still compares against form averaged across
whatever courses were in the window.

### Names that differ between the two sources

`alias_of` maps a published name onto our `events.short_name`. Where a venue
publishes several course variants, **every** row is aliased so the mapping stays
complete and traceable, and the loader decides which to use:

1. **If one variant is `(Main)`, that one is used alone.** Main is the course the
   event normally runs; a seasonal alternative may be used only a few weeks a
   year, and averaging it in drags the score toward a course they mostly did not
   run. Eastbourne takes `(Main)` 2.0 rather than the 2.3 average with
   `(Summer)`.
2. **Otherwise the variants are averaged.** For a true Winter/Summer pair there
   is no principled pick — we do not know which season a given run fell in, and
   choosing arbitrarily would be a silent coin-flip between scores that can
   differ a lot (Bromley: Winter 1.2, Summer 2.5).

Both rules live in `apply_course_difficulty`, not in the CSV, so they also apply
to any variant group aliased later. Current aliases:

| Published | → `short_name` |
|---|---|
| `Bromley (Winter)` + `Bromley (Summer)` | Bromley — averaged, 1.85 |
| `Eastbourne (Main)` + `Eastbourne (Summer)` | Eastbourne — **`(Main)` used alone, 2.0** |
| `Foots Cray Meadows (Winter/Summer)` | Foots Cray Meadows — averaged, 3.80 |
| `Jersey Farm (Winter/Summer)` | Jersey Farm — averaged, 3.45 |
| `Medina I.O.W. (Winter/Summer)` | Medina I.O.W. — averaged, 3.60 |

Plus one rename:

| Published | → `short_name` |
|---|---|
| `Greenwich` | Avery Hill |

**`Greenwich` is Avery Hill's former name** (confirmed by the athletes, 1 Sep
2026). The evidence agreed before the confirmation: Avery Hill's
`events.location` is *"Avery Hill Park, Greenwich"*; we have run it since
**2021-11-06**, so it existed throughout the dataset's Jan 2023 – Jan 2025
window and an essentially-complete UK list (835 courses against 896 live UK
events today) should contain it; and no row bore its current name.

It is **not** `Greenwich Peninsula`, which was the first guess on name
similarity alone and was withdrawn — our first run there was 2026-01-31, a year
after the dataset's cutoff, so it is almost certainly absent from the source
entirely. A renamed course is the general case to watch: the published name is a
snapshot of early 2025, so any parkrun that has since been renamed will look
unmatched under its current `short_name`.

### Currently unmatched (6 UK events, all by design)

Queenswood Country Park, Stanborough, Rothamsted Park and `Greenwich Peninsula`
postdate the dataset's Jan 2025 cutoff. `Jubilee, Bedford`'s two candidate
published names (`Jubilee`, `Bedford`) are both taken by other real parkruns.
`Holywell King George V Playing Fields` is not the source's `King George V
Playing Field`, which is a different parkrun we also run.

A missing score is never fatal — the run falls back with lower confidence.

### When to re-fetch

The scores do not age; courses do not get harder. **What ages is the course
list** — new parkruns launch regularly and Duncan runs a new venue most weeks.
`apply_course_difficulty` logs coverage on every refresh and warns when either
trigger fires:

1. the cached CSV is more than **90 days** old, or
2. UK run coverage falls below **95%**, or more than **20 UK events** are
   unmatched.

Baseline as built (1 Sep 2026): **163/204 events, 99% of UK runs, 6 UK events
unmatched.** Coverage is counted over UK events only — the non-UK ones are
missing by design and would swamp the signal.

A warning never blocks the refresh. It is a prompt to run
`python scripts/fetch_course_difficulty.py` when convenient, then re-check the
`alias_of` column for any new near-miss names.

### Variant groups not yet aliased

The source publishes 19 variant groups; only the 5 above are aliased, because
those are the only ones we have run. For the other 14 the base name matches
nothing (the source has `Cheltenham (Summer)`/`(Winter)` but no `Cheltenham`),
so the first run at any of them lands **unmatched** and needs its rows aliased:

Alton Water, Belvoir Castle, Bicester, Brockenhurst, Cheltenham, East Brighton,
Fell Foot, Horsham, Hunstanton Promenade, Isabel Trail, Marine Parade, Mount
Stuart, Nobles, Seven Fields.

Four of those have a `(Main)`/`(Alternative)` split rather than a seasonal one —
Horsham, Isabel Trail, Marine Parade, Nobles — and rule 1 handles them. Watch
Marine Parade in particular: `(Main)` is 1.2 and `(Summer)` is 5.2, so getting
the rule wrong there would be a whole-scale error.
