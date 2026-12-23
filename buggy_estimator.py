#!/usr/bin/env python3
"""Per-athlete estimator for whether a run was pushed with a buggy.

parkrun records nothing about the buggy, so a run is only labelled if someone
typed it in. This scores the ones nobody has, so the head-to-head judges them
against the right target.

**This module writes nothing.** It loads, computes features, fits, predicts and
reports. Wiring it into the refresh is a separate step.

Deliberately free of streamlit and plotly: `scripts/export_buggy_review.py`
imports `add_baselines` from here and must keep running without them.

    python buggy_estimator.py                 # walk-forward report, both athletes
    python buggy_estimator.py --db PATH       # against a specific DuckDB
    python buggy_estimator.py --athlete George

Design notes that are not obvious from the code:

* **Causal by construction.** Every feature for a run is computed only from
  runs *before* it. The review sheet's `add_baselines` is leave-one-out over
  the whole history, which is right for a human reading the past and wrong
  here — it would let a 2025 prediction learn from 2026.
* **Class balancing is required, not a tuning knob.** Duncan's buggy runs are
  ~7% of his labelled era. Unbalanced, the cheapest fit is "never buggy", which
  scores 0.75 accuracy by doing nothing and never fires once.
* **Recency weighting is capped by information, not taste.** A short half-life
  adapts faster but throws away the positives, which are the scarce thing. The
  half-life is chosen by log-loss subject to keeping at least
  `MIN_EFFECTIVE_POSITIVES` of them.
"""

from __future__ import annotations

import argparse

import duckdb
import numpy as np
import pandas as pd
from scipy.optimize import minimize

from parkrun_core import (          # shared, dependency-free; see that module
    BUGGY_ATHLETES as ATHLETES,      # Raju is absent: he has never pushed one,
    TARGET_WINDOW_DAYS,              # so every run of his is non-buggy by
    TRAINING_SOURCES,                # construction and he is never scored
    resolve_db,
)

# --- baseline cascade (shared with scripts/export_buggy_review.py) ----------
# `event` is the clean, course-controlled baseline; `window` is the fallback
# when there is too little history at that course.
BASE_MIN_EVENT_RUNS = 2
BASE_MIN_WINDOW_RUNS = 8
BASE_WINDOW_DAYS = 182

# --- features ---------------------------------------------------------------
# TARGET_WINDOW_DAYS is imported above, not restated. It was the head-to-head's
# window too until that moved to M5 on 23 Dec 2026; it stays 91 here so the
# switch did not change a feature the fitted model depends on.
EVENT_RATE_PRIOR = 3.0     # pseudo-runs of shrinkage on the per-event share

FEATURES = ["excess", "form_resid", "course_diff", "event_buggy_share"]

# Two features were removed on 5 Sep 2026 after a walk-forward ablation, and
# the reasoning is kept here because both looked plausible enough to build:
#
# `run_len`, the signed length of the current same-sign form-residual streak,
# was the one feature aimed at sequence rather than a single run — a buggy
# comes in spells, so consecutive slow weeks should mean more than one. It
# fitted with opposite signs for the two athletes, which is the signature of
# noise, and dropping it improved every metric for both.
#
# `prior_rate`, the buggy share of the previous 10 labelled runs, turned out to
# be a near-substitute for `event_buggy_share` — the same "is he in a buggy
# phase" question asked temporally rather than by course. Keeping both was
# worse than keeping either. `event_buggy_share` was kept because it also
# carries where he pushes, which is the course confound the estimator has
# always been weakest on.

# Features left on their own scale rather than z-scored. A proportion already
# bounded on [0, 1] is directly comparable as it stands, so standardising buys
# nothing — and here it actively harms. Each sits at exactly 0 for the decade
# before the athlete owned a buggy, which drags the median to 0 and the SD to a
# fraction of the real spread, so every in-era value lands two standard
# deviations out. Measured walk-forward, z-scoring the rate features flipped
# the since-removed `prior_rate`'s coefficient negative — the model asserting a
# recent buggy spell makes a buggy *less* likely — and cost George 8 points of
# precision and Duncan 8 of accuracy.
RAW_FEATURES = ("event_buggy_share",)

