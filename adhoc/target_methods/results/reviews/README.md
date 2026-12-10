# Method reviews (10 Dec 2026)

One reviewer per target method, each given `BRIEF.md`: the owner's fairness
framework and the shared metrics from `scripts/fairness.py`. They were written
when the candidates were M0, M1, M2, M4 and M5, against a `fairness.json` of
those five (seed 20261210, data to 5 Dec 2026). `results/fairness.json` now
holds the current methods (M0, M5, M6, M7), so M1, M2 and M4 figures appear
only here.

The paths under `/private/tmp/...` were scratch space. The reviewers' probe
scripts were not kept. Each variant a review proposes was measured once:
- M0: 25th percentile of 91 days.
- M1: 12th percentile of 91 days.
- M2: 1/7 Weibull position.
- M4: drop walks before the median.
- M5: 3/14 Weibull position, which became **M6**.

M7 combines the M0 review's 25% point with M6's window and floor.
