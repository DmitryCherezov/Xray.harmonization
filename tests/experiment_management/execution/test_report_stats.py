"""Метрики, порог, бутстреп, кластерный DeLong, тесты по запускам и поправки — включая вырожденные случаи."""

from __future__ import annotations

import math

import numpy as np
import pytest

from experiment_management.execution.report.stats import (
    auc,
    bootstrap_difference,
    bootstrap_metric,
    correct,
    delong_difference,
    delong_variance,
    fixed_threshold,
    metric_value,
    paired_runs_test,
    unpaired_runs_test,
    youden_threshold,
)

Y = np.array([0, 0, 1, 1, 1, 0])
S = np.array([-2.0, 0.5, 1.0, 2.0, -1.0, -0.5])


def test_threshold_metrics_by_hand():
    # порог 0: предсказано положительно при logit ≥ 0 → TP 2, FN 1, FP 1, TN 2
    assert metric_value("sensitivity", Y, S, 0.0) == pytest.approx(2 / 3)
    assert metric_value("specificity", Y, S, 0.0) == pytest.approx(2 / 3)
    assert metric_value("ppv", Y, S, 0.0) == pytest.approx(2 / 3)
    assert metric_value("f1", Y, S, 0.0) == pytest.approx(2 / 3)
    assert metric_value("mcc", Y, S, 0.0) == pytest.approx(1 / 3)
    assert metric_value("youden_j", Y, S, 0.0) == pytest.approx(1 / 3)
    assert metric_value("balanced_accuracy", Y, S, 0.0) == pytest.approx(2 / 3)


def test_auc_matches_sklearn():
    from sklearn.metrics import roc_auc_score

    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 50)
    s = np.round(rng.normal(size=50), 1)  # с совпадениями
    assert auc(y, s) == pytest.approx(roc_auc_score(y, s))


@pytest.mark.parametrize("name", ["auc", "sensitivity", "balanced_accuracy", "mcc", "pr_auc"])
def test_metrics_undefined_with_one_class(name):
    assert metric_value(name, np.zeros(4, int), np.arange(4.0), 0.0) is None


def test_metrics_on_empty_group():
    assert metric_value("auc", np.array([], int), np.array([]), 0.0) is None


def test_youden_picks_best_threshold():
    t = youden_threshold(Y, S)
    assert t.logit == 1.0 and t.message is None  # J = 2/3 при пороге 1.0
    assert t.probability == pytest.approx(1 / (1 + math.exp(-1.0)))


def test_youden_identical_logits_is_degenerate_not_an_error():
    t = youden_threshold(np.array([0, 1, 0, 1]), np.full(4, -13.8))
    assert t.logit == -13.8 and "одинаковы" in t.message


def test_youden_one_class_gives_no_threshold():
    t = youden_threshold(np.ones(3, int), np.arange(3.0))
    assert t.logit is None and "один класс" in t.message
    assert metric_value("sensitivity", Y, S, t.logit) is None


def test_fixed_threshold_extremes():
    assert fixed_threshold(0.5).logit == 0.0
    assert fixed_threshold(1.0).logit == math.inf and fixed_threshold(0.0).logit == -math.inf


def test_bootstrap_interval_contains_value_and_is_repeatable():
    rng = np.random.default_rng(1)
    patients = np.repeat(np.arange(40), 2)
    y = np.repeat(rng.integers(0, 2, 40), 2)
    s = y + rng.normal(size=80)
    a = bootstrap_metric(y, s, patients, lambda yy, ss: auc(yy, ss), 200, 0.95, 7)
    b = bootstrap_metric(y, s, patients, lambda yy, ss: auc(yy, ss), 200, 0.95, 7)
    assert a == b
    assert a.low <= auc(y, s) <= a.high


def test_bootstrap_identical_logits_has_zero_width_message():
    patients = np.arange(10)
    y = np.array([0, 1] * 5)
    s = np.full(10, -13.0)
    interval = bootstrap_metric(y, s, patients, lambda yy, ss: auc(yy, ss), 100, 0.95, 0)
    assert interval.low == interval.high == 0.5
    assert "нулевая ширина" in interval.message


