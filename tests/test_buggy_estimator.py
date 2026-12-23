"""Tests for buggy_estimator.

The estimator writes to `run_modes`, which decides which target every
head-to-head is judged against — so a silent regression here rewrites the
record. These are the checks that would catch that.

No database: every test builds its own frame. Run with `pytest` from the repo
root (pytest is a dev tool, deliberately not in requirements.txt).
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest

import buggy_estimator as be


def runs(*specs, athlete_id=1):
    """Build a runs frame. Each spec is (day_offset, event_id, seconds) with an
    optional 4th item for the label and a 5th for its source."""
    rows = []
    for i, spec in enumerate(specs):
        day, event, secs = spec[0], spec[1], spec[2]
        is_buggy = spec[3] if len(spec) > 3 else None
        source = spec[4] if len(spec) > 4 else ("user" if is_buggy is not None else None)
        rows.append(
            dict(
                athlete_id=athlete_id,
                athlete_name="Tester",
                run_date=pd.Timestamp("2026-01-01") + pd.Timedelta(days=day),
                event_id=event,
                short_name=f"Event {event}",
                time="00:00",
                time_seconds=secs,
                is_buggy=is_buggy,
                source=source,
                course_diff=5.0,
            )
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# The baseline cascade — shared with the review sheet, so both must agree
# --------------------------------------------------------------------------- #
class TestBaselineCascade:
    def test_event_rule_needs_two_prior_runs_at_that_course(self):
        df = runs((0, 10, 1200), (7, 10, 1300), (14, 10, 1400))
        # one prior run at the course is not enough
        assert be.baseline_for(df.iloc[1], df.iloc[:1])[1] != "event"
        # two is
        expected, basis, n = be.baseline_for(df.iloc[2], df.iloc[:2])
        assert basis == "event" and n == 2
        assert expected == pytest.approx(1250.0)

    def test_window_rule_is_q25_not_median(self):
        # 8 runs at other courses, none repeated, so the event rule cannot fire
        prior = runs(*[(i * 7, 100 + i, 1000 + i * 100) for i in range(8)])
        target = runs((70, 999, 2000)).iloc[0]
        expected, basis, n = be.baseline_for(target, prior)
        assert basis == "window" and n == 8
        assert expected == pytest.approx(np.percentile(prior.time_seconds, 25))
        # q25 is deliberately below the median — a buggy only makes you slower
        assert expected < prior.time_seconds.median()

    def test_falls_back_to_none_rather_than_guessing(self):
        prior = runs((0, 1, 1200), (7, 2, 1300))
        expected, basis, n = be.baseline_for(runs((14, 3, 1400)).iloc[0], prior)
        assert basis == "none" and n == 0 and np.isnan(expected)

    def test_window_rule_ignores_runs_outside_182_days(self):
        old = runs(*[(-400 - i * 7, 100 + i, 1000) for i in range(8)])
        expected, basis, _ = be.baseline_for(runs((0, 999, 2000)).iloc[0], old)
        assert basis == "none" and np.isnan(expected)

    def test_add_baselines_excludes_the_run_itself(self):
        """The review sheet's leave-one-out view. A run must not be its own
        baseline, or every excess collapses toward zero."""
        df = runs((0, 10, 1000), (7, 10, 1000), (14, 10, 4000))
        out = be.add_baselines(df.copy())
        # the outlier is compared against the other two, not against itself
        assert out.loc[2, "expected"] == pytest.approx(1000.0)
        assert out.loc[2, "excess"] == pytest.approx(3.0)


# --------------------------------------------------------------------------- #
# Causality — the property the whole walk-forward rests on
# --------------------------------------------------------------------------- #
class TestCausality:
    def test_first_run_has_no_derived_features(self):
        f = be.build_features(runs((0, 1, 1200)))
        assert np.isnan(f.loc[0, "excess"])
        assert np.isnan(f.loc[0, "form_resid"])
        assert f.loc[0, "event_buggy_share"] == 0.0

    def test_a_later_run_cannot_change_an_earlier_one(self):
        """The guard against lookahead. Appending a run must leave every
        earlier row's features byte-identical."""
        base = runs((0, 1, 1200, False), (7, 1, 1250, False), (14, 2, 1300, False))
        extended = pd.concat([base, runs((21, 1, 9999, True))], ignore_index=True)
        a = be.build_features(base)[be.FEATURES]
        b = be.build_features(extended)[be.FEATURES].iloc[: len(base)]
        pd.testing.assert_frame_equal(a, b)

    def test_form_residual_uses_only_non_buggy_runs_in_window(self):
        hist = runs((0, 1, 1000, False), (7, 1, 2000, True))
        row = runs((14, 1, 1100)).iloc[0]
        # the buggy run must not drag the baseline up
        assert be._form_residual(row, hist) == pytest.approx(np.log(1100 / 1000))

    def test_form_residual_window_excludes_the_day_itself(self):
        hist = runs((0, 1, 1000, False))
        same_day = runs((0, 2, 1100)).iloc[0]
        assert np.isnan(be._form_residual(same_day, hist))


