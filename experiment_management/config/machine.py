"""Локальные папки машины, фактические пути запуска и отчёта, раскладка папки запуска.

``MachineFolders.build(profile, roots=ROOTS)`` строит четыре папки из того же
словаря корней, что ``DataSetsSettings.build`` (todo 19, решение 2026-12-08).
Склейка путей (``RunConfig.resolve_paths``, ``ExperimentConfig.resolve_report_paths``)
и проверки на машине 1–5 — в ``machine_checks.py`` (дефект 2.12).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Ключ ``config/<profile>.yaml`` с папкой подготовленных выборок относительно корня ``cohorts``.
COHORTS_ROOT_KEY = "COHORTS_ROOT"
DATABASE_FOLDER_KEY = "DB_root"
DATABASE_NAME_KEY = "DB_name"
RESULTS_ROOT_NAME = "results"
PRETRAINED_ROOT_NAME = "pretrained"

# Раскладка папки запуска (config_summary.md, «Структура папки результатов»).
CONFIG_FILE = "config.yaml"
PATHS_FILE = "paths.yaml"
PROVENANCE_FILE = "provenance.yaml"
STATUS_FILE = "status.yaml"
CODE_DIFF_FILE = "code.diff"
MODEL_FOLDER = "model"
MODEL_FILE = "model.ckpt"
PATIENTS_FILE = "patients.csv"
OUTPUTS_FOLDER = "outputs"
OUTPUTS_FILE = "outputs.csv"
LOGS_FOLDER = "logs"
REPORT_FOLDER = "report"

# Состояния шагов в ``status.yaml``; пишет их пакет выполнения (``RunStatus``).
STATE_RUNNING = "running"
STATE_DONE = "done"
STATE_FAILED = "failed"

# Папка выборки запуска: ``datasets_root/<task>/<dataset_version>/seed_<N>``.
SEED_FOLDER_PREFIX = "seed_"


def seed_folder_name(seed: int) -> str:
    return f"{SEED_FOLDER_PREFIX}{seed}"


@dataclass(frozen=True)
class MachineFolders:
    """Четыре локальные папки машины; их задаёт пользователь, получает ``ExperimentManager``.

    ``pretrained_root`` может отсутствовать (``None``): он нужен только при
    ``weights: imagenet`` и при внешней модели (проверка на машине 2 и 3).
    """

    datasets_root: Path
    database_file: Path
    pretrained_root: Path | None
    results_root: Path

    @classmethod
    def build(cls, profile: str, roots: Mapping[str, str | Path]) -> MachineFolders:
        """Папки из ``config/<profile>.yaml`` и корней ``roots`` (те же ``ROOTS``, что у ``DataSetsSettings``).

        ``datasets_root`` = корень ``cohorts`` / ``COHORTS_ROOT``; ``database_file`` =
        ``DB_root`` / ``DB_name``; ``results_root`` = корень ``results``;
        ``pretrained_root`` = корень ``pretrained`` или ``None``, если его нет.
        """
        # Импорт здесь: пакет конфига читается без настроек машины.
        from config.settings_data import ROOTS_KEY, _get_config, _merge_roots, _resolve_path

        conf = _get_config(profile)
        all_roots = _merge_roots(conf.get(ROOTS_KEY), roots)
        if RESULTS_ROOT_NAME not in all_roots:
            raise ValueError(
                f"не задан корень {RESULTS_ROOT_NAME!r} (папка результатов): передайте его в roots, "
                f"известные корни: {sorted(all_roots) or 'нет'}"
            )
        database_name = conf.get(DATABASE_NAME_KEY)
        if not isinstance(database_name, str) or not database_name:
            raise ValueError(f"в профиле {profile} нет {DATABASE_NAME_KEY}")
        return cls(
            datasets_root=_resolve_path(conf.get(COHORTS_ROOT_KEY), all_roots, COHORTS_ROOT_KEY),
            database_file=_resolve_path(conf.get(DATABASE_FOLDER_KEY), all_roots, DATABASE_FOLDER_KEY)
            / database_name,
            pretrained_root=all_roots.get(PRETRAINED_ROOT_NAME),
            results_root=all_roots[RESULTS_ROOT_NAME],
        )

    def to_dict(self) -> dict:
        return {
            "datasets_root": str(self.datasets_root),
            "database_file": str(self.database_file),
            "pretrained_root": None if self.pretrained_root is None else str(self.pretrained_root),
            "results_root": str(self.results_root),
        }


def _path_or_none(path: Path | None) -> str | None:
    return None if path is None else str(path)


@dataclass(frozen=True)
class ResolvedPaths:
    """Фактические пути одного запуска (таблица «Поля ResolvedPaths» в ``config_summary.md``)."""

    run_folder: Path
    dataset_folders: dict[str, Path]
    database_file: Path | None
    weights_file: Path | None
    trained_model_file: Path | None
    model_file: Path | None
    patients_file: Path | None
    outputs_file: Path | None
    logs_folder: Path | None
    report_folder: Path | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_folder": str(self.run_folder),
            "dataset_folders": {name: str(path) for name, path in self.dataset_folders.items()},
            "database_file": _path_or_none(self.database_file),
            "weights_file": _path_or_none(self.weights_file),
            "trained_model_file": _path_or_none(self.trained_model_file),
            "model_file": _path_or_none(self.model_file),
            "patients_file": _path_or_none(self.patients_file),
            "outputs_file": _path_or_none(self.outputs_file),
            "logs_folder": _path_or_none(self.logs_folder),
            "report_folder": _path_or_none(self.report_folder),
        }

    def evaluated_model_file(self) -> Path | None:
        """Модель, которую применяет шаг производительности: своя или по ссылке."""
        return self.trained_model_file if self.trained_model_file is not None else self.model_file


@dataclass(frozen=True)
class ReportPaths:
    """Пути отчёта, который строится вне запуска (``experiment`` и любой отчёт по ссылке).

    ``datasets_root`` (todo 21): по нему и по сохранённым конфигам запусков отчёт
    находит сертификаты сидов и файлы демографии выборок своих и чужих запусков.
    ``database_file`` — только для справочного хеша базы.
    """

    report_folder: Path
    datasets_root: Path
    database_file: Path
    experiment_folders: dict[str, Path]

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_folder": str(self.report_folder),
            "datasets_root": str(self.datasets_root),
            "database_file": str(self.database_file),
            "experiment_folders": {name: str(path) for name, path in self.experiment_folders.items()},
        }


__all__ = [
    "MachineFolders",
    "ReportPaths",
    "ResolvedPaths",
    "seed_folder_name",
]
