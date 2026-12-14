"""Шаг производительности ``logits``: logit по каждому снимку (правила 19, 22; todo 7).

Модель строится из конфига запуска (своя) или из сохранённого конфига запуска-
источника (модель по ссылке) и получает ``checkpoint["state_dict"]``. Одна строка
на снимок для всех выборок блока данных (включая копии) и всех частей; у
гармонизированных выборок — по гармонизированным снимкам. Таблица — CSV, logit
пишется с полной точностью (без округления).
"""

from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Any

import pandas as pd
import torch

from experiment_management.config import ConfigParser, ResolvedPaths
from experiment_management.config.blocks import InputNormalization, LogitsPerformanceConfig, ModelConfig
from experiment_management.config.machine import CONFIG_FILE

from .base import PerformanceStep, RunContext
from .images import ImagePipeline
from .models import load_classifier
from .registry import performance_steps
from .training import EpochSampler, RecordDataset, _loader

OUTPUT_COLUMNS = (
    "patient_id",
    "study_id",
    "image_id",
    "file",
    "dataset",
    "part",
    "label",
    "logit",
    "patient_seen",
)
# Пометка проверки пациентов: модель видела пациента при обучении, при остановке,
# не видела; NA — список пациентов неизвестен (внешняя модель).
SEEN_TRAINING = "training"
SEEN_VALIDATION = "validation"
SEEN_NONE = "unseen"
SEEN_UNKNOWN = "NA"


def read_patients(path: Path | None) -> dict[int, str] | None:
    """Пациент → роль (``training`` важнее ``validation``); ``None``, если списка нет."""
    if path is None:
        return None
    roles: dict[int, str] = {}
    with path.open("r", newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            patient = int(row["patient_id"])
            role = row["role"]
            if role not in (SEEN_TRAINING, SEEN_VALIDATION):
                raise ValueError(f"{path}: неизвестная роль пациента {role!r}")
            if roles.get(patient) != SEEN_TRAINING:
                roles[patient] = role
    return roles


def _model_source(ctx: RunContext) -> tuple[Path, ModelConfig, InputNormalization]:
    """Файл модели, архитектура и нормализация входа: свои или из запуска-источника."""
    if ctx.run.training is not None:
        training = ctx.run.training
        return ctx.paths.trained_model_file, training.model, training.input_normalization
    model_ref = ctx.run.performance.model_ref()
    if model_ref is not None and model_ref.kind == "external":
        raise NotImplementedError(
            "внешняя модель: архитектура и нормализация входа для неё не описаны в дизайне (вопрос к автору)"
        )
    source_config = ConfigParser().parse(ctx.paths.model_file.parents[1] / CONFIG_FILE)
    training = source_config.training
    if training is None:
        raise ValueError(f"в запуске-источнике {ctx.paths.model_file.parents[1]} нет блока обучения")
    return ctx.paths.model_file, training.model, training.input_normalization


def _device(accelerator: str) -> torch.device:
    return torch.device({"cpu": "cpu", "gpu": "cuda", "cuda": "cuda", "mps": "mps"}[accelerator])


@performance_steps.register("logits")
class LogitsPerformanceStep(PerformanceStep):
    config: LogitsPerformanceConfig

    def output_files(self, paths: ResolvedPaths) -> dict[str, Path]:
        return {"outputs": paths.outputs_file}

    def run(self, ctx: RunContext) -> dict[str, Any]:
        if ctx.data is None:
            raise RuntimeError("шаг производительности выполняется после шага данных")
        model_file, model_config, normalization = _model_source(ctx)
        device = _device(ctx.resources.accelerator)
        model = load_classifier(model_file, model_config).to(device)
        records = ctx.data.all_records()
        pipeline = ImagePipeline(ctx.data, model_config.in_channels, normalization, None)
        loader = _loader(
            RecordDataset(records, pipeline),
            EpochSampler([r.label for r in records], "sequential", None),
            ctx.resources.eval_batch_size,
            ctx.resources.num_workers,
        )
        logits: dict[int, float] = {}
        with torch.no_grad():
            for images, _, indices in loader:
                output = model(images.to(device))
                output = output[:, 0] if output.ndim == 2 else output
                for index, value in zip(indices.tolist(), output.detach().cpu().double().tolist()):
                    logits[index] = value
        if len(logits) != len(records):
            raise RuntimeError(f"logit получен для {len(logits)} снимков из {len(records)}")

        roles = read_patients(ctx.paths.patients_file)
        rows = []
        for index, record in enumerate(records):
            if roles is None:
                seen = SEEN_UNKNOWN
            else:
                seen = roles.get(record.patient_id, SEEN_NONE)
            rows.append(
                {
                    "patient_id": record.patient_id,
                    "study_id": record.study_id,
                    "image_id": record.image_id,
                    "file": record.file.name,
                    "dataset": record.dataset,
                    "part": record.part,
                    "label": record.label,
                    "logit": logits[index],
                    "patient_seen": seen,
                }
            )
        table = pd.DataFrame(rows, columns=list(OUTPUT_COLUMNS))
        ctx.paths.outputs_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = ctx.paths.outputs_file.with_name(ctx.paths.outputs_file.name + ".tmp")
        # float_format=None: pandas пишет кратчайшее точное представление числа, без округления.
        table.to_csv(tmp, index=False, float_format=None)
        os.replace(tmp, ctx.paths.outputs_file)
        return {"rows": len(table), "model_file": str(model_file)}


def read_outputs(path: Path) -> pd.DataFrame:
    """Таблица выходов; logit читается без потери точности."""
    return pd.read_csv(
        path,
        float_precision="round_trip",
        dtype={"image_id": str, "file": str, "dataset": str, "part": str, "patient_seen": str},
        keep_default_na=False,
    )