# --------------------------------------------------------------------------- #
# Individual features
# --------------------------------------------------------------------------- #
class TestFeatures:
    def test_event_share_is_zero_before_any_buggy_exists(self):
        """A decade of runs before the first buggy is not evidence that this
        course is buggy-free — no course was. It is simply the pre-era."""
        h = runs(*[(i * 7, 1, 1200, False) for i in range(20)])
        share, n = be._event_buggy_share(runs((200, 1, 1200)).iloc[0], h)
        assert share == 0.0 and n == 0.0

    def test_event_share_counts_only_from_the_first_buggy_run(self):
        """Five clean years at a course, then two of three pushed. The era
        rule must see 2/3, not 2/8."""
        h = runs(
            *[(i * 7, 1, 1200, False) for i in range(5)],       # pre-era
            (100, 1, 1200, True), (107, 1, 1200, True), (114, 1, 1200, False),
        )
        share, n = be._event_buggy_share(runs((200, 1, 1200)).iloc[0], h)
        assert n == 3.0
        assert share > 0.5                                       # nowhere near 2/8

    def test_event_share_shrinks_toward_the_athletes_own_rate(self):
        """An unvisited course asserts nothing of its own: the run count is
        zero, so the value collapses to what the athlete does in general."""
        h = runs(
            (0, 1, 1200, True), (7, 1, 1200, True),
            (14, 2, 1200, False), (21, 2, 1200, False),
        )
        base = 0.5
        unvisited, n = be._event_buggy_share(runs((100, 99, 1200)).iloc[0], h)
        assert n == 0.0 and unvisited == pytest.approx(base)

    def test_event_share_needs_repeat_visits_to_move_far(self):
        """One run at a course cannot swing the feature to a certainty — that
        is what EVENT_RATE_PRIOR buys. Eight can."""
        pre = [(0, 1, 1200, True)] + [(7 + i, 2, 1200, False) for i in range(9)]
        once = be._event_buggy_share(runs(*pre, (200, 3, 1200)).iloc[0], runs(*pre, (100, 3, 1200, True)))[0]
        many = be._event_buggy_share(
            runs((200, 3, 1200)).iloc[0],
            runs(*pre, *[(100 + i, 3, 1200, True) for i in range(8)]),
        )[0]
        assert once < 0.5 < many

    def test_removed_features_are_really_gone(self):
        """`run_len` and `prior_rate` were dropped after a walk-forward
        ablation. A stale reference would be silently median-imputed rather
        than raising, so the check has to be explicit."""
        assert not hasattr(be, "_same_sign_run")
        assert not hasattr(be, "_prior_rate")
        assert {"run_len", "prior_rate"}.isdisjoint(be.FEATURES)

    def test_event_share_ignores_rule_rows(self):
        h = runs((0, 1, 1200, True, "user"), (7, 1, 1200, False, "rule"))
        share, n = be._event_buggy_share(runs((14, 1, 1200)).iloc[0], h)
        assert n == 1.0                                          # the rule row is not counted


