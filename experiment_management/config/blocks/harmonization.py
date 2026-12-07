"""Блок гармонизации: заглушка ``no_harmonization`` с единственным методом ``none``.

Вариант с настоящими методами (``population_harmonization``: ``apply`` со списком
``{method, fit_on, apply_to}``) не реализован: параметры методов не решены.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from ..checks import INVALID, S3, Reader, p_str
from ..errors import Collector
from ..registry import UnknownNameError, harmonization_blocks, harmonization_methods
from .base import BlockContext, HarmonizationConfig, build
from .refs import SelectionRef


@harmonization_methods.register("none")
@dataclass(frozen=True)
class NoneHarmonizationMethod:
    """Метод ``none``: снимки передаются без изменений; параметров нет."""


def p_method(ck: Collector, value: Any, place: str) -> Any:
    name = p_str()(ck, value, place)
    if name is INVALID:
        return INVALID
    try:
        harmonization_methods.get(name)
    except UnknownNameError as error:
        ck.add(place, str(error), S3)
        return INVALID
    return name


NAME = "no_harmonization"


@harmonization_blocks.register(NAME)
@dataclass(frozen=True)
class NoHarmonizationConfig(HarmonizationConfig):
    """Заглушка: пока есть только ``method: none``."""

    method: str

    NAME: ClassVar[str] = NAME

    @classmethod
    def _read_fields(cls, ck: Collector, reader: Reader, context: BlockContext) -> Any:
        return build({"method": reader.req("method", p_method)})

    def selections(self) -> list[SelectionRef]:
        return []  # без fit_on / apply_to: снимки не меняются

    def _fields_to_dict(self) -> dict:
        return {"method": self.method}
