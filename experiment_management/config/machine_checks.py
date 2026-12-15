"""Склейка путей и проверки на машине 1–5 (дефект 2.12, ``config_summary.md``).

Склейка: ``resolve_run_paths`` (``RunConfig.resolve_paths``) и
``resolve_report_paths`` (``ExperimentConfig.resolve_report_paths``) вычисляют все
пути по ``MachineFolders`` и именам из конфига; шаги сами пути не собирают.

Проверки на машине выполняются для всех запусков до начала первого:
1 — выборки и сиды (через ``DatasetCatalog``; формат изображений не сверяется,
решено 2026-12-08); 2 — файл предобученных весов; 3 — модель по ссылке; 4 — файл
демографии каждой выборки, если есть блок отчёта (todo 21; файл базы больше не
обязателен); 5 — эксперименты отчёта по ссылке. Нарушения собираются все и
выдаются одной ``MachineCheckError``.

Модуль читает диск (сохранённые конфиги других экспериментов, сертификаты
выборок, файлы демографии); ``utils`` импортируется только внутри функций
проверок, поэтому чтение конфига по-прежнему не загружает ``utils`` и torch.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from .allowed_values import PARTS
from .blocks.refs import GroupRef, parts_by_data
from .errors import ConfigError, Violation
from .machine import (
    CONFIG_FILE,
    LOGS_FOLDER,
    MODEL_FILE,
    MODEL_FOLDER,
    OUTPUTS_FILE,
    OUTPUTS_FOLDER,
    PATIENTS_FILE,
    REPORT_FOLDER,
    STATE_DONE,
    STATUS_FILE,
    MachineFolders,
    ReportPaths,
    ResolvedPaths,
    seed_folder_name,
)

if TYPE_CHECKING:
    from .experiment_config import ExperimentConfig, RunConfig


def machine_check(number: int) -> str:
    """Подпись проверки на машине из дизайна."""
    return f"проверка на машине {number}"


class MachineCheckError(ConfigError):
    """Проверки на машине не пройдены; ``violations`` содержит все нарушения."""

    def __init__(self, violations: Iterable[Violation], subject: str) -> None:
        self.violations = tuple(violations)
        self.source = subject
        lines = [f"проверки на машине не пройдены ({subject}), нарушений: {len(self.violations)}"]
        lines += [f"  - {violation}" for violation in self.violations]
        Exception.__init__(self, "\n".join(lines))


def run_folder_name(dataset_seeds: dict[str, int], training_seed: int) -> str:
    """Имя папки запуска: ``dataset_<имя>-<сид>_…_training_<сид>`` (решено 2026-12-03)."""
    datasets = "_".join(f"{name}-{str(dataset_seeds[name]).zfill(3)}" for name in sorted(dataset_seeds))
    return f"dataset_{datasets}_training_{str(training_seed).zfill(3)}"


# ---------------------------------------------------------------------------
# Сохранённые запуски других экспериментов


@dataclass(frozen=True)
class SavedRun:
    """Папка запуска эксперимента и прочитанный из неё ``config.yaml``."""

    folder: Path
    config: ExperimentConfig
    run: RunConfig


def read_saved_runs(experiment_folder: Path) -> tuple[list[SavedRun], list[str]]:
    """Все папки запусков эксперимента (с ``config.yaml``) и тексты ошибок чтения."""
    from .parser import ConfigParser

    runs: list[SavedRun] = []
    errors: list[str] = []
    if not experiment_folder.is_dir():
        return runs, errors
    for folder in sorted(path for path in experiment_folder.iterdir() if path.is_dir()):
        config_file = folder / CONFIG_FILE
        if not config_file.is_file():
            continue
        try:
            config = ConfigParser().parse(config_file)
            expanded = config.expand_runs()
        except ConfigError as error:
            errors.append(f"сохранённый конфиг {config_file} не прочитан: {error}")
            continue
        if len(expanded) != 1:
            errors.append(f"сохранённый конфиг {config_file} описывает {len(expanded)} запусков вместо одного")
            continue
        runs.append(SavedRun(folder=folder, config=config, run=expanded[0]))
    return runs, errors


def _sources(config: Any) -> dict[str, Any]:
    return {} if config.data is None else dict(config.data.dataset_sources())


def _source_run_folder(run: RunConfig, results_root: Path, experiment: str) -> Path:
    """Ожидаемая папка запуска эксперимента-источника: короткие имена источника, сиды текущего запуска."""
    saved, _ = read_saved_runs(results_root / experiment)
    names = set(_sources(saved[0].config)) if saved else set(run.dataset_seeds)
    seeds = {name: seed for name, seed in run.dataset_seeds.items() if name in names}
    return results_root / experiment / run_folder_name(seeds, run.training_seed)


def _match_source_run(run: RunConfig, saved: list[SavedRun]) -> tuple[SavedRun | None, list[str]]:
    """Запуск источника с теми же выборками и сидами, что у текущего запуска (G-9)."""
    current = _sources(run)
    problems: list[str] = []
    for item in saved:
        mismatch = []
        for name, source in _sources(item.config).items():
            if name not in current:
                mismatch.append(f"выборки {name} эксперимента-источника нет в текущем эксперименте")
            elif current[name] != source:
                mismatch.append(
                    f"выборка {name} эксперимента-источника — {_describe_source(source)}, "
                    f"в текущем — {_describe_source(current[name])}"
                )
        if mismatch:
            # Набор выборок одинаков у всех запусков источника: достаточно одного сообщения.
            return None, mismatch
        same_seeds = all(run.dataset_seeds[name] == seed for name, seed in item.run.dataset_seeds.items())
        if same_seeds and item.run.training_seed == run.training_seed:
            return item, []
    return None, problems


def _describe_source(source: Any) -> str:
    if isinstance(source, tuple) and len(source) == 3:
        return f"{source[0]}, задача {source[1]}, версия {source[2]}"
    return str(source)


@dataclass(frozen=True)
class TrainingOrigin:
    """Где обучалась модель эксперимента: ``train`` (части обучения), внешняя модель или ошибка."""

    experiment: str
    train: dict[str, set[str]] | None
    external: bool
    error: str | None


def training_origin(results_root: Path, experiment: str) -> TrainingOrigin:
    """Эксперимент, где модель обучалась, с учётом цепочки ссылок (проверки на машине 3 и 5)."""
    seen: list[str] = []
    name = experiment
    while True:
        if name in seen:
            return TrainingOrigin(name, None, False, f"цикл ссылок на модель: {' → '.join(seen + [name])}")
        seen.append(name)
        saved, errors = read_saved_runs(results_root / name)
        if not saved:
            reason = "; ".join(errors) if errors else f"нет сохранённых запусков в {results_root / name}"
            return TrainingOrigin(name, None, False, f"конфиг эксперимента {name} не найден: {reason}")
        config = saved[0].config
        if config.training is not None:
            return TrainingOrigin(name, parts_by_data(config.training.train_selections()), False, None)
        model = None if config.performance is None else config.performance.model_ref()
        if model is None:
            return TrainingOrigin(name, None, False, f"в эксперименте {name} нет модели")
        if model.kind == "external":
            return TrainingOrigin(name, None, True, None)
        name = model.name


def _threshold_violation(origin: TrainingOrigin, group: GroupRef, threshold_rule: str) -> str | None:
    """Межблочная проверка 11 по сохранённому конфигу эксперимента, где обучалась модель (X-1)."""
    if origin.error is not None:
        return origin.error
    if origin.external:
        if threshold_rule != "fixed":
            return (
                f"модель эксперимента {origin.experiment} внешняя: допустим только threshold.rule: fixed"
            )
        return None
    if threshold_rule != "youden":
        return None
    train = origin.train or {}
    if group.data not in train:
        return (
            f"порог выбирается на выборке {group.data}, которой нет в train_on эксперимента "
            f"{origin.experiment}, где модель обучалась"
        )
    overlap = sorted(set(group.parts) & train[group.data])
    if overlap:
        return (
            f"часть {', '.join(overlap)} выборки {group.data} входит в train_on эксперимента "
            f"{origin.experiment}: порог выбирался бы на данных обучения"
        )
    return None


# ---------------------------------------------------------------------------
# Склейка путей


def dataset_seed_folders(run: RunConfig, datasets_root: Path) -> dict[str, Path]:
    """Папки сидов выборок запуска: ``datasets_root/<task>/<dataset_version>/seed_<N>`` по короткому имени.

    Для отчёта вне запуска ``run`` — сохранённый конфиг запуска, ``datasets_root`` —
    корень выборок машины, где строится отчёт (а не ``paths.yaml`` запуска).
    """
    if run.data is None:
        return {}
    return {
        name: datasets_root / ref.task / ref.dataset_version / seed_folder_name(run.dataset_seeds[name])
        for name, ref in run.data.catalog_datasets().items()
    }


def resolve_run_paths(run: RunConfig, machine: MachineFolders) -> ResolvedPaths:
    run_folder = machine.results_root / run.experiment_name / run.run_id()
    dataset_folders = dataset_seed_folders(run, machine.datasets_root)

    trained_model_file = patients_file = logs_folder = model_file = weights_file = None
    if run.training is not None:
        model_folder = run_folder / MODEL_FOLDER
        trained_model_file = model_folder / MODEL_FILE
        patients_file = model_folder / PATIENTS_FILE
        logs_folder = run_folder / LOGS_FOLDER
        # Файл весов при weights: imagenet: правило имени файла не решено (todo 6),
        # путь не строится, проверка на машине 2 сообщает об этом.
    model = None if run.performance is None else run.performance.model_ref()
    if model is not None and model.kind == "experiment":
        source = _source_run_folder(run, machine.results_root, model.name)
        model_file = source / MODEL_FOLDER / MODEL_FILE
        patients_file = source / MODEL_FOLDER / PATIENTS_FILE
    elif model is not None and model.kind == "external" and machine.pretrained_root is not None:
        model_file = machine.pretrained_root / model.name

    report_folder = None
    if run.report is not None and run.report.report_scope() == "run" and run.report.referenced_experiments() is None:
        report_folder = run_folder / REPORT_FOLDER

    return ResolvedPaths(
        run_folder=run_folder,
        dataset_folders=dataset_folders,
        database_file=machine.database_file if run.report is not None else None,
        weights_file=weights_file,
        trained_model_file=trained_model_file,
        model_file=model_file,
        patients_file=patients_file,
        outputs_file=None if run.performance is None else run_folder / OUTPUTS_FOLDER / OUTPUTS_FILE,
        logs_folder=logs_folder,
        report_folder=report_folder,
    )


def resolve_report_paths(config: ExperimentConfig, machine: MachineFolders) -> ReportPaths | None:
    """Пути отчёта вне запуска; ``None``, если такого отчёта нет (нет отчёта или ``single_run`` по своим запускам)."""
    report = config.report
    if report is None:
        return None
    experiments = report.referenced_experiments()
    own_folder = machine.results_root / config.name
    if experiments is not None:
        # Отчёт по ссылке пишет только в свою папку; single_run — по папке на запуск внутри неё.
        folder = own_folder if report.report_scope() == "run" else own_folder / REPORT_FOLDER
        return ReportPaths(
            report_folder=folder,
            datasets_root=machine.datasets_root,
            database_file=machine.database_file,
            experiment_folders={key: machine.results_root / name for key, name in experiments.items()},
        )
    if report.report_scope() == "run":
        return None
    return ReportPaths(
        report_folder=own_folder / REPORT_FOLDER,
        datasets_root=machine.datasets_root,
        database_file=machine.database_file,
        experiment_folders={config.name: own_folder},
    )


# ---------------------------------------------------------------------------
# Проверки на машине


class _Out:
    def __init__(self) -> None:
        self.violations: list[Violation] = []

    def add(self, number: int, place: str, message: str) -> None:
        self.violations.append(Violation(place, message, machine_check(number)))


def check_run_on_machine(run: RunConfig, paths: ResolvedPaths) -> None:
    out = _Out()
    _check_1(run, paths, out)
    _check_2(run, out)
    _check_3(run, paths, out)
    if run.report is not None:
        _check_4(
            [(f"data.datasets.{name}", name, run.dataset_seeds[name], folder)
             for name, folder in paths.dataset_folders.items()],
            out,
            report_certificate_problems=False,
        )
    if out.violations:
        raise MachineCheckError(out.violations, f"запуск {run.run_id()}")


def _check_1(run: RunConfig, paths: ResolvedPaths, out: _Out) -> None:
    """Задача, версия и части совпадают с сертификатом; у выборки есть все сиды запуска."""
    if run.data is None:
        return
    from utils.data_repository_utils import DatasetCatalog

    catalogs: dict[Path, Any] = {}
    for name, ref in run.data.catalog_datasets().items():
        place = f"data.datasets.{name}"
        folder = paths.dataset_folders[name]
        version_folder = folder.parent
        seed = run.dataset_seeds[name]
        if not version_folder.is_dir():
            out.add(1, place, f"папки версии выборки нет: {version_folder}")
            continue
        if version_folder not in catalogs:
            try:
                catalogs[version_folder] = DatasetCatalog.from_paths(version_folder, strict=False)
            except Exception as error:  # noqa: BLE001  ошибка сканирования папки — нарушение, а не падение
                out.add(1, place, f"папка {version_folder} не прочитана: {error}")
                continue
        catalog = catalogs[version_folder]
        failures = [
            failure for failure in catalog.load_failures if folder in failure.certificate_path.parents
        ]
        if failures:
            for failure in failures:
                out.add(1, place, f"сертификат {failure.certificate_path} не прочитан: {failure.message}")
            continue
        found = catalog.find(dataset_name=ref.dataset, task=ref.task, version=ref.dataset_version, seed=seed)
        if not found:
            seeds = sorted(
                item.seed for item in catalog.find(task=ref.task, version=ref.dataset_version) if item.seed is not None
            )
            names = sorted({item.dataset_name for item in catalog})
            out.add(
                1,
                place,
                f"нет выборки {ref.dataset}, задача {ref.task}, версия {ref.dataset_version}, сид {seed} "
                f"в {version_folder}; есть выборки: {', '.join(names) or 'нет'}, сиды: "
                f"{', '.join(map(str, seeds)) or 'нет'}",
            )
            continue
        dataset = found[0]
        if dataset.seed_root is None or dataset.seed_root.resolve() != folder.resolve():
            out.add(1, place, f"сертификат сида {seed} лежит не в папке запуска {folder}: {dataset.certificate_path}")
        parts = sorted(str(part) for part in dataset.splits)
        if parts != sorted(PARTS):
            out.add(
                1,
                place,
                f"части выборки в сертификате ({', '.join(parts)}) не совпадают с {', '.join(PARTS)}",
            )


def _check_2(run: RunConfig, out: _Out) -> None:
    architecture = None if run.training is None else run.training.architecture()
    if architecture is None or architecture.weights == "scratch":
        return
    out.add(
        2,
        "training.model.weights",
        f"веса {architecture.weights} читаются из папки pretrained, но правило имени файла весов ещё не решено "
        "(todo 6): пока допустимы только weights: scratch",
    )


def _check_3(run: RunConfig, paths: ResolvedPaths, out: _Out) -> None:
    model = None if run.performance is None else run.performance.model_ref()
    if model is None:
        return
    place = "performance.model"
    results_root = paths.run_folder.parents[1]
    if model.kind == "external":
        if paths.model_file is None:
            out.add(3, place, "внешняя модель лежит в папке pretrained, но корень pretrained не задан")
        elif not paths.model_file.is_file():
            out.add(3, place, f"файла внешней модели нет: {paths.model_file}")
        return
    source_folder = results_root / model.name
    saved, errors = read_saved_runs(source_folder)
    for error in errors:
        out.add(3, place, error)
    if not saved:
        out.add(3, place, f"эксперимента-источника {model.name} нет или в нём нет запусков: {source_folder}")
        return
    match, problems = _match_source_run(run, saved)
    for problem in problems:
        out.add(3, place, problem)
    if problems:
        return
    if match is None:
        out.add(
            3,
            place,
            f"в эксперименте {model.name} нет запуска с сидами этого запуска: ожидалась папка "
            f"{paths.model_file.parents[1] if paths.model_file else source_folder}",
        )
        return
    for label, path in (("файла модели", match.folder / MODEL_FOLDER / MODEL_FILE),
                        ("списка пациентов обучения", match.folder / MODEL_FOLDER / PATIENTS_FILE)):
        if not path.is_file():
            out.add(3, place, f"в запуске-источнике нет {label}: {path}")
    report = run.report
    if report is None:
        return
    origin = training_origin(results_root, model.name)
    chosen = report.threshold_chosen_on()
    groups = report.group_refs()
    group = groups.get(chosen) if isinstance(chosen, str) else None
    if group is None and report.threshold_rule() == "youden":
        return
    problem = _threshold_violation(
        origin, group or GroupRef(None, "", ()), report.threshold_rule()
    )
    if problem is not None:
        out.add(3, "report.threshold", problem)


@dataclass(frozen=True)
class SeedDemographics:
    """Файл демографии выборки по сертификату сида.

    ``path`` — путь из ``storage.demographics`` (``None``, если сертификат не прочитан
    или ссылки нет); ``problem`` — описание проблемы или ``None``;
    ``certificate_read`` — сертификат прочитан (иначе о нём сообщает проверка 1).
    """

    path: Path | None
    problem: str | None
    certificate_read: bool


def seed_demographics(seed_folder: Path, *, verify: bool = True) -> SeedDemographics:
    """Файл демографии выборки по папке сида: ссылка в сертификате, файл, справка и sha256 (todo 21).

    ``verify=False`` — только ссылка из сертификата, без проверки файла.
    """
    from utils.data_repository_utils import DatasetLoader
    from utils.dataset_demographics import verify_demographics

    certificate = seed_folder / "config" / "certificate.yaml"
    if not certificate.is_file():
        return SeedDemographics(None, f"нет сертификата сида: {certificate}", False)
    try:
        dataset = DatasetLoader(validate_paths=False).load(certificate)
    except Exception as error:  # noqa: BLE001  непрочитанный сертификат — проблема, а не падение
        return SeedDemographics(None, f"сертификат {certificate} не прочитан: {error}", False)
    path = dataset.demographics_path
    if path is None:
        return SeedDemographics(
            None,
            f"в сертификате {certificate} нет ссылки storage.demographics (schema_version "
            f"{dataset.schema_version}): выполните ячейку Demographics и разовую ячейку ссылок nb_datasplit",
            True,
        )
    if not verify:
        return SeedDemographics(path, None, True)
    if not path.is_file():
        return SeedDemographics(path, f"файла демографии нет: {path} (ссылка из {certificate})", True)
    try:
        verify_demographics(path)
    except Exception as error:  # noqa: BLE001  нет справки или хеш не совпал — нарушение
        return SeedDemographics(path, str(error), True)
    return SeedDemographics(path, None, True)


def _check_4(
    datasets: Iterable[tuple[str, str, int, Path]],
    out: _Out,
    *,
    report_certificate_problems: bool,
) -> None:
    """Файл демографии каждой выборки (место, короткое имя, сид, папка сида); папка сида проверяется один раз.

    ``report_certificate_problems=False`` — в проверке запуска: о ненайденном или
    непрочитанном сертификате уже сообщает проверка 1.
    """
    seen: set[Path] = set()
    for place, name, seed, folder in datasets:
        key = folder.resolve()
        if key in seen:
            continue
        seen.add(key)
        found = seed_demographics(folder)
        if found.problem is None or (not found.certificate_read and not report_certificate_problems):
            continue
        out.add(4, place, f"выборка {name}, сид {seed} ({folder}): {found.problem}")


def _report_datasets(config: ExperimentConfig, paths: ReportPaths) -> list[tuple[str, str, int, Path]]:
    """Выборки всех запусков, из которых отчёт берёт выходы.

    Свой эксперимент — запуски из разворачивания конфига (незавершённые ещё не
    сохранены); отчёт по ссылке — сохранённые конфиги запусков экспериментов из
    ``experiments``. Папки сидов — от ``paths.datasets_root``.
    """
    report = config.report
    experiments = None if report is None else report.referenced_experiments()
    result: list[tuple[str, str, int, Path]] = []
    if experiments is None:
        for run in config.expand_runs():
            for name, folder in dataset_seed_folders(run, paths.datasets_root).items():
                result.append((f"data.datasets.{name}", name, run.dataset_seeds[name], folder))
        return result
    for key, experiment in experiments.items():
        saved, _ = read_saved_runs(paths.experiment_folders[key])  # ошибки чтения сообщает проверка 5
        for item in saved:
            for name, folder in dataset_seed_folders(item.run, paths.datasets_root).items():
                result.append(
                    (f"report.experiments.{key}", f"{name} эксперимента {experiment}", item.run.dataset_seeds[name], folder)
                )
    return result


def check_report_on_machine(config: ExperimentConfig, paths: ReportPaths) -> None:
    out = _Out()
    _check_4(_report_datasets(config, paths), out, report_certificate_problems=True)
    _check_5(config, paths, out)
    if out.violations:
        raise MachineCheckError(out.violations, f"отчёт эксперимента {config.name}")


def run_finished(folder: Path) -> str | None:
    """``None``, если запуск готов (все шаги ``done``, таблица выходов на месте); иначе причина."""
    status_file = folder / STATUS_FILE
    if not status_file.is_file():
        return f"нет {STATUS_FILE}"
    try:
        status = yaml.safe_load(status_file.read_text(encoding="utf-8"))
        steps = status["steps"]
        states = {name: step["state"] for name, step in steps.items()}
    except Exception as error:  # noqa: BLE001  повреждённый status.yaml — нарушение
        return f"{STATUS_FILE} не читается: {error}"
    unfinished = sorted(name for name, state in states.items() if state != STATE_DONE)
    if unfinished:
        return f"не готовы шаги: {', '.join(unfinished)}"
    if not (folder / OUTPUTS_FOLDER / OUTPUTS_FILE).is_file():
        return "нет таблицы выходов"
    return None


def _check_5(config: ExperimentConfig, paths: ReportPaths, out: _Out) -> None:
    report = config.report
    experiments = None if report is None else report.referenced_experiments()
    if not experiments:
        return
    results_root = paths.report_folder.parents[0] if report.report_scope() == "run" else paths.report_folder.parents[1]
    groups = report.group_refs()
    chosen = report.threshold_chosen_on()
    for key, name in experiments.items():
        place = f"report.experiments.{key}"
        folder = paths.experiment_folders[key]
        saved, errors = read_saved_runs(folder)
        for error in errors:
            out.add(5, place, error)
        if not saved:
            out.add(5, place, f"эксперимента {name} нет или в нём нет запусков: {folder}")
            continue
        for item in saved:
            reason = run_finished(item.folder)
            if reason is not None:
                out.add(5, place, f"запуск {item.folder.name} эксперимента {name} не завершён: {reason}")
        known = _sources(saved[0].config)
        for tag, group in groups.items():
            if group.experiment == key and group.data not in known:
                out.add(
                    5,
                    f"report.groups.{tag}.data",
                    f"выборки {group.data} нет в блоке data эксперимента {name}, есть: {', '.join(sorted(known)) or 'нет'}",
                )
        origin = training_origin(results_root, name)
        tag = chosen.get(key) if isinstance(chosen, dict) else None
        group = groups.get(tag) if tag is not None else None
        if group is None and report.threshold_rule() == "youden":
            continue
        problem = _threshold_violation(origin, group or GroupRef(key, "", ()), report.threshold_rule())
        if problem is not None:
            out.add(5, "report.threshold", problem)


__all__ = [
    "MachineCheckError",
    "SavedRun",
    "SeedDemographics",
    "check_report_on_machine",
    "check_run_on_machine",
    "machine_check",
    "dataset_seed_folders",
    "read_saved_runs",
    "resolve_report_paths",
    "resolve_run_paths",
    "run_finished",
    "run_folder_name",
    "seed_demographics",
    "training_origin",
]