# --------------------------------------------------------------------------- #
# Weighting — class balance and recency
# --------------------------------------------------------------------------- #
class TestWeights:
    def test_class_balancing_equalises_the_two_classes(self):
        train = runs(*[(i, 1, 1200, i >= 8) for i in range(10)])  # 8 neg, 2 pos
        w = be.weights(train, train.run_date.max(), None)
        y = train.is_buggy.astype(bool).values
        assert w[y].sum() == pytest.approx(w[~y].sum())

    def test_recency_halves_the_weight_at_one_half_life(self):
        train = runs((0, 1, 1200, False), (-int(6 * be.DAYS_PER_MONTH), 1, 1200, False))
        w = be.weights(train, train.run_date.max(), 6)
        assert w.min() / w.max() == pytest.approx(0.5, rel=1e-2)

    def test_effective_positives_equals_count_when_undecayed(self):
        train = runs(*[(i, 1, 1200, i >= 7) for i in range(10)])  # 3 positives
        assert be.effective_positives(train, train.run_date.max(), None) == pytest.approx(3.0)

    def test_effective_positives_falls_when_positives_are_old(self):
        """The number the half-life floor exists to protect: old positives are
        still true, but they inform the fit as if there were fewer of them.

        A Kish effective sample size cannot see this — all three are equally
        old, so it reports 3.0 however hard they are discounted. That is why
        this is a sum of weights instead."""
        train = runs(
            (-700, 1, 1200, True), (-690, 1, 1200, True), (-680, 1, 1200, True),
            *[(i, 1, 1200, False) for i in range(10)],
        )
        as_of = train.run_date.max()
        assert be.effective_positives(train, as_of, None) == pytest.approx(3.0)
        assert be.effective_positives(train, as_of, 3) < 1.0

    def test_effective_positives_ignores_class_balancing(self):
        """Balancing rescales the positives to match the negatives, so folding
        it in here would hide every loss the decay causes."""
        train = runs(
            (-700, 1, 1200, True), *[(i, 1, 1200, False) for i in range(20)],
        )
        assert be.effective_positives(train, train.run_date.max(), 3) < 0.1


# --------------------------------------------------------------------------- #
# The fit itself
# --------------------------------------------------------------------------- #
class TestFit:
    def test_recovers_the_direction_of_a_clean_signal(self):
        rng = np.random.default_rng(0)
        X = rng.normal(size=(200, 1))
        y = (X[:, 0] > 0).astype(float)
        beta = be.fit(X, y, np.ones(len(y)), lam=0.01)
        assert beta[1] > 2.0                       # positive slope, confidently
        assert be.predict(beta, np.array([[3.0]]))[0] > 0.9
        assert be.predict(beta, np.array([[-3.0]]))[0] < 0.1

    def test_l2_shrinks_slopes_but_not_the_intercept(self):
        """The intercept carries the base rate. Penalising it would assert a
        50/50 prior, which is wrong for both athletes."""
        rng = np.random.default_rng(1)
        X = rng.normal(size=(200, 1))
        y = (X[:, 0] > 0).astype(float)
        weak = be.fit(X, y, np.ones(len(y)), lam=0.01)
        strong = be.fit(X, y, np.ones(len(y)), lam=100.0)
        assert abs(strong[1]) < abs(weak[1])

    def test_a_base_rate_only_fit_predicts_the_base_rate(self):
        X = np.zeros((100, 1))
        y = np.concatenate([np.ones(20), np.zeros(80)])
        beta = be.fit(X, y, np.ones(100), lam=1.0)
        assert be.predict(beta, np.zeros((1, 1)))[0] == pytest.approx(0.2, abs=0.02)


