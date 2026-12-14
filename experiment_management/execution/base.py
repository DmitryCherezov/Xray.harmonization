"""Абстрактные шаги, контекст запуска и ресурсы машины (правила 1, 3, 4, 18)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from experiment_management.config import ResolvedPaths, RunConfig

if TYPE_CHECKING:
    from .data import LoadedData


@dataclass(frozen=True)
class MachineResources:
    """Ресурсы машины вне конфига; на результат не влияют и пишутся в ``provenance.yaml`` (правило 18).

    Все значения задаются явно. Разрешено только ``devices: 1``: при нескольких
    устройствах меняются эффективный батч и порядок данных.
    """

    accelerator: str
    devices: int
    num_workers: int
    eval_batch_size: int
    log_every_n_steps: int

    def __post_init__(self) -> None:
        if self.devices != 1:
            raise ValueError(f"MachineResources.devices: разрешено только 1, указано {self.devices}")
        if self.accelerator not in ("cpu", "gpu", "cuda", "mps"):
            raise ValueError(f"MachineResources.accelerator: cpu, gpu, cuda или mps, указано {self.accelerator!r}")
        for name in ("num_workers",):
            if not isinstance(getattr(self, name), int) or getattr(self, name) < 0:
                raise ValueError(f"MachineResources.{name}: целое ≥ 0")
        for name in ("eval_batch_size", "log_every_n_steps"):
            if not isinstance(getattr(self, name), int) or getattr(self, name) < 1:
                raise ValueError(f"MachineResources.{name}: целое ≥ 1")

    def to_dict(self) -> dict[str, Any]:
        return {
            "accelerator": self.accelerator,
            "devices": self.devices,
            "num_workers": self.num_workers,
            "eval_batch_size": self.eval_batch_size,
            "log_every_n_steps": self.log_every_n_steps,
        }


@dataclass
class RunContext:
    """Что шаги одного запуска передают друг другу (правило 3).

    В памяти только данные и гармонизаторы; модель и таблица выходов существуют
    только как файлы по путям ``paths``.
    """

    run: RunConfig
    paths: ResolvedPaths
    resources: MachineResources
    data: LoadedData | None = None
    notes: dict[str, Any] = field(default_factory=dict)


class Step(ABC):
    """Шаг запуска; создаётся из своего объекта параметров ``step_cls(config)`` (правило 1)."""

    BLOCK: ClassVar[str] = ""

    def __init__(self, config: Any) -> None:
        self.config = config

    @abstractmethod
    def run(self, ctx: RunContext) -> dict[str, Any] | None:
        """Выполняет шаг; может вернуть сведения для ``status.yaml`` (например, лучшую эпоху)."""

    @abstractmethod
    def output_files(self, paths: ResolvedPaths) -> dict[str, Path]:
        """Выходные файлы шага (правило 4); у шагов данных и гармонизации пусто."""


class DataStep(Step, ABC):
    BLOCK = "data"

    def output_files(self, paths: ResolvedPaths) -> dict[str, Path]:
        return {}


class HarmonizationStep(Step, ABC):
    BLOCK = "harmonization"

    def output_files(self, paths: ResolvedPaths) -> dict[str, Path]:
        return {}


class TrainingStep(Step, ABC):
    BLOCK = "training"

    @abstractmethod
    def determinism(self) -> bool | str:
        """Режим детерминизма для ``Trainer`` и ``provenance.yaml``: ``True`` или ``"warn"`` (правило 20)."""


class PerformanceStep(Step, ABC):
    BLOCK = "performance"


class ReportStep(Step, ABC):
    BLOCK = "report"


STEP_TYPES: dict[str, type[Step]] = {
    "data": DataStep,
    "harmonization": HarmonizationStep,
    "training": TrainingStep,
    "performance": PerformanceStep,
    "report": ReportStep,
}
