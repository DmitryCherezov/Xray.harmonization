"""Что отчёт читает: готовые запуски (конфиг, пути, происхождение, таблица выходов) и демографию.

Демография (пол ``gender``, возраст ``anchor_age``) берётся из файла демографии
версии выборки ``demographics.csv`` (правило 24 ``experiment_implementation.md``,
todo 21), а не из базы: база при построении отчёта не открывается. Файл находится
по ссылке ``storage.demographics`` в сертификате сида каждой выборки запуска и
присоединяется к выходам по паре (выборка, ``patient_id``); у копий выборки файл
один. sha256 файла сверяется с записанным в ``provenance.yaml`` запуска
(``inputs.demographics``): несовпадение — ошибка, как повреждённое состояние.

Раса присоединяется сырой (``race_values``, как в базе), но в расчётах не
используется: пока нет таблицы сопоставления с категориями (todo 9, 10), отчёт с
``race`` в ``where`` (кроме ``any``) или в ``by`` выдаёт ошибку.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from experiment_management.config import ConfigParser, RunConfig
from experiment_management.config.blocks import GroupConfig
from experiment_management.config.machine import (
    CONFIG_FILE,
    OUTPUTS_FILE,
    OUTPUTS_FOLDER,
    PATHS_FILE,
    PROVENANCE_FILE,
    STATUS_FILE,
)

from ..performance import SEEN_TRAINING, SEEN_VALIDATION, read_outputs
from ..run_folder import file_sha256

UNTRAINED_BLOCK = "png_pean_untrained"
UNTRAINED_MARK = "Модель не обучалась (заглушка png_pean_untrained): результаты не являются научными"
RACE_NOT_MAPPED = "сопоставление расы с категориями не задано (todo 9, 10)"


@dataclass
class ReportRun:
    """Готовый запуск, по которому строится отчёт."""

    run_id: str
    folder: Path
    run: RunConfig
    outputs: pd.DataFrame
    outputs_sha256: str
    provenance: dict[str, Any]
    paths: dict[str, Any]
    status: dict[str, Any]
    experiment: str | None = None  # короткое имя эксперимента в отчёте по ссылке
    # Файлы демографии выборок запуска (короткое имя → path, sha256, recorded); заполняет read_demographics.
    demographics: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def untrained(self) -> bool:
        return self.run.training is not None and self.run.training.block_name == UNTRAINED_BLOCK


def load_run(folder: Path, experiment: str | None = None) -> ReportRun:
    config = ConfigParser().parse(folder / CONFIG_FILE)
    runs = config.expand_runs()
    if len(runs) != 1:
        raise ValueError(f"{folder / CONFIG_FILE}: ожидался конфиг одного запуска")
    outputs_file = folder / OUTPUTS_FOLDER / OUTPUTS_FILE

    def read(name: str) -> dict:
        path = folder / name
        return yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}

    return ReportRun(
        run_id=folder.name,
        folder=folder,
        run=runs[0],
        outputs=read_outputs(outputs_file),
        outputs_sha256=file_sha256(outputs_file),
        provenance=read(PROVENANCE_FILE),
        paths=read(PATHS_FILE),
        status=read(STATUS_FILE),
        experiment=experiment,
    )


def _recorded_demographics_hash(run: ReportRun, name: str) -> str:
    recorded = (run.provenance.get("inputs") or {}).get("demographics") or {}
    value = recorded.get(name) if isinstance(recorded, Mapping) else None
    if not isinstance(value, str) or not value:
        raise ValueError(
            f"у запуска {run.run_id} не записан хеш файла демографии выборки {name} "
            f"(provenance.yaml → inputs.demographics.{name})"
        )
    return value


def read_demographics(run: ReportRun, dataset_folders: Mapping[str, Path]) -> pd.DataFrame:
    """Пол, возраст и сырая раса пациентов из выходов запуска — из файлов демографии его выборок.

    ``dataset_folders`` — папки сидов по короткому имени выборки (в запуске —
    ``ResolvedPaths.dataset_folders``; вне запуска — от ``ReportPaths.datasets_root``
    и сохранённого конфига запуска). Столбцы: ``dataset``, ``patient_id``, ``sex``
    (``F``/``M``, иначе пропуск), ``age`` (``anchor_age``), ``race_values`` (как в
    базе, в расчётах не используется). Ошибка, если ссылки или файла нет, если
    sha256 файла не совпадает с ``provenance.yaml`` запуска или если у пациента из
    выходов нет строки в файле.
    """
    from experiment_management.config.machine_checks import seed_demographics
    from utils.dataset_demographics import read_dataset_demographics

    tables: dict[Path, pd.DataFrame] = {}
    parts = []
    for name in sorted(run.outputs["dataset"].unique()):
        if name not in dataset_folders:
            raise ValueError(f"запуск {run.run_id}: нет папки сида выборки {name}")
        folder = dataset_folders[name]
        found = seed_demographics(folder, verify=False)
        if found.path is None:
            raise ValueError(f"запуск {run.run_id}, выборка {name}: {found.problem}")
        path = found.path
        if not path.is_file():
            raise FileNotFoundError(f"запуск {run.run_id}, выборка {name}: файла демографии нет: {path}")
        recorded = _recorded_demographics_hash(run, name)
        actual = file_sha256(path)
        if actual != recorded:
            raise ValueError(
                f"файл демографии выборки изменился после запуска: {path} (запуск {run.run_id}, выборка {name}; "
                f"sha256 {actual}, в provenance.yaml {recorded})"
            )
        run.demographics[name] = {"path": path, "sha256": actual, "recorded": recorded}
        if path not in tables:
            tables[path] = read_dataset_demographics(path)
        table = tables[path]
        patients = sorted({int(p) for p in run.outputs.loc[run.outputs["dataset"] == name, "patient_id"]})
        missing = sorted(set(patients) - set(table["subject_id"].tolist()))
        if missing:
            raise ValueError(
                f"запуск {run.run_id}, выборка {name}: у {len(missing)} пациентов нет строки в файле демографии "
                f"{path}: {missing[:10]}"
            )
        rows = table[table["subject_id"].isin(patients)]
        gender = rows["gender"].astype("string").str.strip().str.upper()
        parts.append(
            pd.DataFrame(
                {
                    "dataset": name,
                    "patient_id": rows["subject_id"].astype("int64").to_numpy(),
                    "sex": gender.where(gender.isin(["F", "M"])).astype(object).to_numpy(),
                    "age": pd.to_numeric(rows["anchor_age"]).astype("float64").to_numpy(),
                    "race_values": rows["race_values"].astype(object).to_numpy(),
                }
            )
        )
    columns = ["dataset", "patient_id", "sex", "age", "race_values"]
    if not parts:
        return pd.DataFrame(columns=columns)
    result = pd.concat(parts, ignore_index=True)[columns]
    result["sex"] = result["sex"].where(result["sex"].notna(), None)
    return result


def attach_demographics(runs: list[ReportRun], dataset_folders: Callable[[ReportRun], Mapping[str, Path]]) -> None:
    """Присоединяет ``sex``, ``age``, ``race_values`` к выходам каждого запуска по (выборка, ``patient_id``)."""
    for run in runs:
        demographics = read_demographics(run, dataset_folders(run))
        run.outputs = run.outputs.merge(
            demographics, on=["dataset", "patient_id"], how="left", validate="many_to_one"
        )


@dataclass
class GroupRows:
    """Строки группы после проверки пациентов и сведения об исключённых."""

    rows: pd.DataFrame
    excluded_patients: int
    excluded_images: int
    unchecked: bool  # пометка NA: список пациентов модели неизвестен (внешняя модель)

    def arrays(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return (
            self.rows["label"].to_numpy(dtype=int),
            self.rows["logit"].to_numpy(dtype=float),
            self.rows["patient_id"].to_numpy(dtype="int64"),
        )

    @property
    def patients(self) -> int:
        return int(self.rows["patient_id"].nunique())

    @property
    def images(self) -> int:
        return len(self.rows)

    def patients_per_class(self) -> dict[int, int]:
        return {label: int(self.rows.loc[self.rows["label"] == label, "patient_id"].nunique()) for label in (0, 1)}


def group_filter(outputs: pd.DataFrame, group: GroupConfig) -> pd.DataFrame:
    rows = outputs[(outputs["dataset"] == group.data) & outputs["part"].isin(group.parts)]
    for feature, value in group.where.items():
        if feature == "sex":
            rows = rows[rows["sex"] == value]
        elif feature == "race":
            if value != "any":
                raise NotImplementedError(f"{RACE_NOT_MAPPED}: условие race: {value} недоступно")
        else:
            raise ValueError(f"неизвестный признак {feature}")
    return rows


def select_group(outputs: pd.DataFrame, group: GroupConfig) -> GroupRows:
    """Группа для метрик: пациенты, которых модель видела при обучении или остановке, исключаются."""
    rows = group_filter(outputs, group)
    seen = rows["patient_seen"].isin([SEEN_TRAINING, SEEN_VALIDATION])
    return GroupRows(
        rows=rows[~seen],
        excluded_patients=int(rows.loc[seen, "patient_id"].nunique()),
        excluded_images=int(seen.sum()),
        unchecked=bool((rows["patient_seen"] == "NA").any()),
    )
