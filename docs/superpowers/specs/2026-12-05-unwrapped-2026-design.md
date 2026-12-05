# parkrun & brunch — 2026 Unwrapped (design)

Date: 5 Dec 2026 · Status: draft, awaiting approval

## Intent

A ~30-second, phone-portrait video for the parkrun & brunch Instagram account,
in the spirit of an end-of-year "Wrapped": George, Raju and Duncan's 2026 told
in punchy one-stat cards. One video, covering the three of them **comparatively**
(individual totals side by side), **head-to-head** (the form-adjusted contests)
and **collectively** (what they did together). Reasonable in-joke humour; buggy
talk is welcome.

Data: everything up to and including **Saturday 5 Dec 2026** (today's refresh).
The video says so in small print, since four Saturdays and Christmas Day remain.

## Goals

- Every number on screen comes from the database through a script — none typed
  by hand — so a figure can be traced and the video re-rendered next year.
- Reads at a glance on a phone: one idea per card, big numbers, few words.
- Feels like Wrapped: bold flat colour fields, kinetic type, numbers that count
  up, bars that race in.

## Non-goals

- No music in the file. Rendered silent; a track is added in the Instagram app
  (its library is licensed for posts; baked-in audio risks being muted).
- No per-runner videos, no app tab, no automatic posting, no captions file.
- No re-render after later Saturdays this year (possible, not planned).

## Anti-goals (a failure even if it renders)

- A wrong number. The script's figures must match the app's definitions
  (head-to-head = form-adjusted `v_head_to_head`, buggy = `run_modes`).
- Coffee imagery of any kind (standing project rule). Brunch motifs only: fried
  eggs, toast, beans, bacon, sausages.
- Spotify's or parkrun's logos, fonts or trade dress. "Unwrapped" is our word;
  "parkrun" appears as plain lowercase text only.
- Anything from `travel_times` or the homes file — no locations near anyone's home.
- Text under Instagram's UI (see Constraints).

## Constraints

- **Format:** 1080×1920, 30 fps, H.264 MP4, silent, 50 s (30 s was the initial guideline; retimed so every line can be read).
- **Instagram safe area:** text only inside the Reels clear band that
  `hyperframes check --safe-zone reels` enforces: 14%–65% down (≈ 270–1,248 px)
  and 6%–94% across. (Was ~220/420/140 px in the first draft; the check's band
  is stricter at the bottom, where Reels puts caption, handle and buttons.)
- **Brand:** the egg-and-runners logo (`assets/app_icon_black_bg.jpg`, cream
  twin beside it); runner colours from `parkrun_ui.ATHLETE_COLORS` — George
  `#1b9e77`, Raju `#d95f02`, Duncan `#7570b3`; podium colours from
  `PLACE_COLORS`. Runner order where order is free: George, Raju, Duncan (the
  app's display order); where the card is a ranking, rank order.
- **Lives in `adhoc/unwrapped_2026/`** — the repo's home for one-offs outside
  the app: own README and `requirements.txt` if needed, `output/` gitignored.
  Nothing in the app imports it; deleting it costs the app nothing.
- **Data source:** the committed deploy snapshot `data/parkrun_snapshot.duckdb`
  as of commit `981a3ca` ("data: local refresh 2026-12-05", on `main`), opened
  read-only. `dev` is behind `main` by that commit, so `main` is merged into
  `dev` first. Using the committed snapshot (not the live local DB) means the
  exact data behind the video is pinned in git.

## Approaches

1. **Data script + Hyperframes (chosen).** Python reads the snapshot into a
   JSON file; HTML/CSS/GSAP cards animate it; Hyperframes renders the MP4.
   Every figure data-driven, re-runnable for 2027, proper motion design. Costs
   the most setup (Node toolchain, a new framework).
2. **Python frames (matplotlib + ffmpeg).** Only existing tools; motion would
   be stiff — a slideshow, not Wrapped.
3. **Canva/Figma template, numbers typed in.** Fastest to polish; figures
   copied by hand (violates the first goal), nothing re-renders, Canva needs
   sign-in.

Picked by Raju on 5 Dec 2026: option 1.

## The script (agreed text)

**Retimed to 50 s on 5 Dec 2026** (Raju chose the reading-time runtime). Card
slots now, in seconds: 1 0–2.5 · 2 2.5–7.5 · 3 7.5–11 · 4 11–15.5 · 5 15.5–20.5 ·
6a 20.5–25.5 · 6b 25.5–29 · 7 29–34.5 · 8 34.5–39.5 · 9 39.5–45 · 10 45–50.
The times in the table below are the original 30 s draft.

Ten cards, 30.0 s. *Italic* lines are the joke beat, landing last on the card.
Numbers are as of 5 Dec 2026; the script recomputes them.

| # | Time (s) | On screen |
|---|---|---|
| 1 | 0.0–2.0 | **parkrun & brunch** / **2026 UNWRAPPED** 🛒 · logo pops in |
| 2 | 2.0–4.5 | Together we ran **132 parkruns** · **58 different courses** · **5 countries** · **660 km** of Saturday mornings. *≈ 65 hours running. Hours of brunch: not tracked.* |
| 3 | 4.5–7.0 | **Who turned up?** Bars race in: Duncan **50** · George **47** · Raju **35** |
| 4 | 7.0–10.0 | **The tourists.** New parkruns: Duncan **31** 🇮🇹🇨🇦 · Raju **17** 🇩🇰🇮🇪 · George **8**. *George found Osterley and stayed. 9 visits.* |
| 5 | 10.0–13.0 | **Fastest of the year.** George **20:25** · Duncan **21:17** · Raju **38:53**. PBs: George **13** · Duncan 4 · Raju 2. *Raju: every PB counts double.* |
| 6 | 13.0–17.5 | **🛒 Buggy season.** **30 runs pushing a buggy** — George 17 · Duncan 13. Fastest buggy run: George, **23:12**, Brooklands. *Passenger reviews: pending.* — then a hard cut on the same card: *And one buggy run we don't talk about.* George · Holywell · **54:20** · 18 April |
| 7 | 17.5–21.0 | **29 head-to-heads.** Judged on form, not who finished first. Wins: **Raju 15** · Duncan 9 · George 5. *Slowest runner. Most wins. The maths stands by it.* |
| 8 | 21.0–24.0 | **The rivalries.** Raju v Duncan **5–5** · Raju v George **6–3** · Duncan v George **2–0**. Three-way: Raju 4 · Duncan 2 · George 2 |
| 9 | 24.0–27.0 | **All three, same start line: 8 times.** From Gunnersbury on New Year's Day to Holywell on Halloween. *Run of the year: Duncan at Holywell, 8.6% faster than his form.* |
| 10 | 27.0–30.0 | **Milestones:** Raju **300** · George **350** · Duncan **150** runs *and* 150 different parkruns. *See you at the funnel, 2027.* · logo · small "data to 5 Dec 2026". Drawn as "Milestones · runs" rows (Raju 300 · George 350 · Duncan 150) plus "Plus Duncan's 150th different parkrun." |

Card 6 is the longest (4.5 s) because it carries two beats; card 2 gave up
0.5 s for it. Holywell appears on cards 6 and 9 — April's 54:20 and
Halloween's run of the year. That is a callback, not a duplicate.

### Where each number comes from

All filtered to `year(run_date) = 2026` and `run_date <= 2026-12-05`.

| Figure | Definition |
|---|---|
| Runs, per runner and total | rows in `results` |
| Different courses (card 2) | distinct `event_id` across all three |
| Countries | distinct `events.country_code`; flags on card 4 are the countries of that runner's **new** parkruns outside the UK |
| km | runs × 5 |
| Hours running | sum of `time_seconds`, all three, rounded to the hour |
| New parkruns | events whose first-ever visit by that runner is in 2026 |
| Osterley gag | George's most-visited 2026 parkrun and its count — the line is only true while it is Osterley; if the data says otherwise the build stops (see Self-checks) |
| Fastest | min `time_seconds` per runner |
| PBs | `pb_flag = 'PB'` |
| Buggy runs / fastest buggy | `run_modes.is_buggy` (absent row = not buggy) |
| Holywell 54:20 | George's buggy run with the highest `pct_diff` in `v_head_to_head` for 2026 (18 Apr, +117%) |
| Head-to-heads | distinct `(run_date, event_id)` in `v_head_to_head` |
| Wins | `place_rank = 1`; a dead heat is a win for both (none in 2026) |
| Rivalries | wins by `classification` |
| All three together | `v_overlap` rows with `n_athletes = 3`; first and last of them |
| Run of the year | lowest `pct_diff` in 2026 |
| Milestones | the Nth run / Nth different parkrun by sorted date (never `run_number`), N a multiple of 50 (`milestone_config.UNIQUE_MILESTONES` for both), reached in 2026. Round numbers, **not** parkrun's official list — 350 and 150 runs are not official milestones; only Raju's 300 is |

## Build shape (decided)

- `adhoc/unwrapped_2026/scripts/stats.py` — reads the snapshot (path
  overridable), writes `stats.json`. Pure SQL plus a little pandas; reuses
  `milestones.milestone_summary` for card 10 rather than reimplementing it.
- A Hyperframes composition: one sub-composition per card, data injected from
  `stats.json` at build time (deterministic render — no fetches at render).
- Card text is a template per card; the joke lines are fixed strings, the
  numbers inside them come from the JSON.
- `output/unwrapped_2026.mp4`, gitignored. The README says how to re-render.

## Self-checks

`stats.py` asserts, and refuses to write the JSON if any fail:

- head-to-head wins sum to the number of contests (else a dead heat happened
  and card 7's "15 · 9 · 5" wording needs a look);
- George's most-visited 2026 parkrun is Osterley (the gag depends on it);
- the Holywell run exists, is buggy, and is George's worst `pct_diff`;
- latest `run_date` equals the "data to" date printed on card 10.

Plus one look at the rendered MP4 frame by frame (Hyperframes snapshot) for
overflow, safe-area and legibility at phone size before handing over.

## Left to the builder

Palette per card (bold Wrapped-style fields, runner colours as accents),
typeface (a free heavy grotesque, embedded), motion per card (count-ups, bar
races, the card-6 hard cut), transitions, and where brunch motifs (egg, toast,
beans) appear. The builder shows stills of two or three cards for a look
check before rendering the full 30 s.
