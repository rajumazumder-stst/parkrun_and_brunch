# 2026 Unwrapped

A 50-second, 1080×1920 silent video for the parkrun & brunch Instagram account:
George, Raju and Duncan's 2026 in ten Wrapped-style cards — individual totals
side by side, the form-adjusted head-to-heads, and what they did together.
Data to Saturday 5 Dec 2026. Music is added in the Instagram app, not here.

Design and agreed copy: `docs/superpowers/specs/2026-12-05-unwrapped-2026-design.md`.

## How it is built

1. `scripts/stats.py` reads the committed deploy snapshot read-only and writes
   `project/stats.js` (`window.STATS = {...}`). Every number on screen comes
   from there. It refuses to write if a joke's premise has stopped being true
   (`self_check`: a dead heat, Osterley no longer George's most-visited parkrun,
   Holywell no longer his worst buggy run, the "data to" date).
2. `project/index.html` is one Hyperframes composition: a `<section>` per card,
   built from `window.STATS` and animated on one GSAP timeline. Card slots live
   in the `CARD` table; each beat is placed with `at(card, offset)`.
3. `npx hyperframes render` writes `output/unwrapped_2026.mp4` (gitignored).

## Re-render

```bash
source ~/Documents/Python\ scripts/env/bin/activate
python adhoc/unwrapped_2026/scripts/stats.py            # or --db PATH --through YYYY-MM-DD
cd adhoc/unwrapped_2026/project
npx --yes hyperframes@0.10.15 check --safe-zone reels  # must exit 0
npx --yes hyperframes@0.10.15 render --quality delivery --fps 30 --output ../output/unwrapped_2026.mp4
```

Tests: `pytest adhoc/unwrapped_2026/tests -q` — pins every figure to the snapshot
from commit `981a3ca`, so later refreshes do not break them.

For another year, the joke lines are fixed strings in `index.html` and their
premises are asserted in `self_check`; expect to rewrite both.

## Decisions worth knowing

- **Safe area** is Hyperframes' Instagram Reels band (14%–65% down, 6%–94%
  across), checked with `--safe-zone reels`. Reels covers the bottom third.
- **50 s, not 30.** At 30 s most jokes were on screen for half the time needed
  to read them; Raju chose the longer cut.
- **Frame 0 shows the title** — it is the Instagram thumbnail.
- **Milestones are round 50s**, not parkrun's official list: only Raju's 300 is
  official.
- GSAP 3.15.0 is bundled (`assets/vendor/`), so a render needs no network.
- Font: Archivo (SIL Open Font License, `assets/fonts/OFL.txt`). Logo: the
  app's egg-and-runners icon. No coffee imagery; no Spotify or parkrun marks.
