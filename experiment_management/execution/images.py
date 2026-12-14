"""Чтение снимка в тензор в порядке правила 9.

чтение файла → ``apply`` гармонизатора (только у гармонизированной выборки) →
размножение каналов до ``model.in_channels`` → аугментация (только при обучении) →
тензор → ``input_normalization``.

Снимок читается как 8-битный серый PNG (режим ``L``) и переводится в ``float32``
в [0, 1] (как ``ToTensor`` прототипа). Другие режимы PNG — ошибка, а не тихое
преобразование.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import torch

from experiment_management.config.blocks import InputNormalization

from .data import ImageRecord, LoadedData

# (тензор, индекс снимка в списке, эпоха) → тензор
Augment = Callable[[torch.Tensor, int, int], torch.Tensor]


def read_grayscale(path: Path) -> np.ndarray:
    """Одноканальный снимок ``(H, W)`` ``float32`` в [0, 1]."""
    from PIL import Image

    with Image.open(path) as image:
        if image.mode != "L":
            raise ValueError(f"снимок {path}: режим PNG {image.mode!r}, ожидался 8-битный серый 'L'")
        array = np.asarray(image, dtype=np.uint8)
    return array.astype(np.float32) / 255.0


class ImagePipeline:
    """Снимок → тензор ``(C, H, W)``; все параметры задаются явно (правило 14)."""

    def __init__(
        self,
        data: LoadedData,
        in_channels: int,
        normalization: InputNormalization,
        augment: Augment | None,
    ) -> None:
        if in_channels not in (1, 3):
            raise ValueError(f"in_channels: 1 или 3, указано {in_channels}")
        self.data = data
        self.in_channels = in_channels
        self.normalization = normalization
        self.augment = augment
        if normalization.kind == "none":
            self._mean = self._std = None
        else:
            self._mean = torch.tensor(normalization.mean, dtype=torch.float32).reshape(-1, 1, 1)
            self._std = torch.tensor(normalization.std, dtype=torch.float32).reshape(-1, 1, 1)
            if self._mean.shape[0] != in_channels:
                raise ValueError("длина mean/std не равна in_channels")

    def __call__(self, record: ImageRecord, index: int, epoch: int) -> torch.Tensor:
        image = read_grayscale(record.file)
        harmonizer = self.data.harmonizer_of(record.dataset)
        if harmonizer is not None:
            image = harmonizer.apply(image)
            if image.ndim != 2:
                raise ValueError(f"гармонизатор вернул снимок формы {image.shape}, ожидался (H, W)")
        tensor = torch.from_numpy(np.ascontiguousarray(image, dtype=np.float32)).unsqueeze(0)
        tensor = tensor.expand(self.in_channels, -1, -1).clone()
        if self.augment is not None:
            tensor = self.augment(tensor, index, epoch)
        if self._mean is not None:
            tensor = (tensor - self._mean) / self._std
        return tensor