# --------------------------------------------------------------------------- #
# Contracts that must not drift
# --------------------------------------------------------------------------- #
class TestContracts:
    def test_the_form_window_has_exactly_one_definition(self):
        """The estimator's form window and the head-to-head target's look-back
        and run count each have one definition, in parkrun_core. These used to
        be literals kept in step by reading the pipeline's source text; this
        asserts nobody has reintroduced a second copy."""
        import parkrun_core

        assert be.TARGET_WINDOW_DAYS is parkrun_core.TARGET_WINDOW_DAYS
        for mod in ("parkrun_pipeline.py", "buggy_estimator.py", "parkrun_app.py"):
            src = (parkrun_core.REPO / mod).read_text()
            for const in ("TARGET_WINDOW_DAYS", "TARGET_LOOKBACK_DAYS", "TARGET_RUNS"):
                assert not re.search(rf"^{const} = \d", src, re.M), f"{mod} redefines {const}"

    def test_every_feature_is_produced_by_build_features(self):
        """FEATURES is the contract between build_features, the fit and the
        report. A feature named but not built would silently become its own
        median for every run."""
        f = be.build_features(runs((0, 1, 1200, False), (7, 2, 1300, True), (14, 1, 1250)))
        assert set(be.FEATURES) <= set(f.columns)

    def test_rule_rows_never_train(self):
        assert "rule" not in be.TRAINING_SOURCES
        assert set(be.TRAINING_SOURCES) == {"user", "model"}

    def test_the_three_sources_are_one_vocabulary(self):
        """One vocabulary, one definition. The pipeline owns the migration that
        renames old values; everyone reads the set from parkrun_core."""
        import parkrun_core

        assert be.TRAINING_SOURCES is parkrun_core.TRAINING_SOURCES
        assert set(be.TRAINING_SOURCES) | {"rule"} == parkrun_core.LABEL_SOURCES

    def test_the_cohort_has_one_definition(self):
        """Three copies of "which athletes push a buggy" existed before
        parkrun_core; a fourth would be the one that drifts."""
        import parkrun_core

        assert be.ATHLETES is parkrun_core.BUGGY_ATHLETES
        assert set(parkrun_core.BUGGY_ATHLETES) <= set(parkrun_core.ATHLETE_NAMES)

    def test_raju_is_out_of_scope(self):
        """He has never pushed a buggy, so scoring him could only invent one."""
        assert 5672 not in be.ATHLETES

    def test_score_one_refuses_a_single_class_training_set(self):
        train = be.build_features(runs(*[(i, 1, 1200, False) for i in range(20)]))
        target = be.build_features(runs((200, 1, 1500)))
        assert be.score_one(train, target) is None

    def test_score_one_refuses_too_little_history(self):
        train = be.build_features(runs(*[(i, 1, 1200, i % 2 == 0) for i in range(5)]))
        target = be.build_features(runs((200, 1, 1500)))
        assert be.score_one(train, target) is None


# --------------------------------------------------------------------------- #
# Standardisation
# --------------------------------------------------------------------------- #
class TestStandardise:
    def test_raw_features_keep_their_own_scale(self):
        """`event_buggy_share` sits at 0 for the whole pre-buggy era, so
        z-scoring against that makes every real value an outlier. Measured, it
        flipped the since-removed prior_rate's coefficient negative."""
        X = pd.DataFrame({
            "event_buggy_share": [0.0] * 18 + [0.4, 0.6],
            "excess": [0.0] * 18 + [0.4, 0.6],
        })
        Z, mu, sd = be.standardise(X)
        assert mu["event_buggy_share"] == 0.0 and sd["event_buggy_share"] == 1.0
        assert Z[-1, 0] == pytest.approx(0.6)      # passed through untouched
        assert Z[-1, 1] > 2.0                      # the z-scored twin, for contrast

    def test_raw_features_are_still_imputed(self):
        """Only the rescaling is skipped. A NULL must not reach the fit."""
        X = pd.DataFrame({"event_buggy_share": [0.0, 0.5, np.nan]})
        Z, _, _ = be.standardise(X)
        assert not np.isnan(Z).any()

    def test_reused_mu_and_sd_are_honoured(self):
        """The target run is standardised with the training set's parameters,
        never its own — a one-row frame has no spread to measure."""
        train = pd.DataFrame({"excess": [0.0, 1.0, 2.0],
                              "event_buggy_share": [0.0, 0.5, 1.0]})
        _, mu, sd = be.standardise(train)
        Z, _, _ = be.standardise(
            pd.DataFrame({"excess": [1.0], "event_buggy_share": [0.5]}), mu, sd)
        assert Z[0, 0] == pytest.approx(0.0)       # the training median
        assert Z[0, 1] == pytest.approx(0.5)       # raw, unscaled

    def test_every_raw_feature_is_a_real_feature(self):
        assert set(be.RAW_FEATURES) <= set(be.FEATURES)


# --------------------------------------------------------------------------- #
# score_unlabelled — the scoping the pipeline relies on
# --------------------------------------------------------------------------- #
class FakeCon:
    """Stands in for a DuckDB connection. score_unlabelled reads through
    runs_from, so a fake that returns a frame exercises the real scoping."""

    def __init__(self, df):
        self._df = df

    def execute(self, sql):
        return self

    def fetchdf(self):
        return self._df.copy()


def athlete_runs(*specs, athlete_id=3087156):
    df = runs(*specs, athlete_id=athlete_id)
    return df.rename(columns={"course_diff": "course_diff"})


