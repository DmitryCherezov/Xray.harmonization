"""Что межблочные проверки узнают о блоках: ссылки на выборки, группы, теги и модели.

Эти типы возвращают абстрактные методы блоков (``blocks/base.py``). Межблочные
проверки работают только с ними и не знают полей конкретных вариантов, поэтому
новый вариант блока проверяется так же, как первый.

``place`` — путь от корня конфига для текста нарушения (``training.train_on[0]``).
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class SelectionRef:
    """Ссылка на выборку по короткому имени и её части (``train_on``, ``fit_on`` …)."""

    place: str
    data: str
    parts: tuple[str, ...]


@dataclass(frozen=True)
class GroupRef:
    """Группа отчёта: эксперимент (в отчёте по ссылке), выборка, части."""

    experiment: str | None
    data: str
    parts: tuple[str, ...]


@dataclass(frozen=True)
class TagRef:
    """Ссылка на тег группы отчёта из раздела."""

    place: str
    tag: str


@dataclass(frozen=True)
class ModelRef:
    """Модель не из этого конфига: ``kind`` — ``experiment`` или ``external``."""

    kind: str
    name: str


@dataclass(frozen=True)
class CatalogDatasetRef:
    """Выборка в каталоге: имя, задача, версия (папка ``<task>/<dataset_version>/seed_<N>``).

    Нужна склейке путей и проверке на машине 1.
    """

    dataset: str
    task: str
    dataset_version: str


@dataclass(frozen=True)
class ArchitectureRef:
    """Архитектура модели и начальные веса (межблочная проверка 5)."""

    name: str
    weights: str


DatasetSource = Hashable
"""Ключ источника выборки: у копий одной выборки ключи равны (межблочная проверка 9)."""


def parts_by_data(selections: Iterable[SelectionRef]) -> dict[str, set[str]]:
    """Короткое имя выборки → объединение частей по всем ссылкам."""
    parts: dict[str, set[str]] = {}
    for selection in selections:
        parts.setdefault(selection.data, set()).update(selection.parts)
    return parts
