"""Метрики, порог, бутстреп по пациентам, тесты и поправки для отчёта.

Ни одна функция не падает на вырожденных выходах (одна метка, одинаковые logit,
пустая группа, n < 2): вместо числа возвращается ``None`` и текст причины.
Решение принимается по logit; порог показывается и как logit, и как вероятность.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

# Метрики, не зависящие от доли положительного класса (config_summary.md, «Правила расчёта»).
PREVALENCE_FREE = ("auc", "sensitivity", "specificity", "balanced_accuracy", "youden_j")
THRESHOLD_FREE = ("auc", "pr_auc")


@dataclass(frozen=True)
class Counts:
    tp: int
    fp: int
    tn: int
    fn: int


def counts(labels: np.ndarray, logits: np.ndarray, threshold_logit: float) -> Counts:
    predicted = logits >= threshold_logit
    positive = labels == 1
    return Counts(
        tp=int(np.sum(predicted & positive)),
        fp=int(np.sum(predicted & ~positive)),
        tn=int(np.sum(~predicted & ~positive)),
        fn=int(np.sum(~predicted & positive)),
    )


def _ratio(a: float, b: float) -> float | None:
    return None if b == 0 else a / b


def auc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    """AUC по рангам (статистика Манна — Уитни, совпадения — половина)."""
    positives = scores[labels == 1]
    negatives = scores[labels == 0]
    if len(positives) == 0 or len(negatives) == 0:
        return None
    from scipy.stats import rankdata

    ranks = rankdata(np.concatenate([positives, negatives]))
    rank_sum = ranks[: len(positives)].sum()
    u = rank_sum - len(positives) * (len(positives) + 1) / 2
    return float(u / (len(positives) * len(negatives)))


def pr_auc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    if np.sum(labels == 1) == 0:
        return None
    from sklearn.metrics import average_precision_score

    return float(average_precision_score(labels, scores))


def metric_value(name: str, labels: np.ndarray, logits: np.ndarray, threshold_logit: float | None) -> float | None:
    if len(labels) == 0:
        return None
    if name == "auc":
        return auc(labels, logits)
    if name == "pr_auc":
        return pr_auc(labels, logits)
    if threshold_logit is None:
        return None
    c = counts(labels, logits, threshold_logit)
    sensitivity = _ratio(c.tp, c.tp + c.fn)
    specificity = _ratio(c.tn, c.tn + c.fp)
    if name == "sensitivity":
        return sensitivity
    if name == "specificity":
        return specificity
    if name in ("balanced_accuracy", "youden_j"):
        if sensitivity is None or specificity is None:
            return None
        return (sensitivity + specificity) / 2 if name == "balanced_accuracy" else sensitivity + specificity - 1
    if name == "accuracy":
        return _ratio(c.tp + c.tn, c.tp + c.tn + c.fp + c.fn)
    if name == "ppv":
        return _ratio(c.tp, c.tp + c.fp)
    if name == "npv":
        return _ratio(c.tn, c.tn + c.fn)
    if name == "f1":
        return _ratio(2 * c.tp, 2 * c.tp + c.fp + c.fn)
    if name == "mcc":
        denominator = math.sqrt((c.tp + c.fp) * (c.tp + c.fn) * (c.tn + c.fp) * (c.tn + c.fn))
        return _ratio(c.tp * c.tn - c.fp * c.fn, denominator)
    raise ValueError(f"неизвестная метрика {name}")


# ---------------------------------------------------------------------------
# Порог


@dataclass(frozen=True)
class Threshold:
    logit: float | None
    probability: float | None
    rule: str
    message: str | None


def logit_of(probability: float) -> float:
    if probability <= 0:
        return -math.inf
    if probability >= 1:
        return math.inf
    return math.log(probability / (1 - probability))


def probability_of(logit: float) -> float:
    if logit == math.inf:
        return 1.0
    if logit == -math.inf:
        return 0.0
    return 1.0 / (1.0 + math.exp(-logit))


def fixed_threshold(value: float) -> Threshold:
    return Threshold(logit=logit_of(value), probability=value, rule="fixed", message=None)


def youden_threshold(labels: np.ndarray, logits: np.ndarray) -> Threshold:
    """Порог с наибольшим J = чувствительность + специфичность − 1 (положительно, если logit ≥ порога).

    Среди равных J берётся наименьший порог. При одной метке порог не выбирается;
    при одинаковых logit порог вырожденный (J = 0) — это сообщается.
    """
    if len(labels) == 0:
        return Threshold(None, None, "youden", "группа выбора порога пуста: порог не выбран")
    if len(np.unique(labels)) < 2:
        return Threshold(None, None, "youden", "в группе выбора порога один класс: порог не выбран")
    candidates = np.unique(logits)
    best_j, best_t = -math.inf, None
    n_pos = np.sum(labels == 1)
    n_neg = np.sum(labels == 0)
    for t in candidates:
        predicted = logits >= t
        j = np.sum(predicted & (labels == 1)) / n_pos + np.sum(~predicted & (labels == 0)) / n_neg - 1
        if j > best_j + 1e-15:
            best_j, best_t = j, float(t)
    message = None
    if len(candidates) == 1:
        message = "все logit группы выбора порога одинаковы: порог вырожденный (J = 0)"
    elif best_j <= 0:
        message = f"наибольшее J = {best_j:.3g}: порог не разделяет классы"
    return Threshold(best_t, probability_of(best_t), "youden", message)


# ---------------------------------------------------------------------------
# Бутстреп по пациентам


def patient_index(patients: np.ndarray) -> tuple[np.ndarray, list[np.ndarray]]:
    """Уникальные пациенты и строки каждого пациента."""
    unique, inverse = np.unique(patients, return_inverse=True)
    rows = [np.flatnonzero(inverse == i) for i in range(len(unique))]
    return unique, rows


def resample_rows(rows: list[np.ndarray], rng: np.random.Generator) -> np.ndarray:
    chosen = rng.integers(0, len(rows), size=len(rows))
    return np.concatenate([rows[i] for i in chosen]) if len(rows) else np.array([], dtype=int)


@dataclass(frozen=True)
class Interval:
    low: float | None
    high: float | None
    defined: int
    total: int
    message: str | None


def percentile_interval(values: Sequence[float | None], level: float) -> Interval:
    defined = np.array([v for v in values if v is not None and not math.isnan(v)], dtype=float)
    total = len(values)
    if len(defined) == 0:
        return Interval(None, None, 0, total, "интервал не определён: метрика не определена ни в одной перевыборке")
    alpha = (1 - level) / 2
    low, high = np.quantile(defined, [alpha, 1 - alpha])
    message = None
    if len(defined) < total:
        message = f"метрика определена в {len(defined)} из {total} перевыборок"
    if low == high:
        message = (message + "; " if message else "") + "нулевая ширина интервала"
    return Interval(float(low), float(high), len(defined), total, message)


def bootstrap_metric(
    labels: np.ndarray,
    logits: np.ndarray,
    patients: np.ndarray,
    metric: Callable[[np.ndarray, np.ndarray], float | None],
    n_resamples: int,
    level: float,
    seed: int,
) -> Interval:
    """Доверительный интервал перевыборкой пациентов целиком (каждый пациент со всеми снимками)."""
    if len(labels) == 0:
        return Interval(None, None, 0, n_resamples, "группа пуста")
    _, rows = patient_index(patients)
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(n_resamples):
        idx = resample_rows(rows, rng)
        values.append(metric(labels[idx], logits[idx]))
    return percentile_interval(values, level)


@dataclass(frozen=True)
class TestResult:
    difference: float | None
    low: float | None
    high: float | None
    p_value: float | None
    message: str | None


def _two_sided_bootstrap_p(differences: np.ndarray) -> float:
    return float(min(1.0, 2 * min(np.mean(differences <= 0), np.mean(differences >= 0))))


def bootstrap_difference(
    a: tuple[np.ndarray, np.ndarray, np.ndarray],
    b: tuple[np.ndarray, np.ndarray, np.ndarray],
    metric: Callable[[np.ndarray, np.ndarray], float | None],
    paired: bool,
    n_resamples: int,
    level: float,
    seed: int,
) -> TestResult:
    """Разность метрики A − B: интервал и p перевыборкой пациентов.

    ``paired``: одни и те же снимки в двух условиях; пациенты перевыбираются один раз
    для обеих групп. Иначе группы перевыбираются независимо.
    """
    (la, sa, pa), (lb, sb, pb) = a, b
    value_a, value_b = metric(la, sa), metric(lb, sb)
    if value_a is None or value_b is None:
        return TestResult(None, None, None, None, "метрика не определена в одной из групп")
    rng = np.random.default_rng(seed)
    differences = []
    if paired:
        patients = np.unique(pa)
        rows_a = [np.flatnonzero(pa == p) for p in patients]
        rows_b = [np.flatnonzero(pb == p) for p in patients]
        for _ in range(n_resamples):
            chosen = rng.integers(0, len(patients), size=len(patients))
            ia = np.concatenate([rows_a[i] for i in chosen])
            ib = np.concatenate([rows_b[i] for i in chosen])
            va, vb = metric(la[ia], sa[ia]), metric(lb[ib], sb[ib])
            if va is not None and vb is not None:
                differences.append(va - vb)
    else:
        _, rows_a = patient_index(pa)
        _, rows_b = patient_index(pb)
        for _ in range(n_resamples):
            ia, ib = resample_rows(rows_a, rng), resample_rows(rows_b, rng)
            va, vb = metric(la[ia], sa[ia]), metric(lb[ib], sb[ib])
            if va is not None and vb is not None:
                differences.append(va - vb)
    if not differences:
        return TestResult(value_a - value_b, None, None, None, "разность не определена ни в одной перевыборке")
    d = np.array(differences)
    alpha = (1 - level) / 2
    low, high = np.quantile(d, [alpha, 1 - alpha])
    message = None if len(d) == n_resamples else f"разность определена в {len(d)} из {n_resamples} перевыборок"
    return TestResult(value_a - value_b, float(low), float(high), _two_sided_bootstrap_p(d), message)


# ---------------------------------------------------------------------------
# Кластерный DeLong (Обуховски): кластер — пациент


@dataclass(frozen=True)
class _Components:
    auc: float
    v10: np.ndarray  # по кластерам: сумма компонент положительных снимков
    v01: np.ndarray  # по кластерам: сумма компонент отрицательных снимков
    m: np.ndarray  # положительных снимков в кластере
    n: np.ndarray  # отрицательных снимков в кластере


def _components(labels: np.ndarray, scores: np.ndarray, patients: np.ndarray, clusters: np.ndarray) -> _Components | None:
    pos = labels == 1
    neg = ~pos
    M, N = int(pos.sum()), int(neg.sum())
    if M == 0 or N == 0:
        return None
    xs, ys = scores[pos], scores[neg]
    psi = (xs[:, None] > ys[None, :]).astype(float) + 0.5 * (xs[:, None] == ys[None, :])
    auc_value = float(psi.mean())
    comp_pos = psi.sum(axis=1) / N  # по положительным снимкам
    comp_neg = psi.sum(axis=0) / M  # по отрицательным снимкам
    v10 = np.zeros(len(clusters))
    v01 = np.zeros(len(clusters))
    m = np.zeros(len(clusters))
    n = np.zeros(len(clusters))
    index = {c: i for i, c in enumerate(clusters)}
    for value, patient in zip(comp_pos, patients[pos]):
        v10[index[patient]] += value
        m[index[patient]] += 1
    for value, patient in zip(comp_neg, patients[neg]):
        v01[index[patient]] += value
        n[index[patient]] += 1
    return _Components(auc_value, v10, v01, m, n)


def _covariance(c1: _Components, c2: _Components) -> float:
    """Ковариация двух AUC на одних кластерах (Obuchowski, 1997); при c1 = c2 — дисперсия."""
    M, N = c1.m.sum(), c1.n.sum()
    with_pos = c1.m > 0
    with_neg = c1.n > 0
    i10, i01, i = with_pos.sum(), with_neg.sum(), len(c1.m)
    if i10 < 2 or i01 < 2 or i < 2:
        raise ValueError("для кластерного DeLong нужно не меньше двух пациентов в каждом классе")
    d10_1 = c1.v10 - c1.m * c1.auc
    d10_2 = c2.v10 - c2.m * c2.auc
    d01_1 = c1.v01 - c1.n * c1.auc
    d01_2 = c2.v01 - c2.n * c2.auc
    s10 = i10 / ((i10 - 1) * M) * np.sum(d10_1 * d10_2)
    s01 = i01 / ((i01 - 1) * N) * np.sum(d01_1 * d01_2)
    s11 = i / (i - 1) * np.sum(d10_1 * d01_2 + d10_2 * d01_1) / 2
    return float(s10 / M + s01 / N + 2 * s11 / (M * N))


def delong_difference(
    a: tuple[np.ndarray, np.ndarray, np.ndarray],
    b: tuple[np.ndarray, np.ndarray, np.ndarray],
    paired: bool,
    level: float,
) -> TestResult:
    """Разность AUC A − B кластерным DeLong; парный вариант — одни снимки в двух условиях."""
    from scipy.stats import norm

    (la, sa, pa), (lb, sb, pb) = a, b
    try:
        if paired:
            clusters = np.unique(pa)
            ca = _components(la, sa, pa, clusters)
            cb = _components(lb, sb, pb, clusters)
            if ca is None or cb is None:
                return TestResult(None, None, None, None, "в одной из групп один класс")
            variance = _covariance(ca, ca) + _covariance(cb, cb) - 2 * _covariance(ca, cb)
        else:
            ca = _components(la, sa, pa, np.unique(pa))
            cb = _components(lb, sb, pb, np.unique(pb))
            if ca is None or cb is None:
                return TestResult(None, None, None, None, "в одной из групп один класс")
            variance = _covariance(ca, ca) + _covariance(cb, cb)
    except ValueError as error:
        return TestResult(None, None, None, None, str(error))
    difference = ca.auc - cb.auc
    if variance <= 0:
        return TestResult(difference, difference, difference, None, "нулевая дисперсия разности: p не определено")
    se = math.sqrt(variance)
    z = norm.ppf(1 - (1 - level) / 2)
    p = float(2 * norm.sf(abs(difference) / se))
    return TestResult(difference, difference - z * se, difference + z * se, p, None)


def delong_variance(labels: np.ndarray, scores: np.ndarray, patients: np.ndarray) -> float | None:
    c = _components(labels, scores, patients, np.unique(patients))
    if c is None:
        return None
    return _covariance(c, c)


# ---------------------------------------------------------------------------
# Тесты по запускам


@dataclass(frozen=True)
class RunsTest:
    statistic: float | None
    p_value: float | None
    effect_size: float | None
    message: str | None


def paired_runs_test(a: Sequence[float], b: Sequence[float], test: str, effect_size: str) -> RunsTest:
    """``wilcoxon`` или ``paired_t`` по запускам; размер эффекта ``rank_biserial_paired`` или ``none``."""
    from scipy import stats

    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if len(x) < 2:
        return RunsTest(None, None, None, f"запусков с определённой метрикой {len(x)}: тест не выполняется (нужно ≥ 2)")
    d = x - y
    effect = None
    message = None
    if effect_size == "rank_biserial_paired":
        nonzero = d[d != 0]
        if len(nonzero) == 0:
            message = "все разности нулевые: размер эффекта не определён"
        else:
            ranks = stats.rankdata(np.abs(nonzero))
            effect = float((ranks[nonzero > 0].sum() - ranks[nonzero < 0].sum()) / ranks.sum())
    if np.all(d == 0):
        return RunsTest(None, None, effect, "все разности нулевые (одни совпадения): тест не определён")
    if test == "wilcoxon":
        result = stats.wilcoxon(x, y, zero_method="wilcox", alternative="two-sided")
    elif test == "paired_t":
        if np.std(d, ddof=1) == 0:
            return RunsTest(None, None, effect, "разности одинаковы во всех запусках: t-тест не определён")
        result = stats.ttest_rel(x, y)
    else:
        raise ValueError(f"тест {test} не парный по запускам")
    return RunsTest(float(result.statistic), float(result.pvalue), effect, message)


def unpaired_runs_test(a: Sequence[float], b: Sequence[float], test: str, effect_size: str) -> RunsTest:
    """``mann_whitney`` или ``welch_t`` по запускам двух экспериментов; ``cliffs_delta`` или ``none``."""
    from scipy import stats

    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if len(x) < 2 or len(y) < 2:
        return RunsTest(None, None, None, f"запусков: {len(x)} и {len(y)}; тест не выполняется (нужно ≥ 2 в каждой)")
    effect = None
    if effect_size == "cliffs_delta":
        effect = float((np.sum(x[:, None] > y[None, :]) - np.sum(x[:, None] < y[None, :])) / (len(x) * len(y)))
    if test == "mann_whitney":
        if np.all(np.concatenate([x, y]) == x[0]):
            return RunsTest(None, None, effect, "все значения совпадают: тест не определён")
        result = stats.mannwhitneyu(x, y, alternative="two-sided")
    elif test == "welch_t":
        if np.std(x, ddof=1) == 0 and np.std(y, ddof=1) == 0:
            return RunsTest(None, None, effect, "нулевой разброс в обеих группах: t-тест не определён")
        result = stats.ttest_ind(x, y, equal_var=False)
    else:
        raise ValueError(f"тест {test} не непарный по запускам")
    return RunsTest(float(result.statistic), float(result.pvalue), effect, None)


def correct(p_values: Sequence[float | None], method: str) -> list[float | None]:
    """Поправка на множественные сравнения; неопределённые p не участвуют и остаются ``None``."""
    defined = [(i, p) for i, p in enumerate(p_values) if p is not None]
    result: list[float | None] = [None] * len(p_values)
    m = len(defined)
    if method == "none":
        for i, p in defined:
            result[i] = p
    elif method == "bonferroni":
        for i, p in defined:
            result[i] = min(1.0, p * m)
    elif method == "holm":
        running = 0.0
        for rank, (i, p) in enumerate(sorted(defined, key=lambda item: item[1])):
            running = max(running, min(1.0, (m - rank) * p))
            result[i] = running
    else:
        raise ValueError(f"неизвестная поправка {method}")
    return result