# --- fitting ----------------------------------------------------------------
L2 = 1.0                   # ridge penalty on the coefficients, not the intercept
HALF_LIVES_MONTHS = [3, 6, 9, 12, 18, 24, 36, None]   # None = no decay
DEFAULT_HALF_LIFE = 12     # used until there is enough history to tune
MIN_TUNE_HISTORY = 25      # labelled runs before the inner sweep is trusted
MIN_EFFECTIVE_POSITIVES = 3.0
MIN_TRAIN_ROWS = 15        # below this, no model at all
DAYS_PER_MONTH = 30.44


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
_RUNS_SQL = f"""
    SELECT r.athlete_id, a.athlete_name, r.run_date, r.event_id,
           e.short_name, r.time, r.time_seconds,
           m.is_buggy, m.source, cd.difficulty AS course_diff
    FROM parkrun.results r
    JOIN parkrun.athletes a USING (athlete_id)
    JOIN parkrun.events e   USING (event_id)
    LEFT JOIN parkrun.run_modes m
           ON (m.athlete_id, m.run_date, m.event_id)
            = (r.athlete_id, r.run_date, r.event_id)
    LEFT JOIN parkrun.course_difficulty cd ON cd.event_id = r.event_id
    WHERE r.athlete_id IN ({','.join(str(a) for a in ATHLETES)})
      AND r.time_seconds IS NOT NULL
    ORDER BY r.athlete_id, r.run_date
"""


def runs_from(con) -> pd.DataFrame:
    """Read the runs frame from an already-open connection.

    The refresh holds the only writable handle on the database, and DuckDB
    allows one writer — so the pipeline cannot let this module open its own.
    Same query either way, so the scored evidence is identical whether the
    caller is the refresh or the command line.
    """
    df = con.execute(_RUNS_SQL).fetchdf()
    df["run_date"] = pd.to_datetime(df["run_date"])
    return df


def load_runs(db: str) -> pd.DataFrame:
    """Every run by the two buggy athletes, with its label and course score."""
    con = duckdb.connect(db, read_only=True)
    try:
        return runs_from(con)
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Baselines — the cascade, shared with the review sheet
# --------------------------------------------------------------------------- #
def baseline_for(row, others: pd.DataFrame) -> tuple[float, str, int]:
    """Comparison baseline for one run, given whatever comparison set the
    caller supplies. First rule that fires:

      1. `event`  — median of that athlete's other runs at the same parkrun.
                    Course-controlled, so the only clean baseline.
      2. `window` — 25th percentile of their runs within ±182 days. q25 not
                    median: a buggy only ever makes you slower, so the fast tail
                    is the buggy-immune part of the distribution. Biased high by
                    construction, which is why no threshold is drawn on it.
      3. `none`   — too little history either way; NaN rather than a guess.

    The caller decides what `others` means. `add_baselines` passes every other
    run (right for a human reading history); the estimator passes only earlier
    runs (right for a prediction that must not see its own future).
    """
    same_event = others[others.event_id == row.event_id]
    if len(same_event) >= BASE_MIN_EVENT_RUNS:
        return float(same_event.time_seconds.median()), "event", len(same_event)
    near = others[(others.run_date - row.run_date).abs().dt.days <= BASE_WINDOW_DAYS]
    if len(near) >= BASE_MIN_WINDOW_RUNS:
        return float(near.time_seconds.quantile(0.25)), "window", len(near)
    return np.nan, "none", 0


def add_baselines(df: pd.DataFrame) -> pd.DataFrame:
    """Leave-one-out baselines for every run — evidence for a human, not a
    verdict. Used by the review sheet, where the reader is looking back over a
    settled history and future runs are legitimate context.

    **Not** what the estimator uses: see `build_features`.
    """
    out = [
        baseline_for(r, df[(df.athlete_id == r.athlete_id) & (df.index != i)])
        for i, r in df.iterrows()
    ]
    df[["expected", "basis", "n_base"]] = pd.DataFrame(out, index=df.index)
    df["excess"] = df.time_seconds / df.expected - 1
    return df


