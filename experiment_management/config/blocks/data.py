"""Блок данных: вариант ``png_classification_cohort``; общий класс ``DataSelection``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from ..allowed_values import PARTS, PNG_IMAGE_FORMATS
from ..checks import (
    INVALID,
    S3,
    Reader,
    check_case_collisions,
    check_short_name,
    is_null,
    p_choice,
    p_list,
    p_mapping,
    p_str,
)
from ..errors import Collector
from ..registry import data_blocks
from .base import BlockContext, DataConfig, build


@dataclass(frozen=True)
class DatasetRef:
    """Готовая выборка: имя в каталоге, задача, версия."""

    dataset: str
    task: str
    dataset_version: str

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        fields = build(
            {
                "dataset": reader.req("dataset", p_str()),
                "task": reader.req("task", p_str()),
                "dataset_version": reader.req("dataset_version", p_str()),
            }
        )
        reader.finish()
        return INVALID if fields is INVALID else cls(**fields)

    def to_dict(self) -> dict:
        return {"dataset": self.dataset, "task": self.task, "dataset_version": self.dataset_version}


def p_parts(ck: Collector, value: Any, place: str) -> Any:
    """Части выборки: непустой список без повторов из ``training``, ``validation``, ``test``."""
    if is_null(ck, value, place):
        return INVALID
    if isinstance(value, list) and not value:
        ck.add(place, f"список частей не может быть пустым, допустимы: {', '.join(PARTS)}", S3)
        return INVALID
    return p_list(p_choice(PARTS), unique=True)(ck, value, place)


@dataclass(frozen=True)
class DataSelection:
    """Выборка по короткому имени и её части: элемент ``train_on``, ``validate_on``."""

    data: str
    parts: list[str]

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        fields = build({"data": reader.req("data", p_str()), "parts": reader.req("parts", p_parts)})
        reader.finish()
        return INVALID if fields is INVALID else cls(**fields)

    def to_dict(self) -> dict:
        return {"data": self.data, "parts": list(self.parts)}


def p_selections(*, nonempty: bool) -> Any:
    return p_list(DataSelection.read, nonempty=nonempty)


def selection_parts(selections: list[DataSelection]) -> dict[str, set[str]]:
    """Короткое имя выборки → объединение частей по всем записям."""
    parts: dict[str, set[str]] = {}
    for selection in selections:
        parts.setdefault(selection.data, set()).update(selection.parts)
    return parts


NAME = "png_classification_cohort"


def _datasets(ck: Collector, value: Any, place: str) -> Any:
    result = p_mapping(DatasetRef.read, nonempty=True, key_check=check_short_name)(ck, value, place)
    if isinstance(value, dict) and not check_case_collisions(ck, value.keys(), place):
        return INVALID
    return result


@data_blocks.register(NAME)
@dataclass(frozen=True)
class PngClassificationCohortDataConfig(DataConfig):
    """Готовые PNG-выборки классификации под короткими именами."""

    image_format: str
    datasets: dict[str, DatasetRef]

    NAME: ClassVar[str] = NAME

    @classmethod
    def _read_fields(cls, ck: Collector, reader: Reader, context: BlockContext) -> Any:
        return build(
            {
                "image_format": reader.req("image_format", p_choice(PNG_IMAGE_FORMATS)),
                "datasets": reader.req("datasets", _datasets),
            }
        )

    def _fields_to_dict(self) -> dict:
        return {
            "image_format": self.image_format,
            "datasets": {name: ref.to_dict() for name, ref in self.datasets.items()},
        }


__all__ = [
    "DatasetRef",
    "DataSelection",
    "PngClassificationCohortDataConfig",
    "p_parts",
    "p_selections",
    "selection_parts",
]
