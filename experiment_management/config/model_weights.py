"""Таблица «архитектура → допустимые начальные веса» (межблочная проверка 5).

Пакет конфига не импортирует torch, поэтому имена архитектур продублированы
здесь; тест ``test_model_weights.py`` сверяет их с ``utils.models.ModelCatalog``.
"""

from __future__ import annotations

_PEAN = ("pean_tiny", "pean_small", "pean_medium", "pean_large", "pean_xlarge")
_PEAN_RESNET = (
    "pean_resnet18",
    "pean_resnet34",
    "pean_resnet50",
    "pean_resnet101",
    "pean_resnet152",
    "pean_resnext50_32x4d",
    "pean_resnext101_32x8d",
    "pean_wide_resnet50_2",
    "pean_wide_resnet101_2",
)

ARCHITECTURE_WEIGHTS: dict[str, frozenset[str]] = {
    **{name: frozenset({"scratch"}) for name in _PEAN},
    **{name: frozenset({"scratch", "imagenet"}) for name in _PEAN_RESNET},
}


def architectures() -> list[str]:
    return sorted(ARCHITECTURE_WEIGHTS)