# --------------------------------------------------------------------------- #
# Features — all computed from strictly earlier runs
# --------------------------------------------------------------------------- #
def _form_residual(row, history: pd.DataFrame) -> float:
    """log(time / median of the athlete's NON-buggy times in the 91 days
    before). The old head-to-head window and mode split; kept at 91 days when
    the head-to-head moved to M5, so the fitted model was not disturbed."""
    w = history[
        (history.run_date >= row.run_date - pd.Timedelta(days=TARGET_WINDOW_DAYS))
        & (history.run_date <= row.run_date - pd.Timedelta(days=1))
        & (~history.is_buggy.fillna(False).astype(bool))
    ]
    if not len(w):
        return np.nan
    return float(np.log(row.time_seconds / w.time_seconds.median()))


def _event_buggy_share(row, history: pd.DataFrame) -> tuple[float, float]:
    """Share of this athlete's runs *at this event* that were pushed, counted
    from their first buggy run onward. Returns (share, n runs there).

    Aimed squarely at the course confound, which is the estimator's largest
    known failure: Duncan's false positives are almost all slow runs at
    Lordship, a hard course he has never taken a buggy to. The other course
    feature, `course_diff`, only knows a course is hard in general — it cannot
    know this athlete goes there alone. This can.

    Two decisions inside it:

    **The era starts at the first buggy run**, not at the start of history.
    Before that every run is non-buggy because no buggy existed, so including
    those years would drown a real 3-of-4 at a course under a decade of zeroes
    and make the feature a proxy for how long ago the athlete started running.
    The start date is read from the *prior* runs only, so it moves forward as
    history accumulates rather than being imposed from the future.

    **The share is shrunk toward the athlete's era-wide rate** by
    `EVENT_RATE_PRIOR` pseudo-runs, which is how the run count earns its say.
    A raw share cannot distinguish 1-of-1 from 8-of-8, and a first visit to a
    course would otherwise assert 0% — a confident claim from no evidence.
    Shrinkage makes an unvisited course say exactly what is true of it: nothing
    beyond what the athlete does in general. It also keeps the feature defined
    everywhere, so no run drops out of training over it.
    """
    lab = history[history.source.isin(TRAINING_SOURCES) & history.is_buggy.notna()]
    if lab.empty:
        return 0.0, 0.0
    buggy = lab[lab.is_buggy.astype(bool)]
    if buggy.empty:
        return 0.0, 0.0          # pre-era: no buggy has ever been pushed
    era = lab[lab.run_date >= buggy.run_date.min()]
    base = float(era.is_buggy.astype(bool).mean())
    here = era[era.event_id == row.event_id]
    k, n = float(here.is_buggy.astype(bool).sum()), float(len(here))
    return (k + EVENT_RATE_PRIOR * base) / (n + EVENT_RATE_PRIOR), n


def build_features(athlete: pd.DataFrame) -> pd.DataFrame:
    """Attach the four features to one athlete's runs, causally.

    Walks the runs in date order; every value for a run is derived only from
    rows above it.
    """
    a = athlete.sort_values("run_date").reset_index(drop=True).copy()
    rows = []
    for i, row in a.iterrows():
        hist = a.iloc[:i]
        expected, _, _ = (
            baseline_for(row, hist) if len(hist) else (np.nan, "none", 0)
        )
        ev_share, _ = _event_buggy_share(row, hist) if len(hist) else (0.0, 0.0)
        rows.append(
            {
                "excess": row.time_seconds / expected - 1 if expected == expected else np.nan,
                "form_resid": _form_residual(row, hist) if len(hist) else np.nan,
                # course_diff is already a column from load_runs — re-adding it
                # here would duplicate the name and make row lookups ambiguous.
                "event_buggy_share": ev_share,
            }
        )
    return pd.concat([a, pd.DataFrame(rows, index=a.index)], axis=1)


