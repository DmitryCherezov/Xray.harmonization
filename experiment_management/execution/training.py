"""Шаги обучения: ``png_pean_binary_classification`` и заглушка ``png_pean_untrained`` (правила 10, 18–20, 23).

- Набор данных строится из списка ``ImageRecord`` (todo 15); снимок читается в
  порядке правила 9 (``images.ImagePipeline``).
- Порядок снимков задаёт ``EpochSampler`` в основном процессе с ``torch.Generator``,
  засеянным сидом обучения; балансировка классов не зависит от ``num_workers``
  (todo 18, правило 18). Случайные аугментации получают сид на снимок из
  (сид обучения, эпоха, индекс).
- ``seed_everything(training_seed, workers=True)`` непосредственно перед созданием
  модели и загрузчиков (todo 16, правило 10).
- Лучший чекпойнт пишется во временную папку запуска и после обучения
  переносится в ``model/``; временная папка удаляется (правило 19). Журналы:
  CSV показателей по эпохам и TensorBoard в ``logs/``.
- ``Trainer(deterministic=True)`` или ``"warn"`` по архитектуре (правило 20).
"""

from __future__ import annotations

import csv
import os
import shutil
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightning as L
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset, Sampler

from experiment_management.config import ResolvedPaths
from experiment_management.config.blocks import (
    Augmentation,
    DataSelection,
    FlipAugmentation,
    PngPeanBinaryClassificationTrainingConfig,
    PngPeanUntrainedTrainingConfig,
    Rotate90Augmentation,
)

from .base import MachineResources, RunContext, TrainingStep
from .data import ImageRecord, LoadedData
from .images import ImagePipeline
from .models import MONITOR_MODES, BinaryClassifier, build_model, determinism_for
from .registry import augmentation_transforms, training_steps

TMP_FOLDER = "_training_tmp"
BEST_CHECKPOINT = "best.ckpt"
PATIENT_ROLES = ("training", "validation")


# ---------------------------------------------------------------------------
# Порядок снимков и аугментации


def image_seed(training_seed: int, epoch: int, index: int) -> int:
    """Сид случайных аугментаций одного снимка: не зависит от воркера и ``num_workers``."""
    return int(np.random.SeedSequence([training_seed, epoch, index]).generate_state(1)[0])


class EpochSampler(Sampler):
    """Выдаёт пары (индекс снимка, эпоха) в основном процессе.

    ``order``: ``sequential`` — по порядку (проверка); ``shuffle`` — перестановка за
    эпоху; ``balanced`` — поочерёдно случайный положительный и случайный
    отрицательный снимок, длина эпохи ``2 × max(число положительных, отрицательных)``
    (поведение ``balance_classes`` прототипа). Случайность — только из своего
    ``torch.Generator``, засеянного сидом обучения.
    """

    def __init__(self, labels: list[int], order: str, seed: int | None) -> None:
        if order not in ("sequential", "shuffle", "balanced"):
            raise ValueError(f"неизвестный порядок {order}")
        if order != "sequential" and seed is None:
            raise ValueError("для случайного порядка нужен сид")
        self.labels = list(labels)
        self.order = order
        self.positives = [i for i, label in enumerate(self.labels) if label == 1]
        self.negatives = [i for i, label in enumerate(self.labels) if label == 0]
        if order == "balanced" and (not self.positives or not self.negatives):
            raise ValueError("balance_classes: в обучающих данных нет одного из классов")
        self.generator = None
        if seed is not None:
            self.generator = torch.Generator()
            self.generator.manual_seed(seed)
        self.epoch = 0

    def __len__(self) -> int:
        if self.order == "balanced":
            return 2 * max(len(self.positives), len(self.negatives))
        return len(self.labels)

    def __iter__(self) -> Iterator[tuple[int, int]]:
        epoch = self.epoch
        self.epoch += 1
        if self.order == "sequential":
            indices = list(range(len(self.labels)))
        elif self.order == "shuffle":
            indices = torch.randperm(len(self.labels), generator=self.generator).tolist()
        else:
            half = len(self) // 2
            pos = torch.randint(len(self.positives), (half,), generator=self.generator).tolist()
            neg = torch.randint(len(self.negatives), (half,), generator=self.generator).tolist()
            indices = []
            for p, n in zip(pos, neg):
                indices.extend((self.positives[p], self.negatives[n]))
        return iter([(index, epoch) for index in indices])