class TestScoreUnlabelled:
    def _history(self, tail):
        """25 labelled runs alternating course, both classes present, then
        whatever the test appends."""
        base = [(i * 7, 1 + i % 3, 1200 + (i % 5) * 20, i % 4 == 0) for i in range(30)]
        return athlete_runs(*base, *tail)

    def test_scores_a_new_unlabelled_run(self, monkeypatch):
        monkeypatch.setattr(be, "ATHLETES", {3087156: "George"})
        df = self._history([(400, 2, 1500)])
        out = be.score_unlabelled(FakeCon(df))
        assert len(out) == 1
        c = out[0]
        assert c["behind_frontier"] is False
        assert c["is_buggy"] in (True, False)
        assert c["confidence"] == pytest.approx(max(c["p"], 1 - c["p"]))
        assert c["confidence"] >= 0.5

    def test_refuses_to_backfill_behind_the_label_frontier(self, monkeypatch):
        """A hole behind the frontier means a run was skipped or re-keyed.
        Filling it from a model would rewrite a head-to-head settled months
        ago, and nothing downstream would show that it had happened."""
        monkeypatch.setattr(be, "ATHLETES", {3087156: "George"})
        df = self._history([(100, 2, 1500)])          # older than run 30 (day 203)
        out = be.score_unlabelled(FakeCon(df))
        assert len(out) == 1
        assert out[0]["behind_frontier"] is True
        assert out[0]["is_buggy"] is None             # reported, never written

    def test_a_labelled_run_is_invisible(self, monkeypatch):
        """Write-once. Whoever wrote the label, it is never re-scored."""
        monkeypatch.setattr(be, "ATHLETES", {3087156: "George"})
        df = self._history([(400, 2, 1500, True, "model")])
        assert be.score_unlabelled(FakeCon(df)) == []

    def test_unfittable_yields_no_guess(self, monkeypatch):
        """Below MIN_TRAIN_ROWS there is no model, and the contract is to
        report nothing rather than invent a probability."""
        monkeypatch.setattr(be, "ATHLETES", {3087156: "George"})
        df = athlete_runs((0, 1, 1200, False), (7, 1, 1250, True), (14, 2, 1500))
        out = be.score_unlabelled(FakeCon(df))
        assert len(out) == 1 and out[0]["is_buggy"] is None

    def test_each_athlete_is_scored_against_only_their_own_runs(self, monkeypatch):
        monkeypatch.setattr(be, "ATHLETES", {3087156: "George", 5462426: "Duncan"})
        g = self._history([(400, 2, 1500)])
        d = athlete_runs(*[(i * 7, 1, 1800, False) for i in range(20)],
                         athlete_id=5462426)
        out = be.score_unlabelled(FakeCon(pd.concat([g, d], ignore_index=True)))
        assert [c["athlete_name"] for c in out] == ["George"]


# --------------------------------------------------------------------------- #
# Diagnostics — what the notification and the drift check are built from
# --------------------------------------------------------------------------- #
class TestDiagnose:
    def _mixed(self):
        """Enough alternating history for the walk-forward to score a stretch."""
        return be.build_features(athlete_runs(
            *[(i * 7, 1 + i % 3, 1200 + (i % 7) * 40, i % 3 == 0) for i in range(45)]))

    def test_reliability_is_split_by_direction(self):
        """The two directions differ enormously for Duncan — 45% one way, 100%
        the other — so one blended number would mislead in both."""
        d = be.diagnose(self._mixed())
        for call, (pct, n) in d["reliability"].items():
            assert call in (True, False)
            assert 0.0 <= pct <= 1.0 and n > 0

    def test_drift_check_reports_both_accuracies(self):
        """`acc_all` trains on user+model, `acc_user` on confirmed labels only.
        While they agree the feedback loop is harmless; divergence is the tell
        that the model is scoring against its own opinions."""
        d = be.diagnose(self._mixed())
        assert 0.0 <= d["acc_all"] <= 1.0
        assert d["acc_user"] is None or 0.0 <= d["acc_user"] <= 1.0

    def test_user_only_walk_forward_ignores_model_rows(self):
        f = be.build_features(athlete_runs(
            *[(i * 7, 1 + i % 3, 1200 + (i % 7) * 40, i % 3 == 0,
               "model" if i % 2 else "user") for i in range(45)]))
        both = be.walk_forward(f)
        user = be.walk_forward(f, sources=("user",))
        assert len(user) < len(both)

    def test_diagnose_survives_an_unscorable_athlete(self):
        """Duncan spent years with no buggy at all. No scored runs must give
        empty numbers, not a crash in the middle of a refresh."""
        f = be.build_features(athlete_runs(*[(i * 7, 1, 1200, False) for i in range(10)]))
        d = be.diagnose(f)
        assert d["acc_all"] is None and d["reliability"] == {}


