"""Локальные папки машины и фактические пути.

Объявлены только поля. Методы ``RunConfig.resolve_paths``, ``check_on_machine``,
``ExperimentConfig.resolve_report_paths``, ``check_report_on_machine`` и
проверки на машине 1–5 не реализованы: им нужен формат сертификата выборки
(``todo.md``, п. 1).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MachineFolders:
    datasets_root: Path
    database_file: Path
    pretrained_root: Path
    results_root: Path


@dataclass(frozen=True)
class ResolvedPaths:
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


@dataclass(frozen=True)
class ReportPaths:
    report_folder: Path
    database_file: Path
    experiment_folders: dict[str, Path]
