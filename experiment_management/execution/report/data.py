"""Что отчёт читает: готовые запуски (конфиг, пути, происхождение, таблица выходов) и демографию.

Демография (пол, возраст ``anchor_age``) читается из базы данных при построении
отчёта по идентификатору пациента (``config_summary.md``, «Сведения о пациенте
для подгрупп»); хеш базы записан в ``provenance.yaml`` каждого запуска. Это
вариант (а) открытого вопроса правила 22; источник собран в одной функции
``read_demographics``, чтобы его можно было заменить. Раса из базы пока не
читается (todo 9, 10): отчёт с расой в ``where`` или ``by`` выдаёт ошибку.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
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
_SQLITE_CHUNK = 900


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


def read_demographics(database_file: Path, patient_ids: list[int]) -> pd.DataFrame:
    """Пол (``F``/``M`` или пусто) и возраст ``anchor_age`` по пациентам из таблицы ``patients``."""
    parts = []
    ids = sorted(set(int(p) for p in patient_ids))
    with sqlite3.connect(f"file:{database_file}?mode=ro", uri=True) as connection:
        for start in range(0, len(ids), _SQLITE_CHUNK):
            chunk = ids[start:start + _SQLITE_CHUNK]
            placeholders = ", ".join("?" for _ in chunk)
            parts.append(
                pd.read_sql_query(
                    f"SELECT subject_id, gender, anchor_age FROM patients WHERE subject_id IN ({placeholders})",
                    connection,
                    params=chunk,
                )
            )
    table = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["subject_id", "gender", "anchor_age"])
    gender = table["gender"].astype("string").str.strip().str.upper()
    table = pd.DataFrame(
        {
            "patient_id": table["subject_id"].astype("int64"),
            "sex": gender.where(gender.isin(["F", "M"])).astype(object),
            "age": pd.to_numeric(table["anchor_age"], errors="coerce"),
        }
    )
    known = pd.DataFrame({"patient_id": np.array(ids, dtype="int64")})
    return known.merge(table, on="patient_id", how="left")


def attach_demographics(runs: list[ReportRun], database_file: Path) -> None:
    patients = sorted({int(p) for run in runs for p in run.outputs["patient_id"]})
    demographics = read_demographics(database_file, patients)
    for run in runs:
        run.outputs = run.outputs.merge(demographics, on="patient_id", how="left", validate="many_to_one")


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
                raise NotImplementedError("раса из базы пока не читается (todo 9, 10): условие race недоступно")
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
