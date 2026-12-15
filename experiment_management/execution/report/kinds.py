"""Виды отчёта, построители разделов и шаг отчёта (правила 2, 11, 15, 21, 23).

Вид отчёта решает, где строится отчёт: ``single_run`` — шагом в каждом запуске
(и по ссылке — по одному на запуск готового эксперимента), ``experiment`` и
``comparison`` — менеджером после запусков. Отчёт ``experiment`` при каждом
вызове пишет PDF по каждому готовому запуску (паспорт и общие метрики) и, когда
готовы все запуски, сводный отчёт; старые файлы отчёта заменяются, таблицы
выходов не трогаются. В отчёт пишутся время построения и хеши таблиц выходов.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from experiment_management.config import ExperimentConfig, ReportPaths, ResolvedPaths, RunConfig
from experiment_management.config.blocks import PngBinaryClassificationReportConfig
from experiment_management.config.machine_checks import dataset_seed_folders, read_saved_runs, run_finished

from ..base import ReportStep, RunContext
from ..registry import report_kinds, report_steps, section_builders
from ..run_folder import now
from .compute import (
    RunResult,
    compute_run,
    experiment_comparisons,
    missing_lines,
    summary_table,
)
from .data import UNTRAINED_MARK, ReportRun, attach_demographics, load_run, select_group
from .render import (
    Document,
    confusion_plot,
    fmt,
    forest_plot,
    logit_histogram,
    pr_plot,
    roc_plot,
)

REPORT_PDF = "report.pdf"
RUNS_FOLDER = "runs"
TABLES_FOLDER = "tables"
FIGURES_FOLDER = "figures"


@dataclass(frozen=True)
class ReportSettings:
    report: PngBinaryClassificationReportConfig
    kind: str
    name: str
    description: str
    built: str
    database_file: Path | None  # только для справки: демография берётся из файлов выборок (todo 21)


# ---------------------------------------------------------------------------
# Построители разделов (имена совпадают с реестром разделов конфига)


class SectionBuilder:
    def __init__(self, section: Any, settings: ReportSettings) -> None:
        self.section = section
        self.settings = settings

    def run(self, doc: Document, result: RunResult) -> None:
        """Раздел в отчёте по одному запуску."""

    def runs(self, doc: Document, results: list[RunResult], tables: dict[str, pd.DataFrame]) -> None:
        """Раздел в отчёте по запускам; таблицы раздела кладутся в ``tables``."""


@section_builders.register("passport")
class PassportBuilder(SectionBuilder):
    """Паспорт ставится в конец отчёта; содержимое — из сохранённых файлов запусков."""

    def run(self, doc: Document, result: RunResult) -> None:
        self._passport(doc, [result])

    def runs(self, doc: Document, results: list[RunResult], tables: dict[str, pd.DataFrame]) -> None:
        self._passport(doc, results)
        tables["passport_runs"] = pd.DataFrame([_run_line(r) for r in results])
        tables["passport_demographics"] = _demographics_table(results[0].run)

    def _passport(self, doc: Document, results: list[RunResult]) -> None:
        settings = self.settings
        doc.text("Паспорт", "h1")
        if any(r.run.untrained for r in results):
            doc.text(UNTRAINED_MARK, "mark")
        doc.text(f"Эксперимент: {settings.name}. Вид отчёта: {settings.kind}. Отчёт построен: {settings.built}.")
        first = results[0].run
        doc.text("Запуски: порог, сиды, код, хеши таблиц выходов", "h2")
        doc.table(pd.DataFrame([_run_line(r) for r in results]))
        doc.text("Выборки", "h2")
        doc.table(_datasets_table(results))
        doc.text("Модель и обучение", "h2")
        for line in _model_lines(first):
            doc.text(line)
        doc.text("Гармонизация", "h2")
        harmonization = first.run.harmonization
        doc.text("нет блока гармонизации" if harmonization is None else yaml.safe_dump(harmonization.to_dict(), allow_unicode=True))
        doc.text("Порог", "h2")
        threshold = settings.report.threshold
        doc.text(f"правило {threshold.rule}; выбран на группе {fmt(threshold.chosen_on)}; значение по запускам — в таблице запусков")
        doc.text("Демография и база данных", "h2")
        doc.text("Пол и возраст — из файла демографии версии каждой выборки (demographics.csv), не из базы; "
                 "sha256 — записанный в provenance.yaml первого запуска и фактический.")
        doc.table(_demographics_table(first))
        doc.text("Пути на машине (paths.yaml первого запуска)", "h2")
        doc.text(yaml.safe_dump(first.paths, allow_unicode=True, sort_keys=False))
        doc.text("Окружение (provenance.yaml первого запуска)", "h2")
        doc.text(yaml.safe_dump(
            {key: first.provenance.get(key) for key in ("environment", "resources", "determinism", "machine")},
            allow_unicode=True, sort_keys=False,
        ))


def _demographics_table(run: ReportRun) -> pd.DataFrame:
    """Файл демографии каждой выборки запуска; хеш базы — справочно (или «нет»)."""
    database = (run.provenance.get("inputs") or {}).get("database_file")
    rows = [
        {
            "выборка": name,
            "файл демографии": str(item["path"]),
            "sha256 в provenance.yaml": item["recorded"],
            "sha256 фактический": item["sha256"],
            "sha256 базы (справочно)": database or "нет",
        }
        for name, item in sorted(run.demographics.items())
    ]
    return pd.DataFrame(rows, columns=["выборка", "файл демографии", "sha256 в provenance.yaml",
                                       "sha256 фактический", "sha256 базы (справочно)"])


def _run_line(result: RunResult) -> dict[str, Any]:
    run = result.run
    code = run.provenance.get("code", {})
    training = run.status.get("steps", {}).get("training", {}).get("details", {}) if run.status else {}
    return {
        "эксперимент": run.experiment or run.run.experiment_name,
        "запуск": run.run_id,
        "сиды разбиения": ", ".join(f"{k}={v}" for k, v in sorted(run.run.dataset_seeds.items())),
        "сид обучения": run.run.training_seed,
        "порог (logit)": result.threshold.logit,
        "порог (вероятность)": result.threshold.probability,
        "сообщение о пороге": result.threshold.message,
        "лучшая эпоха": training.get("best_epoch"),
        "коммит": code.get("commit"),
        "незакоммиченные правки": code.get("uncommitted_changes"),
        "начат": run.provenance.get("started"),
        "sha256 outputs.csv": run.outputs_sha256,
        "модель обучалась": "нет" if run.untrained else "да",
    }


def _datasets_table(results: list[RunResult]) -> pd.DataFrame:
    rows = []
    for result in results:
        run = result.run
        if run.run.data is None:
            continue
        certificates = run.provenance.get("inputs", {}).get("certificates", {})
        folders = run.paths.get("dataset_folders", {})
        for name, ref in run.run.data.catalog_datasets().items():
            folder = Path(folders.get(name, "."))
            documents = sorted(p.name for p in folder.parent.glob("*.pdf")) if folder.parent.is_dir() else []
            rows.append({
                "запуск": run.run_id, "выборка": name, "в каталоге": ref.dataset, "задача": ref.task,
                "версия": ref.dataset_version, "сид": run.run.dataset_seeds[name],
                "формат": run.run.data.to_dict().get("image_format"),
                "sha256 сертификата": certificates.get(name), "папка": str(folder),
                "паспорт и популяция": ", ".join(documents) or "не найдены",
            })
    return pd.DataFrame(rows)


def _model_lines(run: ReportRun) -> list[str]:
    lines = []
    training = run.run.training
    performance = run.run.performance
    model_ref = None if performance is None else performance.model_ref()
    if training is not None:
        lines.append(f"вариант блока обучения: {training.block_name}")
        if run.untrained:
            lines.append(UNTRAINED_MARK)
        lines.append(yaml.safe_dump(training.to_dict(), allow_unicode=True, sort_keys=False))
        try:
            from ..models import build_model

            model = build_model(training.model)
            trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
            lines.append(f"число обучаемых параметров: {trainable}")
        except Exception as error:  # noqa: BLE001  паспорт не падает из-за модели
            lines.append(f"число обучаемых параметров не посчитано: {error}")
        lines.append(f"сид обучения: {run.run.training_seed}")
    elif model_ref is not None:
        lines.append(f"модель взята готовой: {model_ref.kind} {model_ref.name}")
        model_file = run.paths.get("model_file")
        lines.append(f"файл модели: {model_file}; sha256 {run.provenance.get('inputs', {}).get('model_file')}")
    return lines


def _curves(results: list[RunResult], tag: str, report) -> list[tuple[str, Any, Any]]:
    curves = []
    for r in results:
        group = report.groups[tag]
        if group.experiment is not None and group.experiment != r.run.experiment:
            continue
        labels, logits, _ = select_group(r.run.outputs, group).arrays()
        name = r.run.run_id if len(results) > 1 else tag
        curves.append((name, labels, logits))
    return curves


@section_builders.register("overall")
class OverallBuilder(SectionBuilder):
    COLUMNS = ["group", "metric", "value", "low", "high", "patients", "images", "excluded_patients",
               "excluded_images", "patient_check", "prevalence", "tp", "fp", "tn", "fn", "message"]

    def run(self, doc: Document, result: RunResult) -> None:
        doc.text("Общая производительность", "h1")
        table = result.tables.get("overall", pd.DataFrame())
        doc.table(table, self.COLUMNS)
        self._plots(doc, [result], single=True)

    def runs(self, doc: Document, results: list[RunResult], tables: dict[str, pd.DataFrame]) -> None:
        doc.text("Общая производительность по запускам", "h1")
        per_run = pd.concat([r.tables["overall"] for r in results if "overall" in r.tables], ignore_index=True)
        tables["overall_runs"] = per_run
        doc.text("Строка на каждый запуск: метрика и её доверительный интервал (бутстреп по пациентам)", "h2")
        doc.table(per_run, ["run"] + self.COLUMNS)
        summary = summary_table(results, "overall", ["group"])
        tables["overall_summary"] = summary
        doc.text("Сводка по запускам: среднее ± SD, минимум, максимум (формальный интервал по сидам не считается)", "h2")
        doc.table(summary)
        self._plots(doc, results, single=False)

    def _plots(self, doc: Document, results: list[RunResult], single: bool) -> None:
        report = self.settings.report
        for tag in self.section.groups:
            curves = _curves(results, tag, report)
            if not curves:
                continue
            stem = f"{'run_' + results[0].run.run_id if single else 'all'}_{tag}"
            for plot in self.section.plots:
                if plot == "roc":
                    path, message = roc_plot(curves, doc.figures / f"{stem}_roc.png")
                elif plot == "pr_curve":
                    path, message = pr_plot(curves, doc.figures / f"{stem}_pr.png")
                elif plot == "confusion_matrix":
                    path, message = self._confusion(doc, results, tag, stem)
                elif plot == "logit_histogram":
                    name, labels, logits = curves[0] if single else (
                        "все запуски", _concat([c[1] for c in curves]), _concat([c[2] for c in curves]))
                    threshold = results[0].threshold.logit if single else None
                    path, message = logit_histogram(labels, logits, threshold, f"{tag}: logit ({name})",
                                                    doc.figures / f"{stem}_logits.png")
                else:
                    continue
                if message:
                    doc.message(f"{tag}, {plot}: {message}")
                doc.image(path, 9)

    def _confusion(self, doc: Document, results: list[RunResult], tag: str, stem: str):
        table = pd.concat([r.tables["overall"] for r in results if "overall" in r.tables], ignore_index=True)
        rows = table[table["group"] == tag].drop_duplicates("run")
        if rows[["tp", "fp", "tn", "fn"]].isna().any().any() or not len(rows):
            return None, "матрица ошибок не построена: порог не выбран"
        if len(results) > 1:
            doc.text(f"{tag}: счётчики TP, FP, TN, FN по запускам", "h2")
            doc.table(rows[["run", "tp", "fp", "tn", "fn"]])
            return None, None
        row = rows.iloc[0]
        return confusion_plot(int(row.tp), int(row.fp), int(row.tn), int(row.fn), tag, doc.figures / f"{stem}_cm.png"), None


def _concat(arrays):
    import numpy as np

    return np.concatenate(arrays) if arrays else np.array([])


@section_builders.register("subgroups")
class SubgroupsBuilder(SectionBuilder):
    COLUMNS = ["group", "grouping", "subgroup", "metric", "value", "low", "high", "patients", "images",
               "patients_negative", "patients_positive", "message"]

    def run(self, doc: Document, result: RunResult) -> None:
        doc.text("Подгруппы", "h1")
        table = result.tables.get("subgroups", pd.DataFrame())
        doc.table(table, self.COLUMNS)
        for line in missing_lines(result.tables.get("subgroups_missing")):
            doc.text(line)
        if "forest" in self.section.plots and len(table):
            for metric in self.section.metrics:
                part = table[table["metric"] == metric].assign(label=lambda t: t["group"] + " " + t["subgroup"])
                path, message = forest_plot(part, "value", "low", "high", "label", metric,
                                            doc.figures / f"run_{result.run.run_id}_forest_{metric}.png")
                if message:
                    doc.message(f"{metric}: {message}")
                doc.image(path, 10)

    def runs(self, doc: Document, results: list[RunResult], tables: dict[str, pd.DataFrame]) -> None:
        doc.text("Подгруппы по запускам", "h1")
        per_run = pd.concat([r.tables["subgroups"] for r in results if "subgroups" in r.tables], ignore_index=True)
        tables["subgroups_runs"] = per_run
        summary = summary_table(results, "subgroups", ["group", "grouping", "subgroup"])
        tables["subgroups_summary"] = summary
        missing = pd.concat([r.tables["subgroups_missing"] for r in results if "subgroups_missing" in r.tables],
                            ignore_index=True)
        tables["subgroups_missing"] = missing
        if len(per_run):
            sizes = per_run.groupby(["group", "grouping", "subgroup"], sort=False)[["patients", "images"]].agg(["min", "max"])
            sizes.columns = [f"{a}_{b}" for a, b in sizes.columns]
            summary = summary.merge(sizes.reset_index(), on=["group", "grouping", "subgroup"], how="left")
            notes = per_run.dropna(subset=["message"]).groupby(["group", "subgroup", "metric"])["message"].first()
            for (group, subgroup, metric), message in notes.items():
                doc.message(f"{group} {subgroup} {metric}: {message}")
        doc.table(summary)
        for line in missing_lines(missing):
            doc.text(line)
        if "forest" in self.section.plots and len(summary):
            for metric in self.section.metrics:
                part = summary[summary["metric"] == metric].assign(
                    label=lambda t: t["group"] + " " + t["subgroup"], low=lambda t: t["min"], high=lambda t: t["max"])
                path, message = forest_plot(part, "mean", "low", "high", "label", f"{metric}: среднее, мин–макс",
                                            doc.figures / f"all_forest_{metric}.png")
                if message:
                    doc.message(f"{metric}: {message}")
                doc.image(path, 10)


@section_builders.register("comparisons")
class ComparisonsBuilder(SectionBuilder):
    def run(self, doc: Document, result: RunResult) -> None:
        doc.text("Сравнения групп", "h1")
        table = result.tables.get("comparisons")
        if table is None:
            doc.message("сравнения групп считаются по запускам: см. сводный отчёт")
            return
        doc.table(table)

    def runs(self, doc: Document, results: list[RunResult], tables: dict[str, pd.DataFrame]) -> None:
        doc.text("Сравнения групп по запускам", "h1")
        table = experiment_comparisons(results, self.settings.report, self.section, self.settings.kind)
        tables["comparisons"] = table
        doc.table(table)
        for _, row in table.iterrows():
            if row.get("message"):
                doc.message(f"{row['a']} против {row['b']}: {row['message']}")


# ---------------------------------------------------------------------------
# Сборка документа


def _start(doc: Document, settings: ReportSettings, results: list[RunResult], subtitle: str) -> None:
    doc.text(settings.name, "title")
    doc.text(settings.description)
    doc.text(subtitle)
    if any(r.run.untrained for r in results):
        doc.text(UNTRAINED_MARK, "mark")
    for result in results:
        for message in result.messages:
            doc.message(f"{result.run.run_id}: {message}")


def _ordered(settings: ReportSettings, only: tuple[str, ...] | None = None):
    sections = [s for s in settings.report.sections if only is None or s.name in only]
    # Паспорт со всеми техническими сведениями ставится в конец.
    return [s for s in sections if s.name != "passport"] + [s for s in sections if s.name == "passport"]


def write_run_report(result: RunResult, settings: ReportSettings, pdf: Path, only: tuple[str, ...] | None) -> None:
    doc = Document(pdf, pdf.parent / FIGURES_FOLDER)
    _start(doc, settings, [result], f"Отчёт по запуску {result.run.run_id}")
    for section in _ordered(settings, only):
        section_builders.get(section.name)(section, settings).run(doc, result)
    doc.save()
    tables = pdf.parent / TABLES_FOLDER
    tables.mkdir(parents=True, exist_ok=True)
    for name, table in result.tables.items():
        table.to_csv(tables / f"{result.run.run_id}_{name}.csv", index=False)


def write_runs_report(results: list[RunResult], settings: ReportSettings, folder: Path) -> None:
    doc = Document(folder / REPORT_PDF, folder / FIGURES_FOLDER)
    _start(doc, settings, results, f"Отчёт по {len(results)} запускам")
    tables: dict[str, pd.DataFrame] = {}
    for section in _ordered(settings):
        section_builders.get(section.name)(section, settings).runs(doc, results, tables)
    doc.save()
    (folder / TABLES_FOLDER).mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(folder / TABLES_FOLDER / f"{name}.csv", index=False)


# ---------------------------------------------------------------------------
# Виды отчёта


class ReportKind:
    SCOPE = ""

    def __init__(self, report: PngBinaryClassificationReportConfig) -> None:
        self.report = report

    def _settings(self, name: str, description: str, database_file: Path) -> ReportSettings:
        return ReportSettings(self.report, self.report.type, name, description, now(), database_file)

    def _runs(self, config: ExperimentConfig, report_paths: ReportPaths,
              finished: list[tuple[RunConfig, ResolvedPaths]]) -> list[ReportRun]:
        experiments = self.report.referenced_experiments()
        if experiments is None:
            runs = [load_run(paths.run_folder) for _, paths in finished]
        else:
            runs = []
            for key in experiments:
                saved, _ = read_saved_runs(report_paths.experiment_folders[key])
                runs += [load_run(item.folder, experiment=key) for item in saved if run_finished(item.folder) is None]
        # Папки сидов — от корня выборок этой машины и сохранённого конфига запуска (не paths.yaml).
        attach_demographics(runs, lambda run: dataset_seed_folders(run.run, report_paths.datasets_root))
        return runs


@report_kinds.register("single_run")
class SingleRunKind(ReportKind):
    """Отчёт по одному запуску: шаг запуска; по ссылке — по одному на запуск готового эксперимента."""

    SCOPE = "run"

    def build_run(self, run: ReportRun, folder: Path, name: str, description: str, database_file: Path) -> None:
        settings = self._settings(name, description, database_file)
        result = compute_run(run, self.report, single_run_tests=True)
        write_run_report(result, settings, folder / REPORT_PDF, None)

    def build_outside_run(self, *, config, report_paths, finished, all_finished) -> str | None:
        for run in self._runs(config, report_paths, finished):
            self.build_run(run, report_paths.report_folder / run.run_id / "report", config.name,
                           config.description, report_paths.database_file)
        return None


@report_kinds.register("experiment")
class ExperimentKind(ReportKind):
    """Отчёт по всем запускам эксперимента; PDF по каждому готовому запуску при каждом вызове."""

    SCOPE = "experiment"

    def build_outside_run(self, *, config, report_paths, finished, all_finished) -> str | None:
        settings = self._settings(config.name, config.description, report_paths.database_file)
        runs = self._runs(config, report_paths, finished)
        results = [compute_run(run, self.report, single_run_tests=False) for run in runs]
        for result in results:
            write_run_report(result, settings, report_paths.report_folder / RUNS_FOLDER / f"{result.run.run_id}.pdf",
                             ("passport", "overall"))
        if not all_finished:
            return f"сводный отчёт не построен: готовы {len(results)} запусков, не все"
        if not results:
            return "сводный отчёт не построен: готовых запусков нет"
        write_runs_report(results, settings, report_paths.report_folder)
        return None


@report_kinds.register("comparison")
class ComparisonKind(ReportKind):
    """Сравнение экспериментов по ссылке; сравнения непарные по запускам."""

    SCOPE = "experiment"

    def build_outside_run(self, *, config, report_paths, finished, all_finished) -> str | None:
        settings = self._settings(config.name, config.description, report_paths.database_file)
        results = [compute_run(run, self.report, single_run_tests=False)
                   for run in self._runs(config, report_paths, finished)]
        if not results:
            return "сравнение не построено: готовых запусков нет"
        write_runs_report(results, settings, report_paths.report_folder)
        return None


@report_steps.register("png_binary_classification")
class PngBinaryClassificationReportStep(ReportStep):
    """Шаг отчёта в запуске — только у вида с ``scope`` ``run`` (правила 11, 15)."""

    config: PngBinaryClassificationReportConfig

    def output_files(self, paths: ResolvedPaths) -> dict[str, Path]:
        return {"report": paths.report_folder / REPORT_PDF}

    def run(self, ctx: RunContext) -> None:
        kind = report_kinds.get(self.config.type)(self.config)
        if kind.SCOPE != "run":
            raise RuntimeError(f"вид отчёта {self.config.type} не строится в запуске")
        run = load_run(ctx.paths.run_folder)
        attach_demographics([run], lambda _: ctx.paths.dataset_folders)
        kind.build_run(run, ctx.paths.report_folder, ctx.run.experiment_name, ctx.run.description,
                       ctx.paths.database_file)
        return None
