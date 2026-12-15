"""Числа отчёта по одному запуску и сводка по запускам.

Сначала считаются таблицы (``pandas.DataFrame``), потом по ним строятся рисунки и
PDF (``config_summary.md``, блок отчёта). Порог выбирается в каждом запуске по
группе ``chosen_on`` и применяется без изменений ко всем группам. Интервалы —
бутстреп по пациентам; сид перевыборки — сид обучения запуска (в конфиге
отдельного сида бутстрепа нет; решение записано в
``experiment_implementation_discussion.md``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from experiment_management.config.blocks import (
    ComparisonsSection,
    OverallSection,
    PngBinaryClassificationReportConfig,
    SubgroupsSection,
)

from .data import RACE_NOT_MAPPED, ReportRun, group_filter, select_group
from .stats import (
    PREVALENCE_FREE,
    Threshold,
    bootstrap_difference,
    bootstrap_metric,
    correct,
    counts,
    delong_difference,
    fixed_threshold,
    metric_value,
    paired_runs_test,
    unpaired_runs_test,
    youden_threshold,
)


def _fmt_age(pair: tuple[int, int]) -> str:
    return f"{pair[0]}–{pair[1]}"


@dataclass
class RunResult:
    """Числа одного запуска."""

    run: ReportRun
    threshold: Threshold
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    values: dict[tuple[str, str], float | None] = field(default_factory=dict)  # (тег группы, метрика) → значение
    group_sizes: dict[str, tuple[int, int]] = field(default_factory=dict)  # тег → (пациенты, снимки)
    messages: list[str] = field(default_factory=list)


def chosen_on_tag(report: PngBinaryClassificationReportConfig, run: ReportRun) -> str | None:
    chosen = report.threshold.chosen_on
    if isinstance(chosen, dict):
        return chosen.get(run.experiment or "")
    return chosen


def run_threshold(report: PngBinaryClassificationReportConfig, run: ReportRun) -> Threshold:
    if report.threshold.rule == "fixed":
        return fixed_threshold(report.threshold.value)
    group = report.groups[chosen_on_tag(report, run)]
    rows = group_filter(run.outputs, group)  # порог выбирается на validation без исключения пациентов
    return youden_threshold(rows["label"].to_numpy(dtype=int), rows["logit"].to_numpy(dtype=float))


def _metric_fn(name: str, threshold: Threshold):
    return lambda labels, logits: metric_value(name, labels, logits, threshold.logit)


def _row_for_metric(name, labels, logits, patients, threshold, report, seed) -> dict[str, Any]:
    value = metric_value(name, labels, logits, threshold.logit)
    row: dict[str, Any] = {"metric": name, "value": value, "low": None, "high": None, "message": None}
    if value is None:
        row["message"] = "метрика не определена (один класс, пустая группа или нет порога)"
        return row
    if report.ci is not None:
        interval = bootstrap_metric(
            labels, logits, patients, _metric_fn(name, threshold), report.ci.n_resamples, report.ci.level, seed
        )
        row.update({"low": interval.low, "high": interval.high, "message": interval.message})
    return row


def _belongs(run: ReportRun, group) -> bool:
    """В отчёте по ссылке группа относится к своему эксперименту."""
    return group.experiment is None or group.experiment == run.experiment


def compute_overall(result: RunResult, report, section: OverallSection) -> pd.DataFrame:
    rows = []
    seed = result.run.run.training_seed
    for tag in section.groups:
        group = report.groups[tag]
        if not _belongs(result.run, group):
            continue
        selected = select_group(result.run.outputs, group)
        labels, logits, patients = selected.arrays()
        result.group_sizes[tag] = (selected.patients, selected.images)
        c = counts(labels, logits, result.threshold.logit) if result.threshold.logit is not None else None
        base = {
            "run": result.run.run_id,
            "group": tag,
            "patients": selected.patients,
            "images": selected.images,
            "excluded_patients": selected.excluded_patients,
            "excluded_images": selected.excluded_images,
            "patient_check": "нет (NA)" if selected.unchecked else "да",
            "prevalence": float(np.mean(labels)) if len(labels) else None,
            "tp": None if c is None else c.tp,
            "fp": None if c is None else c.fp,
            "tn": None if c is None else c.tn,
            "fn": None if c is None else c.fn,
        }
        if not len(labels):
            result.messages.append(f"группа {tag}: после проверки пациентов снимков нет")
        for name in section.metrics:
            row = _row_for_metric(name, labels, logits, patients, result.threshold, report, seed)
            result.values[(tag, name)] = row["value"]
            rows.append({**base, **row, "prevalence_free": name in PREVALENCE_FREE})
    return pd.DataFrame(rows)


def _subgroup_masks(rows: pd.DataFrame, grouping: list[str], age_groups) -> list[tuple[str, pd.Series]]:
    parts: list[list[tuple[str, pd.Series]]] = []
    for feature in grouping:
        if feature == "sex":
            parts.append([(f"sex={value}", rows["sex"] == value) for value in ("F", "M")])
        elif feature == "age_group":
            parts.append(
                [(f"age={_fmt_age(pair)}", rows["age"].between(pair[0], pair[1])) for pair in age_groups]
            )
        elif feature == "race":
            raise NotImplementedError(f"{RACE_NOT_MAPPED}: подгруппы по расе недоступны")
        else:
            raise ValueError(f"неизвестный признак {feature}")
    combos: list[tuple[str, pd.Series]] = [("", pd.Series(True, index=rows.index))]
    for options in parts:
        combos = [
            ((name + ", " if name else "") + label, mask & option)
            for name, mask in combos
            for label, option in options
        ]
    return combos


def compute_subgroups(result: RunResult, report, section: SubgroupsSection) -> pd.DataFrame:
    rows = []
    seed = result.run.run.training_seed
    for tag in section.groups:
        group = report.groups[tag]
        if not _belongs(result.run, group):
            continue
        selected = select_group(result.run.outputs, group)
        for grouping in section.by:
            for name, mask in _subgroup_masks(selected.rows, grouping, section.age_groups):
                sub = selected.rows[mask]
                per_class = {label: int(sub.loc[sub["label"] == label, "patient_id"].nunique()) for label in (0, 1)}
                base = {
                    "run": result.run.run_id,
                    "group": tag,
                    "grouping": " × ".join(grouping),
                    "subgroup": name,
                    "patients": int(sub["patient_id"].nunique()),
                    "images": len(sub),
                    "patients_negative": per_class[0],
                    "patients_positive": per_class[1],
                }
                small = min(per_class.values()) < section.min_group_size
                labels = sub["label"].to_numpy(dtype=int)
                logits = sub["logit"].to_numpy(dtype=float)
                patients = sub["patient_id"].to_numpy(dtype="int64")
                for metric in section.metrics:
                    if small:
                        row = {"metric": metric, "value": None, "low": None, "high": None,
                               "message": f"мало данных: меньше {section.min_group_size} пациентов в классе"}
                    else:
                        row = _row_for_metric(metric, labels, logits, patients, result.threshold, report, seed)
                    result.values[(f"{tag}|{name}", metric)] = row["value"]
                    rows.append({**base, **row})
    return pd.DataFrame(rows)


# Признак подгруппы → столбец выходов, по которому пациент без значения не входит в подгруппы.
_SUBGROUP_COLUMNS = {"sex": "sex", "age_group": "age"}


def subgroups_missing(result: RunResult, report, section: SubgroupsSection) -> pd.DataFrame:
    """Пациенты и снимки групп без пола или без возраста: в подгруппы по этому признаку не входят.

    Число показывается рядом с таблицей подгрупп (``config_summary.md``, «Сведения о
    пациенте для подгрупп»); в группах без условия такие пациенты учитываются.
    """
    features = [feature for feature in _SUBGROUP_COLUMNS if any(feature in grouping for grouping in section.by)]
    rows = []
    for tag in section.groups:
        group = report.groups[tag]
        if not _belongs(result.run, group):
            continue
        selected = select_group(result.run.outputs, group).rows
        for feature in features:
            column = _SUBGROUP_COLUMNS[feature]
            missing = selected[selected[column].isna()]
            rows.append({
                "run": result.run.run_id,
                "group": tag,
                "feature": "sex" if feature == "sex" else "age",
                "patients": int(missing["patient_id"].nunique()),
                "images": len(missing),
            })
    return pd.DataFrame(rows, columns=["run", "group", "feature", "patients", "images"])


def missing_lines(table: pd.DataFrame) -> list[str]:
    """Строки «без пола: N пациентов, M снимков» по группам; по нескольким запускам — от min до max."""
    lines = []
    if table is None or not len(table):
        return lines
    words = {"sex": "без пола", "age": "без возраста"}
    for (group, feature), part in table.groupby(["group", "feature"], sort=False):
        patients = sorted(set(part["patients"]))
        images = sorted(set(part["images"]))
        text_p = str(patients[0]) if len(patients) == 1 else f"{patients[0]}–{patients[-1]}"
        text_i = str(images[0]) if len(images) == 1 else f"{images[0]}–{images[-1]}"
        lines.append(f"группа {group}, {words[feature]}: {text_p} пациентов, {text_i} снимков (в подгруппы по признаку не входят)")
    return lines


def _same_images(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    key = ["patient_id", "study_id", "image_id"]
    return len(a) == len(b) and a[key].sort_values(key).reset_index(drop=True).equals(
        b[key].sort_values(key).reset_index(drop=True)
    )


def compute_single_run_comparisons(result: RunResult, report, section: ComparisonsSection) -> pd.DataFrame:
    """Сравнения групп одного запуска: бутстреп по пациентам или кластерный DeLong."""
    rows = []
    level = report.ci.level
    seed = result.run.run.training_seed
    for item in section.items:
        ga, gb = select_group(result.run.outputs, report.groups[item.a]), select_group(result.run.outputs, report.groups[item.b])
        a, b = ga.arrays(), gb.arrays()
        paired = item.test in ("bootstrap_paired", "delong_paired")
        row: dict[str, Any] = {
            "a": item.a, "b": item.b, "metric": item.metric, "test": item.test,
            "value_a": metric_value(item.metric, *a[:2], result.threshold.logit),
            "value_b": metric_value(item.metric, *b[:2], result.threshold.logit),
            "patients_a": ga.patients, "images_a": ga.images, "patients_b": gb.patients, "images_b": gb.images,
        }
        if paired:
            # Парный тест: одни и те же снимки в двух условиях; порядок строк выравнивается по снимку.
            key = ["patient_id", "study_id", "image_id"]
            if not _same_images(ga.rows, gb.rows):
                rows.append({**row, "difference": None, "low": None, "high": None, "p_value": None,
                             "message": "парный тест, а снимки в группах разные: сравнение не выполнено"})
                continue
            ra, rb = ga.rows.sort_values(key), gb.rows.sort_values(key)
            a = (ra["label"].to_numpy(int), ra["logit"].to_numpy(float), ra["patient_id"].to_numpy("int64"))
            b = (rb["label"].to_numpy(int), rb["logit"].to_numpy(float), rb["patient_id"].to_numpy("int64"))
        if item.test.startswith("delong"):
            test = delong_difference(a, b, paired, level)
        else:
            test = bootstrap_difference(a, b, _metric_fn(item.metric, result.threshold), paired,
                                        report.ci.n_resamples, level, seed)
        rows.append({**row, "difference": test.difference, "low": test.low, "high": test.high,
                     "p_value": test.p_value, "message": test.message})
    table = pd.DataFrame(rows)
    if len(table):
        table["p_corrected"] = correct(list(table["p_value"]), section.correction)
        table["correction"] = section.correction
    return table


def compute_run(run: ReportRun, report: PngBinaryClassificationReportConfig, single_run_tests: bool) -> RunResult:
    result = RunResult(run=run, threshold=run_threshold(report, run))
    if result.threshold.message:
        result.messages.append(f"порог: {result.threshold.message}")
    for section in report.sections:
        if isinstance(section, OverallSection):
            result.tables["overall"] = compute_overall(result, report, section)
        elif isinstance(section, SubgroupsSection):
            result.tables["subgroups"] = compute_subgroups(result, report, section)
            result.tables["subgroups_missing"] = subgroups_missing(result, report, section)
        elif isinstance(section, ComparisonsSection) and single_run_tests:
            result.tables["comparisons"] = compute_single_run_comparisons(result, report, section)
        elif isinstance(section, ComparisonsSection):
            _item_values(result, report, section)
    return result


def _item_values(result: RunResult, report, section: ComparisonsSection) -> None:
    """Значения метрик групп сравнений в запуске (для тестов по запускам)."""
    for item in section.items:
        for tag in (item.a, item.b):
            group = report.groups[tag]
            if not _belongs(result.run, group):
                continue
            selected = select_group(result.run.outputs, group)
            labels, logits, _ = selected.arrays()
            result.group_sizes[tag] = (selected.patients, selected.images)
            result.values[(tag, item.metric)] = metric_value(item.metric, labels, logits, result.threshold.logit)


# ---------------------------------------------------------------------------
# Сводка по запускам


def summarize(values: list[float | None]) -> dict[str, Any]:
    defined = [v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    if not defined:
        return {"runs_defined": 0, "mean": None, "sd": None, "min": None, "max": None}
    array = np.array(defined, dtype=float)
    return {
        "runs_defined": len(defined),
        "mean": float(array.mean()),
        "sd": float(array.std(ddof=1)) if len(array) > 1 else None,
        "min": float(array.min()),
        "max": float(array.max()),
    }


def summary_table(results: list[RunResult], table: str, keys: list[str]) -> pd.DataFrame:
    """Строка на (ключи, метрика): среднее ± SD, минимум, максимум по запускам (формального CI по сидам нет)."""
    frames = [r.tables[table] for r in results if table in r.tables and len(r.tables[table])]
    if not frames:
        return pd.DataFrame()
    joined = pd.concat(frames, ignore_index=True)
    rows = []
    for key, part in joined.groupby(keys + ["metric"], sort=False):
        rows.append({**dict(zip(keys + ["metric"], key)), **summarize(list(part["value"]))})
    return pd.DataFrame(rows)


def experiment_comparisons(results: list[RunResult], report, section: ComparisonsSection, kind: str) -> pd.DataFrame:
    """Сравнения по запускам: парные в отчёте ``experiment``, непарные в ``comparison``."""
    rows = []
    for item in section.items:
        if kind == "experiment":
            pairs = [(r.values.get((item.a, item.metric)), r.values.get((item.b, item.metric))) for r in results]
            defined = [(x, y) for x, y in pairs if x is not None and y is not None]
            a_values = [x for x, _ in defined]
            b_values = [y for _, y in defined]
            test = paired_runs_test(a_values, b_values, item.test, section.effect_size)
            differences = [x - y for x, y in defined]
        else:
            exp_a, exp_b = report.groups[item.a].experiment, report.groups[item.b].experiment
            a_values = [r.values[(item.a, item.metric)] for r in results
                        if r.run.experiment == exp_a and r.values.get((item.a, item.metric)) is not None]
            b_values = [r.values[(item.b, item.metric)] for r in results
                        if r.run.experiment == exp_b and r.values.get((item.b, item.metric)) is not None]
            test = unpaired_runs_test(a_values, b_values, item.test, section.effect_size)
            differences = []
        summary_a, summary_b = summarize(a_values), summarize(b_values)
        diff = summarize(differences) if differences else {"mean": None, "sd": None, "min": None, "max": None}
        if kind != "experiment" and a_values and b_values:
            diff = {"mean": float(np.mean(a_values) - np.mean(b_values)), "sd": None, "min": None, "max": None}
        sizes_a = [r.group_sizes.get(item.a) for r in results if r.group_sizes.get(item.a)]
        sizes_b = [r.group_sizes.get(item.b) for r in results if r.group_sizes.get(item.b)]
        rows.append({
            "a": item.a, "b": item.b, "metric": item.metric, "test": item.test,
            "runs_a": len(a_values), "runs_b": len(b_values),
            "mean_a": summary_a["mean"], "mean_b": summary_b["mean"],
            "difference_mean": diff["mean"], "difference_sd": diff["sd"],
            "difference_min": diff["min"], "difference_max": diff["max"],
            "statistic": test.statistic, "p_value": test.p_value,
            "effect_size": section.effect_size, "effect": test.effect_size,
            "patients_a": "; ".join(str(s[0]) for s in sizes_a), "images_a": "; ".join(str(s[1]) for s in sizes_a),
            "patients_b": "; ".join(str(s[0]) for s in sizes_b), "images_b": "; ".join(str(s[1]) for s in sizes_b),
            "message": test.message,
        })
    table = pd.DataFrame(rows)
    if len(table):
        table["p_corrected"] = correct(list(table["p_value"]), section.correction)
        table["correction"] = section.correction
    return table