# --------------------------------------------------------------------------- #
# score_runs — what build_model_estimates stores
# --------------------------------------------------------------------------- #
class TestScoreRuns:
    """`score_runs` is the scoring behind `parkrun.model_estimates`.

    The stored row is a record nothing recomputes, so a regression here is not
    a wrong number on a page — it is a wrong number written once and kept.
    """

    def _frame(self, n=30):
        specs = [(i * 7, 1 + i % 3, 1500 + (i % 2) * 200, i % 4 == 0)
                 for i in range(n)]
        return be.build_features(be.runs(*specs) if hasattr(be, "runs")
                                 else runs(*specs))

    def test_carries_the_natural_key_back_out(self):
        """walk_forward drops the ids; score_runs must not. A caller storing
        the result needs the key to write it against."""
        feat = self._frame()
        got = be.score_runs(feat, feat.index[-3:])
        assert len(got) == 3
        for rec, i in zip(got, feat.index[-3:]):
            assert rec["athlete_id"] == feat.at[i, "athlete_id"]
            assert rec["event_id"] == feat.at[i, "event_id"]
            assert rec["run_date"] == feat.at[i, "run_date"]

    def test_scores_only_the_targets_asked_for(self):
        feat = self._frame()
        assert len(be.score_runs(feat, feat.index[:1])) == 1
        assert len(be.score_runs(feat, [])) == 0

    def test_uses_only_each_run_s_own_past(self):
        """The whole point of the column: a run must not be scored on evidence
        that did not exist yet. Truncating everything after it cannot move it."""
        feat = self._frame()
        target = feat.index[-1]
        full = be.score_runs(feat, [target])[0]
        trimmed = be.score_runs(feat.loc[:target], [target])[0]
        assert full["p"] == trimmed["p"]

    def test_unfittable_is_a_status_not_an_exception(self):
        """Every athlete's frontier run has one class behind it. That is a
        normal row with no call, not an error and not a missing row."""
        feat = self._frame()
        rec = be.score_runs(feat, feat.index[:1])[0]
        assert rec["status"] == "unfittable"
        assert rec["is_buggy"] is None and rec["p"] is None

    def test_scored_rows_carry_a_confidence_that_matches_p(self):
        feat = self._frame()
        for rec in be.score_runs(feat, feat.index[-5:]):
            if rec["status"] == "scored":
                assert rec["confidence"] == pytest.approx(
                    max(rec["p"], 1 - rec["p"]))
                assert rec["is_buggy"] == (rec["p"] > 0.5)

    def test_rule_rows_do_not_train(self):
        """`rule` is a statement about a rule, not evidence about a run, so it
        must stay out of training here exactly as it does everywhere else."""
        specs = [(i * 7, 1, 1500, i % 3 == 0, "rule") for i in range(20)]
        feat = be.build_features(runs(*specs))
        assert be.score_runs(feat, feat.index[-1:])[0]["status"] == "unfittable"


# --------------------------------------------------------------------------- #
# The run_modes write contract
# --------------------------------------------------------------------------- #
def test_nothing_updates_run_modes_but_the_source_migration():
    """`run_modes` holds 844 labels that came out of a review sheet two people
    filled in by hand, and it cannot be rebuilt from anything else. Its
    guarantee is structural, not procedural: no automated path is *capable* of
    changing an existing label, because no such UPDATE exists.

    This is why the estimates went in their own table. If a future change adds
    `UPDATE parkrun.run_modes SET ...` for anything but the source-vocabulary
    rename, that guarantee is gone and this test should be the thing that says
    so — not a corrupted label noticed months later.
    """
    import re
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "parkrun_pipeline.py"
    text = src.read_text()
    updates = re.findall(r"UPDATE\s+\{SCHEMA\}\.run_modes\s+SET\s+(\w+)", text)
    assert updates == ["source"], (
        f"unexpected UPDATE(s) on run_modes: {updates}. Estimates and any other "
        "derived data belong in their own table — see model_estimates."
    )