# --------------------------------------------------------------------------- #
# Model — L2 logistic regression, hand-rolled to avoid a new dependency
# --------------------------------------------------------------------------- #
def standardise(X: pd.DataFrame, mu=None, sd=None):
    """Median-impute, then z-score everything except `RAW_FEATURES`.

    Imputation matters: `course_diff` is NULL for courses outside the published
    UK set, and dropping those runs would quietly exclude every overseas
    parkrun. NaN is therefore filled with the median rather than propagated —
    the run still counts, that feature simply says nothing about it.

    The `RAW_FEATURES` exemption is not cosmetic; see the note beside the
    constant. Imputation still applies to them, only the rescaling does not.
    """
    X = X.astype(float).copy()
    if mu is None:
        mu = X.median()
        filled = X.fillna(mu)
        sd = filled.std(ddof=0).replace(0, 1.0)
        for f in RAW_FEATURES:
            if f in mu.index:
                mu[f], sd[f] = 0.0, 1.0
    else:
        filled = X.fillna(mu)
    return ((filled - mu) / sd).values, mu, sd


def fit(X: np.ndarray, y: np.ndarray, w: np.ndarray, lam: float = L2) -> np.ndarray:
    """Weighted logistic regression with an L2 penalty on the slopes only.

    The intercept is left unpenalised on purpose: it carries the athlete's base
    rate, and shrinking it toward zero would assert a 50/50 prior that is wrong
    for both of them.
    """
    Xd = np.column_stack([np.ones(len(X)), X])

    def nll(b):
        z = Xd @ b
        return -np.sum(w * (y * z - np.logaddexp(0, z))) + lam * np.sum(b[1:] ** 2)

    def grad(b):
        z = Xd @ b
        p = 1.0 / (1.0 + np.exp(-z))
        g = -(Xd * (w * (y - p))[:, None]).sum(axis=0)
        g[1:] += 2 * lam * b[1:]
        return g

    res = minimize(nll, np.zeros(Xd.shape[1]), jac=grad, method="L-BFGS-B")
    return res.x


def predict(beta: np.ndarray, X: np.ndarray) -> np.ndarray:
    z = beta[0] + X @ beta[1:]
    return 1.0 / (1.0 + np.exp(-z))


def recency_weights(train: pd.DataFrame, as_of: pd.Timestamp,
                    half_life_months) -> np.ndarray:
    """Exponential decay by age. A row from today weighs 1, one a half-life old
    weighs 0.5. `None` means no decay at all."""
    if half_life_months is None:
        return np.ones(len(train))
    age = (as_of - train.run_date).dt.days.values
    return 0.5 ** (age / (half_life_months * DAYS_PER_MONTH))


def weights(train: pd.DataFrame, as_of: pd.Timestamp, half_life_months) -> np.ndarray:
    """Recency decay times class balancing.

    Class balancing equalises the two classes' total weight, so the fit cannot
    win by always answering with the majority. Without it a 7%-buggy athlete
    gets a model that never fires once.
    """
    w = recency_weights(train, as_of, half_life_months)
    y = train.is_buggy.astype(float).values
    n_pos = y.sum()
    if 0 < n_pos < len(y):
        w = w * np.where(y == 1, (len(y) - n_pos) / n_pos, 1.0)
    return w


def effective_positives(train: pd.DataFrame, as_of: pd.Timestamp,
                        half_life_months) -> float:
    """How many full-weight positive examples the decay leaves.

    Deliberately the **sum of the recency weights** over the positives, not a
    Kish effective sample size. Kish measures how *uneven* weights are, so three
    equally-old positives score 3.0 however hard they are discounted — blind to
    the thing this number exists to catch. The sum answers the question actually
    being asked: at this half-life, are five confirmed buggy runs worth five
    examples or a fraction of one?

    Class balancing is excluded on purpose. It rescales the positives to match
    the negatives, which would mask the loss every time.
    """
    w = recency_weights(train, as_of, half_life_months)
    return float(w[train.is_buggy.astype(bool).values].sum())