class RecordDataset(Dataset):
    """Снимки по списку ``ImageRecord``; ключ — пара (индекс, эпоха) от ``EpochSampler``."""

    def __init__(self, records: list[ImageRecord], pipeline: ImagePipeline) -> None:
        self.records = records
        self.pipeline = pipeline

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, key: tuple[int, int]):
        index, epoch = key
        record = self.records[index]
        return self.pipeline(record, index, epoch), torch.tensor(float(record.label)), index


@augmentation_transforms.register("rotate90")
class Rotate90Transform:
    def __init__(self, config: Rotate90Augmentation) -> None:
        self.angles = list(config.angles)

    def __call__(self, tensor: torch.Tensor, generator: torch.Generator) -> torch.Tensor:
        angle = self.angles[int(torch.randint(len(self.angles), (1,), generator=generator))]
        return torch.rot90(tensor, k=angle // 90, dims=(-2, -1))


@augmentation_transforms.register("flip")
class FlipTransform:
    def __init__(self, config: FlipAugmentation) -> None:
        self.dim = -1 if config.direction == "horizontal" else -2
        self.probability = config.probability

    def __call__(self, tensor: torch.Tensor, generator: torch.Generator) -> torch.Tensor:
        if float(torch.rand(1, generator=generator)) < self.probability:
            return torch.flip(tensor, dims=(self.dim,))
        return tensor


class Augmenter:
    """Аугментации обучающей части в порядке записи; сид на снимок из (сид, эпоха, индекс)."""

    def __init__(self, augmentations: list[Augmentation], training_seed: int) -> None:
        self.transforms = [augmentation_transforms.get(item.name)(item) for item in augmentations]
        self.training_seed = training_seed

    def __call__(self, tensor: torch.Tensor, index: int, epoch: int) -> torch.Tensor:
        generator = torch.Generator()
        generator.manual_seed(image_seed(self.training_seed, epoch, index))
        for transform in self.transforms:
            tensor = transform(tensor, generator)
        return tensor


# ---------------------------------------------------------------------------
# Список пациентов и чекпойнт


def write_patients_file(path: Path, data: LoadedData, train_on: list[DataSelection], validate_on: list[DataSelection]) -> None:
    """Пациенты запуска: на ком модель училась (``training``) и по кому останавливалась (``validation``)."""
    rows = sorted(
        {(record.patient_id, "training") for record in data.select(train_on)}
        | {(record.patient_id, "validation") for record in data.select(validate_on)}
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["patient_id", "role"])
        writer.writerows(rows)


def _archive_previous_attempt(paths: ResolvedPaths) -> None:
    """Прерванное обучение начинается заново; журналы прежней попытки не удаляются, а откладываются."""
    tmp = paths.run_folder / TMP_FOLDER
    if tmp.exists():
        shutil.rmtree(tmp)  # временная папка своего же прерванного обучения (правило 19)
    logs = paths.logs_folder
    if logs is not None and logs.exists() and any(logs.iterdir()):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        logs.rename(logs.with_name(f"{logs.name}_attempt_{stamp}"))


def _loader(dataset: Dataset, sampler: EpochSampler, batch_size: int, num_workers: int) -> DataLoader:
    return DataLoader(
        dataset,
        sampler=sampler,
        batch_size=batch_size,
        num_workers=num_workers,
        shuffle=False,
        drop_last=False,
        persistent_workers=False,
        pin_memory=False,
    )


# ---------------------------------------------------------------------------
# Шаги


@training_steps.register("png_pean_binary_classification")
class PngPeanBinaryClassificationTrainingStep(TrainingStep):
    config: PngPeanBinaryClassificationTrainingConfig

    def determinism(self) -> bool | str:
        return determinism_for(self.config.model)

    def output_files(self, paths: ResolvedPaths) -> dict[str, Path]:
        return {"model": paths.trained_model_file, "patients": paths.patients_file}

    def run(self, ctx: RunContext) -> dict[str, Any]:
        from lightning.pytorch.callbacks import EarlyStopping, LearningRateMonitor, ModelCheckpoint
        from lightning.pytorch.loggers import CSVLogger, TensorBoardLogger

        config = self.config
        if ctx.data is None:
            raise RuntimeError("шаг обучения выполняется после шага данных")
        paths, resources, seed = ctx.paths, ctx.resources, ctx.run.training_seed
        _archive_previous_attempt(paths)
        tmp = paths.run_folder / TMP_FOLDER
        monitor = config.stopping.monitor

        L.seed_everything(seed, workers=True)
        model = build_model(config.model)
        module = BinaryClassifier.from_configs(
            model, config.model, config.optimizer, config.scheduler, config.loss, monitor
        )

        train_records = ctx.data.select(config.train_on)
        validation_records = ctx.data.select(config.validate_on)
        augment = None
        if config.augmentation:
            augment = Augmenter(config.augmentation, seed)
        train_pipeline = ImagePipeline(ctx.data, config.model.in_channels, config.input_normalization, augment)
        eval_pipeline = ImagePipeline(ctx.data, config.model.in_channels, config.input_normalization, None)
        train_loader = _loader(
            RecordDataset(train_records, train_pipeline),
            EpochSampler([r.label for r in train_records], "balanced" if config.balance_classes else "shuffle", seed),
            config.batch_size,
            resources.num_workers,
        )
        validation_loader = None
        if validation_records:
            validation_loader = _loader(
                RecordDataset(validation_records, eval_pipeline),
                EpochSampler([r.label for r in validation_records], "sequential", None),
                resources.eval_batch_size,
                resources.num_workers,
            )

        if monitor == "none":
            checkpoint = ModelCheckpoint(dirpath=tmp, filename="best", monitor=None, save_top_k=1, save_last=False)
            callbacks: list[Any] = [checkpoint]
        else:
            mode = MONITOR_MODES[monitor]
            checkpoint = ModelCheckpoint(dirpath=tmp, filename="best", monitor=monitor, mode=mode, save_top_k=1, save_last=False)
            callbacks = [checkpoint, EarlyStopping(monitor=monitor, mode=mode, patience=config.stopping.patience)]
        callbacks.append(LearningRateMonitor(logging_interval="epoch"))

        trainer = L.Trainer(
            max_epochs=config.max_epochs,
            accelerator=resources.accelerator,
            devices=resources.devices,
            deterministic=self.determinism(),
            logger=[
                CSVLogger(save_dir=paths.logs_folder, name="csv", version=""),
                TensorBoardLogger(save_dir=paths.logs_folder, name="tensorboard", version=""),
            ],
            callbacks=callbacks,
            log_every_n_steps=resources.log_every_n_steps,
            num_sanity_val_steps=0,
            use_distributed_sampler=False,
            enable_progress_bar=False,
            enable_model_summary=False,
            default_root_dir=tmp,
        )
        trainer.fit(module, train_dataloaders=train_loader, val_dataloaders=validation_loader)

        best = Path(checkpoint.best_model_path) if checkpoint.best_model_path else None
        if best is None or not best.is_file():
            raise RuntimeError(f"обучение не сохранило чекпойнт в {tmp}")
        best_epoch = int(torch.load(best, map_location="cpu", weights_only=False)["epoch"])
        paths.trained_model_file.parent.mkdir(parents=True, exist_ok=True)
        os.replace(best, paths.trained_model_file)
        shutil.rmtree(tmp)
        write_patients_file(paths.patients_file, ctx.data, config.train_on, config.validate_on)
        score = checkpoint.best_model_score
        return {
            "best_epoch": best_epoch,
            "monitor": monitor,
            "monitor_value": None if score is None or monitor == "none" else float(score),
            "epochs_run": int(trainer.current_epoch),
        }


@training_steps.register("png_pean_untrained")
class PngPeanUntrainedTrainingStep(TrainingStep):
    """Заглушка: начальные веса сохраняются в том же виде, что после обучения, эпоха 0 (правило 23)."""

    config: PngPeanUntrainedTrainingConfig

    def determinism(self) -> bool | str:
        return determinism_for(self.config.model)

    def output_files(self, paths: ResolvedPaths) -> dict[str, Path]:
        return {"model": paths.trained_model_file, "patients": paths.patients_file}

    def run(self, ctx: RunContext) -> dict[str, Any]:
        if ctx.data is None:
            raise RuntimeError("шаг обучения выполняется после шага данных")
        L.seed_everything(ctx.run.training_seed, workers=True)
        model = build_model(self.config.model)
        module = BinaryClassifier.from_configs(model, self.config.model, None, None, None, "none")
        checkpoint = {
            "epoch": 0,
            "global_step": 0,
            "pytorch-lightning_version": L.__version__,
            "state_dict": module.state_dict(),
            "hyper_parameters": dict(module.hparams),
            "untrained": True,
        }
        ctx.paths.trained_model_file.parent.mkdir(parents=True, exist_ok=True)
        torch.save(checkpoint, ctx.paths.trained_model_file)
        write_patients_file(ctx.paths.patients_file, ctx.data, self.config.train_on, self.config.validate_on)
        return {"best_epoch": None, "monitor": None, "monitor_value": None, "untrained": True}


__all__ = [
    "EpochSampler",
    "MachineResources",
    "PngPeanBinaryClassificationTrainingStep",
    "PngPeanUntrainedTrainingStep",
    "RecordDataset",
    "image_seed",
    "write_patients_file",
]
