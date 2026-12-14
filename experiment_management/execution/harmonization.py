"""Шаг гармонизации и гармонизаторы (правила 7, 8, 9).

Гармонизатор — обёртка с ``fit(records)`` (оценка параметров по снимкам
референса) и ``apply(image)`` (применение к одному одноканальному снимку,
``float32`` в [0, 1], до размножения каналов). Гармонизатор выбирается по имени
метода в реестре гармонизаторов; имена совпадают с реестром методов конфига.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from experiment_management.config.blocks import NoHarmonizationConfig

from .base import HarmonizationStep, RunContext
from .data import ImageRecord
from .registry import harmonization_steps, harmonizers


class Harmonizer(ABC):
    @abstractmethod
    def fit(self, records: list[ImageRecord]) -> None:
        """Оценивает параметры по снимкам референса (только часть training)."""

    @abstractmethod
    def apply(self, image: np.ndarray) -> np.ndarray:
        """Применяет параметры к одному одноканальному снимку ``(H, W)``."""


@harmonizers.register("none")
class NoneHarmonizer(Harmonizer):
    """Метод ``none``: ``fit`` ничего не делает, ``apply`` возвращает тот же снимок."""

    def fit(self, records: list[ImageRecord]) -> None:
        return None

    def apply(self, image: np.ndarray) -> np.ndarray:
        return image


@harmonization_steps.register("no_harmonization")
class NoHarmonizationStep(HarmonizationStep):
    """Заглушка: метод ``none`` ни к одной выборке не закрепляется, снимки не меняются."""

    config: NoHarmonizationConfig

    def run(self, ctx: RunContext) -> None:
        if ctx.data is None:
            raise RuntimeError("шаг гармонизации выполняется после шага данных")
        harmonizer = harmonizers.get(self.config.method)()
        harmonizer.fit([])
        # apply_to у заглушки нет: гармонизатор ни за одной выборкой не закрепляется.
        return None