def _log_loss(p: float, y: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def choose_half_life(train: pd.DataFrame) -> tuple[object, str]:
    """Pick a half-life by an inner walk-forward on `train` alone.

    Two constraints, both learned from real failures:

    * **Scored on log-loss, not accuracy.** Accuracy is degenerate at a low base
      rate — for Duncan it returns the same number at every half-life, because
      always-guess-regular scores it, and the tie-break then silently picks
      "no decay", the opposite of what a regime change needs.
    * **Floored on effective positives.** A half-life that discounts an
      athlete's confirmed buggy runs below `MIN_EFFECTIVE_POSITIVES` is refused
      however well it scores, because it is buying adaptivity with the only
      evidence there is.

    Returns the half-life and how it was chosen, so the report can say.
    """
    if len(train) < MIN_TUNE_HISTORY:
        return DEFAULT_HALF_LIFE, "default (too little history to tune)"

    scored = {}
    for hl in HALF_LIVES_MONTHS:
        losses = []
        for i in train.index[-MIN_TUNE_HISTORY:]:
            inner = train[train.run_date < train.loc[i, "run_date"]]
            if len(inner) < MIN_TRAIN_ROWS or inner.is_buggy.nunique() < 2:
                continue
            w = weights(inner, train.loc[i, "run_date"], hl)
            X, mu, sd = standardise(inner[FEATURES])
            beta = fit(X, inner.is_buggy.astype(float).values, w)
            Xt, _, _ = standardise(train.loc[[i], FEATURES], mu, sd)
            losses.append(_log_loss(predict(beta, Xt)[0], float(train.loc[i, "is_buggy"])))
        if losses:
            scored[hl] = float(np.mean(losses))
    if not scored:
        return DEFAULT_HALF_LIFE, "default (inner sweep found nothing to score)"

    ok = {
        hl: loss
        for hl, loss in scored.items()
        if effective_positives(train, train.run_date.max(), hl)
        >= MIN_EFFECTIVE_POSITIVES
    }
    if not ok:
        return None, f"no decay (every half-life fell below {MIN_EFFECTIVE_POSITIVES} effective positives)"
    best = min(ok, key=ok.get)
    note = "tuned"
    if best != min(scored, key=scored.get):
        note = f"tuned, {min(scored, key=scored.get)}m rejected on effective positives"
    return best, note


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def score_one(train: pd.DataFrame, target: pd.DataFrame, half_life=...) -> dict | None:
    """Fit on `train` and score the single run in `target`. None if unfittable."""
    if len(train) < MIN_TRAIN_ROWS or train.is_buggy.nunique() < 2:
        return None
    if half_life is ...:
        half_life, hl_note = choose_half_life(train)
    else:
        hl_note = "given"
    as_of = target.run_date.iloc[0]
    w = weights(train, as_of, half_life)
    X, mu, sd = standardise(train[FEATURES])
    beta = fit(X, train.is_buggy.astype(float).values, w)
    Xt, _, _ = standardise(target[FEATURES], mu, sd)
    p = float(predict(beta, Xt)[0])
    return {
        "p": p,
        "is_buggy": p > 0.5,
        "confidence": max(p, 1 - p),
        "half_life": half_life,
        "half_life_note": hl_note,
        "n_train": len(train),
        "n_pos": int(train.is_buggy.sum()),
        "eff_pos": effective_positives(train, as_of, half_life),
        "beta": beta,
        "contributions": dict(zip(FEATURES, Xt[0] * beta[1:])),
    }


def score_runs(feat: pd.DataFrame, targets, sources: tuple = TRAINING_SOURCES
               ) -> list[dict]:
    """Score the rows of `feat` named by `targets`, each from its own past only.

    The same per-run scoring `walk_forward` does, but over a chosen subset and
    carrying the identifiers back out. `walk_forward` drops them — it answers
    "how good is this model", so `(name, date, event)` is enough to print — but
    a caller storing the result needs the natural key to write it against.

    Returns one dict per target, in `targets` order, with `status` of `scored`
    or `unfittable`. Writes nothing; the caller decides what to do with them.
    """
    known = feat[feat.source.isin(sources) & feat.is_buggy.notna()]
    out = []
    for i in targets:
        row = feat.loc[i]
        prior = known[known.run_date < row["run_date"]]
        res = score_one(prior, feat.loc[[i]])
        rec = {
            "athlete_id": int(row["athlete_id"]),
            "run_date": row["run_date"],
            "event_id": int(row["event_id"]),
            "short_name": row["short_name"],
            "time": row["time"],
        }
        if res is None:
            rec.update(p=None, is_buggy=None, confidence=None, n_train=len(prior),
                       half_life=None, status="unfittable")
        else:
            rec.update(p=res["p"], is_buggy=res["is_buggy"],
                       confidence=res["confidence"], n_train=res["n_train"],
                       half_life=res["half_life"], status="scored")
        out.append(rec)
    return out


def athlete_frames(con) -> dict:
    """One featured frame per athlete, built once. Scoring and diagnostics both
    need it and building features is the expensive part, so the refresh does it
    a single time."""
    df = runs_from(con)
    return {
        aid: (name, build_features(df[df.athlete_id == aid].reset_index(drop=True)))
        for aid, name in ATHLETES.items()
    }


def diagnose(feat: pd.DataFrame) -> dict:
    """Per-athlete numbers the notification and the drift check need.

    `reliability` is what stops a bare confidence misleading: Duncan calling
    buggy at 0.84 sounds solid, and that kind of call has been right 45% of the
    time. Reported per direction because the two differ enormously for him.

    `acc_all` against `acc_user` is the drift tell. The first trains on
    everything, including the model's own past labels; the second trains only
    on labels a person confirmed. While they agree, the feedback loop is
    harmless. When the first drifts above the second, the model is scoring well
    against its own opinions rather than against the truth — which is exactly
    what a self-reinforcing loop looks like from the inside.
    """
    out = {"reliability": {}, "acc_all": None, "acc_user": None}
    wf = walk_forward(feat)
    s = wf[~wf.warm_up]
    if not len(s):
        return out
    correct = s.correct.astype(bool)
    for call in (True, False):
        m = s.call.astype(bool) == call
        if m.any():
            out["reliability"][call] = (float(correct[m].mean()), int(m.sum()))
    out["acc_all"] = float(correct.mean())

    user_only = walk_forward(feat, sources=("user",))
    u = user_only[~user_only.warm_up]
    if len(u):
        out["acc_user"] = float(u.correct.astype(bool).mean())
    return out


def score_unlabelled(con) -> list[dict]:
    """Score every unlabelled run that sits forward of its athlete's label
    frontier. Returns one dict per call; **writes nothing** — the caller does
    the insert, so this module stays side-effect free and testable.

    Two scoping rules, both deliberate:

    **Forward-only.** A run is scored only if it is newer than the athlete's
    most recent existing label. A hole *behind* the frontier is left alone: it
    means a run was skipped or re-keyed, and back-filling it from a model would
    rewrite a head-to-head result that has been settled for months. Those are
    logged for hand review instead, because a silent backfill is the one
    failure here that would be hard to notice and impossible to undo.

    **Never re-score.** A run with any label is invisible to this, whoever
    wrote it. Write-once is what makes a correction permanent.

    A run the model cannot fit — too little history, or one class only —
    yields no dict rather than a guess.
    """
    out = []
    for athlete_id, (name, a) in athlete_frames(con).items():
        labelled = a[a.is_buggy.notna()]
        frontier = labelled.run_date.max() if len(labelled) else pd.Timestamp.min
        for i in a.index[a.is_buggy.isna()]:
            row = a.loc[i]
            ahead = row.run_date > frontier
            train = a[(a.run_date < row.run_date)
                      & a.source.isin(TRAINING_SOURCES)
                      & a.is_buggy.notna()]
            res = score_one(train, a.loc[[i]]) if ahead else None
            out.append({
                "athlete_id": athlete_id,
                "athlete_name": name,
                "run_date": row.run_date,
                "event_id": int(row.event_id),
                "short_name": row.short_name,
                "time": row.time,
                "behind_frontier": not ahead,
                "p": res["p"] if res else None,
                "is_buggy": res["is_buggy"] if res else None,
                "confidence": res["confidence"] if res else None,
                "half_life": res["half_life"] if res else None,
                "n_train": res["n_train"] if res else None,
            })
    return out


def walk_forward(feat: pd.DataFrame, uncorrected: bool = False,
                 sources: tuple = TRAINING_SOURCES) -> pd.DataFrame:
    """Predict every labelled run from its own past only.

    Two modes, and they are **bounds rather than alternatives** — the live
    system sits between them, depending on how much gets corrected:

    * `uncorrected=False` (default) — every prior run trains on its *true*
      label. This is the model measured on its own merits, and the optimistic
      bound: it assumes every wrong estimate gets corrected before the next fit.
    * `uncorrected=True` — each prediction is fed back as an `estimated` label
      and **never corrected**. The pessimistic bound, and the one that shows
      whether the loop is self-stabilising or self-reinforcing.

    Note what the pessimistic bound overstates. Production is write-once: the
    manual labels already in `run_modes` are a permanent anchor no estimate can
    overwrite, whereas this replaces them as it walks. So it is a genuine
    worst case, not a forecast — read it for the *direction and speed* of drift,
    not as the accuracy to expect.
    """
    labelled = feat[feat.source.isin(sources)].copy()
    known = labelled.copy()
    known["_train_y"] = known.is_buggy.astype(bool)
    out = []
    for i in labelled.index:
        prior = known[known.run_date < labelled.loc[i, "run_date"]]
        prior = prior.assign(is_buggy=prior["_train_y"])
        res = score_one(prior, labelled.loc[[i]])
        rec = {
            "athlete_name": labelled.loc[i, "athlete_name"],
            "run_date": labelled.loc[i, "run_date"],
            "short_name": labelled.loc[i, "short_name"],
            "time": labelled.loc[i, "time"],
            "actual": bool(labelled.loc[i, "is_buggy"]),
        }
        if res is None:
            rec.update(p=np.nan, call=None, confidence=np.nan, correct=None,
                       warm_up=True, half_life=None)
        else:
            rec.update(p=res["p"], call=res["is_buggy"], confidence=res["confidence"],
                       correct=res["is_buggy"] == rec["actual"], warm_up=False,
                       half_life=res["half_life"])
            if uncorrected:
                known.loc[i, "_train_y"] = res["is_buggy"]
        out.append(rec)
    return pd.DataFrame(out)


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #
def summarise(wf: pd.DataFrame) -> dict:
    s = wf[~wf.warm_up]
    tp = int(((s.call) & (s.actual)).sum())
    fp = int(((s.call) & (~s.actual)).sum())
    fn = int(((~s.call) & (s.actual)).sum())
    tn = int(((~s.call) & (~s.actual)).sum())
    n = tp + fp + fn + tn
    nan = float("nan")
    return {
        "scored": n, "warm_up": int(wf.warm_up.sum()),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else nan,
        "recall": tp / (tp + fn) if tp + fn else nan,
        "accuracy": (tp + tn) / n if n else nan,
        "ppv": tp / (tp + fp) if tp + fp else nan,
        "npv": tn / (tn + fn) if tn + fn else nan,
        "baseline": max(tp + fn, fp + tn) / n if n else nan,
    }


def _hl(v) -> str:
    """Half-life for display. None means no decay; pandas turns that into NaN
    when it lands in a float column, so both spellings arrive here."""
    if v is None or v != v:
        return "—"
    return f"{int(v)}m"


def _fmt(v, spec=".2f"):
    return "  -  " if v is None or v != v else format(v, spec)


def report(db: str, only: str | None = None) -> None:
    runs = load_runs(db)
    print(f"database: {db}")
    for aid, name in ATHLETES.items():
        if only and name.lower() != only.lower():
            continue
        feat = build_features(runs[runs.athlete_id == aid])
        labelled = feat[feat.source.isin(TRAINING_SOURCES)]
        print(f"\n{'=' * 92}\n{name} — {len(labelled)} runs with evidence "
              f"(user/model; {int((feat.source == 'rule').sum())} "
              f"'rule' rows excluded from training), "
              f"{int(labelled.is_buggy.sum())} buggy "
              f"({labelled.is_buggy.mean():.0%})\n{'=' * 92}")

        wf = walk_forward(feat)                      # optimistic bound
        print(f"{'date':<12}{'parkrun':<30}{'time':>8}{'actual':>9}"
              f"{'call':>9}{'conf':>7}{'hl':>5}  ")
        for _, r in wf.iterrows():
            if r.warm_up:
                print(f"{r.run_date:%Y-%m-%d}  {r.short_name[:28]:<30}{r.time:>8}"
                      f"{'BUGGY' if r.actual else 'regular':>9}{'  —':>9}{'':>7}{'':>5}  warm-up")
                continue
            print(f"{r.run_date:%Y-%m-%d}  {r.short_name[:28]:<30}{r.time:>8}"
                  f"{'BUGGY' if r.actual else 'regular':>9}"
                  f"{'BUGGY' if r.call else 'regular':>9}"
                  f"{r.confidence:>7.2f}"
                  f"{_hl(r.half_life):>5}"
                  f"  {'hit' if r.correct else 'MISS'}")

        s = summarise(wf)
        s_unc = summarise(walk_forward(feat, uncorrected=True))
        print(f"\n  scored {s['scored']}, warm-up {s['warm_up']}   "
              f"TP {s['tp']}  FP {s['fp']}  FN {s['fn']}  TN {s['tn']}")
        print(f"  precision {_fmt(s['precision'])}   recall {_fmt(s['recall'])}   "
              f"accuracy {_fmt(s['accuracy'])}   (always-majority {_fmt(s['baseline'])})")
        print(f"  says BUGGY -> right {_fmt(s['ppv'], '.0%')}   "
              f"says regular -> right {_fmt(s['npv'], '.0%')}")
        print(f"\n  drift bounds — accuracy if every wrong call is corrected "
              f"{_fmt(s['accuracy'])}, if none ever is {_fmt(s_unc['accuracy'])}"
              f"  (precision {_fmt(s['precision'])} -> {_fmt(s_unc['precision'])})")
        if s_unc["accuracy"] == s_unc["accuracy"] and s["accuracy"] == s["accuracy"]:
            gap = s["accuracy"] - s_unc["accuracy"]
            if gap > 0.15:
                print(f"  ** the uncorrected loop collapses (-{gap:.0%}): estimates "
                      f"pull the base rate up, class balancing amplifies it, and it "
                      f"runs away. Reviewing is not optional for this athlete. **")

        band = wf[~wf.warm_up].copy()
        if len(band):
            print("\n  calibration — is confidence a guide to being right?")
            for lo, hi in [(.5, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1.01)]:
                b = band[(band.confidence >= lo) & (band.confidence < hi)]
                if len(b):
                    print(f"    {lo:.1f}-{min(hi,1.0):.1f}  n={len(b):<4} "
                          f"{b.correct.mean():.0%} correct")

        # The runs with no label at all — what the estimator would say if it
        # were live. Displayed only; this module writes nothing.
        unlabelled = feat[feat.source.isna()]
        if len(unlabelled):
            train = labelled.copy()
            print("\n  UNLABELLED — what it would call these (nothing is written):")
            for i in unlabelled.index:
                res = score_one(train[train.run_date < unlabelled.loc[i, "run_date"]],
                                unlabelled.loc[[i]])
                r = unlabelled.loc[i]
                if res is None:
                    print(f"    {r.run_date:%Y-%m-%d}  {r.short_name}  {r.time}  (unfittable)")
                    continue
                hist = s["ppv"] if res["is_buggy"] else s["npv"]
                print(f"    {r.run_date:%Y-%m-%d}  {r.short_name:<28} {r.time:>8}  ->  "
                      f"{'BUGGY' if res['is_buggy'] else 'regular':<8} "
                      f"confidence {res['confidence']:.2f}   "
                      f"(that call has been right {_fmt(hist, '.0%')} of the time)")
                for f, c in sorted(res["contributions"].items(),
                                   key=lambda kv: -abs(kv[1])):
                    print(f"        {f:<12} {float(r[f]):>8.3f}   pushes {c:+.2f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", help="DuckDB to read (default: source of truth, else snapshot)")
    ap.add_argument("--athlete", help="George or Duncan; default both")
    args = ap.parse_args()
    report(resolve_db(args.db), args.athlete)
    print("\nNothing was written. This module only reports.")


if __name__ == "__main__":
    main()
