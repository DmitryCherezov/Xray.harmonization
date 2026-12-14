"""Блок обучения: варианты ``png_pean_binary_classification`` и заглушка ``png_pean_untrained``."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

from ..allowed_values import (
    AGGREGATIONS,
    FLIP_DIRECTIONS,
    IMAGENET_MEAN,
    IMAGENET_STD,
    IN_CHANNELS,
    MONITORS,
    NORMALIZATION_NAMES,
    OPTIMIZERS,
    ROTATE90_ANGLES,
    SCHEDULERS,
    WEIGHTS,
)
from ..checks import (
    INVALID,
    S3,
    Reader,
    describe,
    is_null,
    p_bool,
    p_choice,
    p_float,
    p_int,
    p_list,
    p_str,
)
from ..errors import Collector
from ..model_weights import architectures
from ..registry import UnknownNameError, augmentations, training_blocks
from .base import BlockContext, TrainingConfig, build
from .data import DataSelection, p_selections, selection_refs
from .refs import ArchitectureRef, SelectionRef


def _obj(cls: type, fields: Any) -> Any:
    return INVALID if fields is INVALID else cls(**fields)


# ---------------------------------------------------------------------------
# Модель


@dataclass(frozen=True)
class ModelConfig:
    name: str
    weights: str
    in_channels: int
    aggregation: str
    top_k: int | None
    evidence_threshold: float

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        aggregation = reader.req("aggregation", p_choice(AGGREGATIONS))
        needed = None if aggregation is INVALID else aggregation == "topk"
        fields = build(
            {
                "name": reader.req("name", p_choice(architectures())),
                "weights": reader.req("weights", p_choice(WEIGHTS)),
                "in_channels": reader.req("in_channels", p_int(choices=IN_CHANNELS)),
                "aggregation": aggregation,
                "top_k": reader.cond("top_k", p_int(minimum=1), needed, "при model.aggregation: topk"),
                "evidence_threshold": reader.req("evidence_threshold", p_float(gt=0)),
            }
        )
        reader.finish()
        if fields is not INVALID and fields["weights"] == "imagenet" and fields["in_channels"] != 3:
            # Веса ImageNet обучены на трёх каналах; при другом числе каналов первый слой
            # остался бы без весов (код модели молча их выбрасывает).
            ck.add(
                reader.at("weights"),
                f"веса imagenet допустимы только при model.in_channels: 3, указано {fields['in_channels']}",
                S3,
            )
            return INVALID
        return _obj(cls, fields)

    def to_dict(self) -> dict:
        result: dict[str, Any] = {
            "name": self.name,
            "weights": self.weights,
            "in_channels": self.in_channels,
            "aggregation": self.aggregation,
        }
        if self.top_k is not None:
            result["top_k"] = self.top_k
        result["evidence_threshold"] = self.evidence_threshold
        return result


# ---------------------------------------------------------------------------
# Нормализация входа


@dataclass(frozen=True)
class InputNormalization:
    """``kind``: ``none``, ``imagenet`` (числа подставляет код) или ``custom``."""

    kind: str
    mean: list[float] | None
    std: list[float] | None

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if isinstance(value, str):
            name = p_choice(NORMALIZATION_NAMES)(ck, value, place)
            if name is INVALID:
                return INVALID
            if name == "none":
                return cls("none", None, None)
            return cls("imagenet", list(IMAGENET_MEAN), list(IMAGENET_STD))
        if not isinstance(value, dict):
            ck.add(
                place,
                f"ожидалось none, imagenet или словарь {{mean, std}}, получено: {describe(value)}",
                S3,
            )
            return INVALID
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        rule = "когда нормализация задана числами"
        fields = build(
            {
                "mean": reader.cond("mean", p_list(p_float(), nonempty=True, check=S3), True, rule),
                "std": reader.cond("std", p_list(p_float(gt=0), nonempty=True, check=S3), True, rule),
            }
        )
        reader.finish()
        if fields is INVALID:
            return INVALID
        return cls("custom", fields["mean"], fields["std"])

    def to_dict(self) -> Any:
        if self.kind == "custom":
            return {"mean": list(self.mean or []), "std": list(self.std or [])}
        return self.kind


# ---------------------------------------------------------------------------
# Оптимизация и остановка


@dataclass(frozen=True)
class OptimizerConfig:
    name: str
    learning_rate: float
    momentum: float | None
    weight_decay: float

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        name = reader.req("name", p_choice(OPTIMIZERS))
        needed = None if name is INVALID else name == "sgd"
        fields = build(
            {
                "name": name,
                "learning_rate": reader.req("learning_rate", p_float(gt=0)),
                "momentum": reader.cond("momentum", p_float(ge=0, le=1), needed, "при optimizer.name: sgd"),
                "weight_decay": reader.req("weight_decay", p_float(ge=0)),
            }
        )
        reader.finish()
        return _obj(cls, fields)

    def to_dict(self) -> dict:
        result: dict[str, Any] = {"name": self.name, "learning_rate": self.learning_rate}
        if self.momentum is not None:
            result["momentum"] = self.momentum
        result["weight_decay"] = self.weight_decay
        return result


@dataclass(frozen=True)
class SchedulerConfig:
    name: str
    factor: float | None
    patience: int | None
    min_lr: float | None

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        name = reader.req("name", p_choice(SCHEDULERS))
        needed = None if name is INVALID else name == "reduce_on_plateau"
        rule = "при scheduler.name: reduce_on_plateau"
        fields = build(
            {
                "name": name,
                "factor": reader.cond("factor", p_float(gt=0, lt=1), needed, rule),
                "patience": reader.cond("patience", p_int(minimum=1), needed, rule),
                "min_lr": reader.cond("min_lr", p_float(ge=0), needed, rule),
            }
        )
        reader.finish()
        return _obj(cls, fields)

    def to_dict(self) -> dict:
        result: dict[str, Any] = {"name": self.name}
        if self.name == "reduce_on_plateau":
            result.update({"factor": self.factor, "patience": self.patience, "min_lr": self.min_lr})
        return result


def _pos_weight(ck: Collector, value: Any, place: str) -> Any:
    if value == "none":
        return None
    if isinstance(value, str):
        ck.add(place, f"ожидалось число больше 0 или none, получено: {describe(value)}", S3)
        return INVALID
    return p_float(gt=0)(ck, value, place)


@dataclass(frozen=True)
class LossConfig:
    pos_weight: float | None

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        fields = build({"pos_weight": reader.req("pos_weight", _pos_weight)})
        reader.finish()
        return _obj(cls, fields)

    def to_dict(self) -> dict:
        return {"pos_weight": "none" if self.pos_weight is None else self.pos_weight}


@dataclass(frozen=True)
class StoppingConfig:
    monitor: str
    patience: int | None

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        monitor = reader.req("monitor", p_choice(MONITORS))
        needed = None if monitor is INVALID else monitor != "none"
        fields = build(
            {
                "monitor": monitor,
                "patience": reader.cond(
                    "patience", p_int(minimum=1), needed, "при stopping.monitor, отличном от none"
                ),
            }
        )
        reader.finish()
        return _obj(cls, fields)

    def to_dict(self) -> dict:
        result: dict[str, Any] = {"monitor": self.monitor}
        if self.patience is not None:
            result["patience"] = self.patience
        return result


# ---------------------------------------------------------------------------
# Аугментации


@dataclass(frozen=True)
class Augmentation(ABC):
    """Общий предок аугментаций; вариант выбирается по ``name`` в реестре аугментаций."""

    name: str

    @classmethod
    @abstractmethod
    def _read_params(cls, ck: Collector, reader: Reader) -> Any:
        """Параметры аугментации или ``INVALID``."""

    @abstractmethod
    def _params_to_dict(self) -> dict: ...

    def to_dict(self) -> dict:
        return {"name": self.name, **self._params_to_dict()}


def read_augmentation(ck: Collector, value: Any, place: str) -> Any:
    reader = Reader.open(ck, value, place)
    if reader is None:
        return INVALID
    name = reader.req("name", p_str())
    if name is INVALID:
        return INVALID
    try:
        cls = augmentations.get(name)
    except UnknownNameError as error:
        ck.add(reader.at("name"), str(error), S3)
        return INVALID
    params = cls._read_params(ck, reader)
    reader.finish()
    return INVALID if params is INVALID else cls(name=name, **params)


@augmentations.register("rotate90")
@dataclass(frozen=True)
class Rotate90Augmentation(Augmentation):
    """Поворот на угол, случайно выбранный из ``angles`` (кратные 90°)."""

    angles: list[int]

    @classmethod
    def _read_params(cls, ck: Collector, reader: Reader) -> Any:
        angles = p_list(p_int(choices=ROTATE90_ANGLES), nonempty=True, empty_check=S3, unique=True)
        return build({"angles": reader.req("angles", angles)})

    def _params_to_dict(self) -> dict:
        return {"angles": list(self.angles)}


@augmentations.register("flip")
@dataclass(frozen=True)
class FlipAugmentation(Augmentation):
    """Отражение в направлении ``direction`` с вероятностью ``probability``."""

    direction: str
    probability: float

    @classmethod
    def _read_params(cls, ck: Collector, reader: Reader) -> Any:
        return build(
            {
                "direction": reader.req("direction", p_choice(FLIP_DIRECTIONS)),
                "probability": reader.req("probability", p_float(ge=0, le=1)),
            }
        )

    def _params_to_dict(self) -> dict:
        return {"direction": self.direction, "probability": self.probability}


# ---------------------------------------------------------------------------
# Варианты блока


def _check_normalization_agrees(ck: Collector, reader: Reader, model: Any, norm: Any) -> bool:
    """Нормализация входа согласована с числом каналов модели (структурная проверка 3)."""
    if model is INVALID or norm is INVALID:
        return True
    ok = True
    place = reader.at("input_normalization")
    if norm.kind == "imagenet" and model.in_channels != 3:
        ck.add(place, f"imagenet допустима только при model.in_channels: 3, указано {model.in_channels}", S3)
        ok = False
    if norm.kind == "custom":
        for key, values in (("mean", norm.mean), ("std", norm.std)):
            if len(values or []) != model.in_channels:
                ck.add(
                    f"{place}.{key}",
                    f"длина списка {len(values or [])} не равна model.in_channels: {model.in_channels}",
                    S3,
                )
                ok = False
    return ok


NAME = "png_pean_binary_classification"


@training_blocks.register(NAME)
@dataclass(frozen=True)
class PngPeanBinaryClassificationTrainingConfig(TrainingConfig):
    train_on: list[DataSelection]
    validate_on: list[DataSelection]
    model: ModelConfig
    batch_size: int
    balance_classes: bool
    augmentation: list[Augmentation]
    input_normalization: InputNormalization
    optimizer: OptimizerConfig
    scheduler: SchedulerConfig
    loss: LossConfig
    max_epochs: int
    stopping: StoppingConfig

    NAME: ClassVar[str] = NAME

    @classmethod
    def _read_fields(cls, ck: Collector, reader: Reader, context: BlockContext) -> Any:
        fields = {
            "train_on": reader.req("train_on", p_selections(nonempty=True)),
            "validate_on": reader.req("validate_on", p_selections(nonempty=False)),
            "model": reader.req("model", ModelConfig.read),
            "batch_size": reader.req("batch_size", p_int(minimum=1)),
            "balance_classes": reader.req("balance_classes", p_bool()),
            "augmentation": reader.req("augmentation", p_list(read_augmentation)),
            "input_normalization": reader.req("input_normalization", InputNormalization.read),
            "optimizer": reader.req("optimizer", OptimizerConfig.read),
            "scheduler": reader.req("scheduler", SchedulerConfig.read),
            "loss": reader.req("loss", LossConfig.read),
            "max_epochs": reader.req("max_epochs", p_int(minimum=1)),
            "stopping": reader.req("stopping", StoppingConfig.read),
        }
        if not cls._check_fields_agree(ck, reader, fields):
            return INVALID
        return build(fields)

    @staticmethod
    def _check_fields_agree(ck: Collector, reader: Reader, fields: dict) -> bool:
        """Значения, которые зависят друг от друга внутри блока (структурная проверка 3)."""
        ok = True
        model = fields["model"]
        norm = fields["input_normalization"]
        optimizer = fields["optimizer"]
        scheduler = fields["scheduler"]
        stopping = fields["stopping"]

        if not _check_normalization_agrees(ck, reader, model, norm):
            ok = False

        if scheduler is not INVALID and scheduler.name == "reduce_on_plateau":
            place = reader.at("scheduler")
            if stopping is not INVALID:
                if stopping.monitor == "none":
                    ck.add(
                        f"{place}.name",
                        "reduce_on_plateau допустим только при stopping.monitor, отличном от none: "
                        "планировщик следит за метрикой stopping.monitor",
                        S3,
                    )
                    ok = False
                elif stopping.patience is not None and scheduler.patience >= stopping.patience:
                    ck.add(
                        f"{place}.patience",
                        f"scheduler.patience ({scheduler.patience}) должен быть меньше "
                        f"stopping.patience ({stopping.patience})",
                        S3,
                    )
                    ok = False
            if optimizer is not INVALID and scheduler.min_lr >= optimizer.learning_rate:
                ck.add(
                    f"{place}.min_lr",
                    f"scheduler.min_lr ({scheduler.min_lr}) должен быть меньше "
                    f"optimizer.learning_rate ({optimizer.learning_rate})",
                    S3,
                )
                ok = False
        return ok

    def train_selections(self) -> list[SelectionRef]:
        return selection_refs(self.train_on, f"{self.BLOCK}.train_on")

    def validation_selections(self) -> list[SelectionRef]:
        return selection_refs(self.validate_on, f"{self.BLOCK}.validate_on")

    def stopping_monitor(self) -> tuple[str, str] | None:
        monitor = self.stopping.monitor
        return None if monitor == "none" else (f"{self.BLOCK}.stopping.monitor", monitor)

    def architecture(self) -> ArchitectureRef | None:
        return ArchitectureRef(name=self.model.name, weights=self.model.weights)

    def _fields_to_dict(self) -> dict:
        return {
            "train_on": [selection.to_dict() for selection in self.train_on],
            "validate_on": [selection.to_dict() for selection in self.validate_on],
            "model": self.model.to_dict(),
            "batch_size": self.batch_size,
            "balance_classes": self.balance_classes,
            "augmentation": [item.to_dict() for item in self.augmentation],
            "input_normalization": self.input_normalization.to_dict(),
            "optimizer": self.optimizer.to_dict(),
            "scheduler": self.scheduler.to_dict(),
            "loss": self.loss.to_dict(),
            "max_epochs": self.max_epochs,
            "stopping": self.stopping.to_dict(),
        }


UNTRAINED_NAME = "png_pean_untrained"


@training_blocks.register(UNTRAINED_NAME)
@dataclass(frozen=True)
class PngPeanUntrainedTrainingConfig(TrainingConfig):
    """Заглушка обучения (решено 2026-12-14, правило 23): модель строится и сохраняется без обучения.

    ``train_on`` и ``validate_on`` нужны для списка пациентов запуска и межблочных
    проверок; параметров обучения нет (лишние параметры запрещены).
    """

    train_on: list[DataSelection]
    validate_on: list[DataSelection]
    model: ModelConfig
    input_normalization: InputNormalization

    NAME: ClassVar[str] = UNTRAINED_NAME

    @classmethod
    def _read_fields(cls, ck: Collector, reader: Reader, context: BlockContext) -> Any:
        fields = {
            "train_on": reader.req("train_on", p_selections(nonempty=True)),
            "validate_on": reader.req("validate_on", p_selections(nonempty=False)),
            "model": reader.req("model", ModelConfig.read),
            "input_normalization": reader.req("input_normalization", InputNormalization.read),
        }
        if not _check_normalization_agrees(ck, reader, fields["model"], fields["input_normalization"]):
            return INVALID
        return build(fields)

    def train_selections(self) -> list[SelectionRef]:
        return selection_refs(self.train_on, f"{self.BLOCK}.train_on")

    def validation_selections(self) -> list[SelectionRef]:
        return selection_refs(self.validate_on, f"{self.BLOCK}.validate_on")

    def stopping_monitor(self) -> tuple[str, str] | None:
        return None  # обучения нет, остановки по метрике нет

    def architecture(self) -> ArchitectureRef | None:
        return ArchitectureRef(name=self.model.name, weights=self.model.weights)

    def _fields_to_dict(self) -> dict:
        return {
            "train_on": [selection.to_dict() for selection in self.train_on],
            "validate_on": [selection.to_dict() for selection in self.validate_on],
            "model": self.model.to_dict(),
            "input_normalization": self.input_normalization.to_dict(),
        }


__all__ = [
    "Augmentation",
    "FlipAugmentation",
    "InputNormalization",
    "LossConfig",
    "ModelConfig",
    "OptimizerConfig",
    "PngPeanBinaryClassificationTrainingConfig",
    "PngPeanUntrainedTrainingConfig",
    "Rotate90Augmentation",
    "SchedulerConfig",
    "StoppingConfig",
]