def test_bootstrap_undefined_everywhere():
    interval = bootstrap_metric(np.ones(5, int), np.arange(5.0), np.arange(5), lambda yy, ss: auc(yy, ss), 20, 0.95, 0)
    assert interval.low is None and "не определена" in interval.message


def _standard_delong_variance(y, s):
    pos, neg = s[y == 1], s[y == 0]
    psi = (pos[:, None] > neg[None, :]) + 0.5 * (pos[:, None] == neg[None, :])
    v10, v01 = psi.mean(axis=1), psi.mean(axis=0)
    return v10.var(ddof=1) / len(pos) + v01.var(ddof=1) / len(neg)


def test_clustered_delong_reduces_to_delong_with_one_image_per_patient():
    rng = np.random.default_rng(2)
    y = rng.integers(0, 2, 60)
    s = y + rng.normal(size=60)
    assert delong_variance(y, s, np.arange(60)) == pytest.approx(_standard_delong_variance(y, s))


def test_delong_paired_identical_conditions_has_no_p():
    rng = np.random.default_rng(3)
    y = rng.integers(0, 2, 30)
    s = y + rng.normal(size=30)
    p = np.repeat(np.arange(15), 2)
    result = delong_difference((y, s, p), (y, s, p), paired=True, level=0.95)
    assert result.difference == 0 and result.p_value is None and "нулевая дисперсия" in result.message


def test_delong_unpaired_detects_difference():
    rng = np.random.default_rng(4)
    y = np.array([0, 1] * 100)
    p = np.arange(200)
    good = (y, y * 3 + rng.normal(size=200), p)
    bad = (y, rng.normal(size=200), p + 1000)
    result = delong_difference(good, bad, paired=False, level=0.95)
    assert result.difference > 0.3 and result.p_value < 0.001 and result.low > 0


def test_bootstrap_difference_paired_and_unpaired():
    rng = np.random.default_rng(5)
    y = np.array([0, 1] * 20)
    p = np.arange(40)
    a = (y, y + rng.normal(size=40), p)
    b = (y, rng.normal(size=40), p)
    for paired in (True, False):
        result = bootstrap_difference(a, b, lambda yy, ss: auc(yy, ss), paired, 200, 0.95, 0)
        assert result.difference is not None and 0 <= result.p_value <= 1 and result.low <= result.high


def test_wilcoxon_all_zero_differences_is_a_message():
    result = paired_runs_test([0.5, 0.5, 0.5], [0.5, 0.5, 0.5], "wilcoxon", "rank_biserial_paired")
    assert result.p_value is None and "совпадения" in result.message


def test_runs_test_needs_two_runs():
    assert "≥ 2" in paired_runs_test([0.7], [0.6], "paired_t", "none").message
    assert "≥ 2" in unpaired_runs_test([0.7], [0.6, 0.5], "welch_t", "none").message


def test_wilcoxon_and_rank_biserial():
    result = paired_runs_test([0.9, 0.8, 0.85, 0.7], [0.6, 0.7, 0.8, 0.75], "wilcoxon", "rank_biserial_paired")
    assert result.p_value is not None
    assert result.effect_size == pytest.approx((4 + 3 + 1 - 2) / 10)


def test_cliffs_delta_and_mann_whitney():
    result = unpaired_runs_test([0.9, 0.8, 0.85], [0.6, 0.7, 0.65], "mann_whitney", "cliffs_delta")
    assert result.effect_size == 1.0 and result.p_value is not None


def test_corrections():
    assert correct([0.01, 0.04, None, 0.03], "bonferroni") == [0.03, 0.12, None, 0.09]
    assert correct([0.01, 0.04, None, 0.03], "holm") == [0.03, 0.06, None, 0.06]
    assert correct([0.2, None], "none") == [0.2, None]
