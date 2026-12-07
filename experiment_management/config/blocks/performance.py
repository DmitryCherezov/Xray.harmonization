"""Блок производительности: вариант ``logits``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from ..allowed_values import MODEL_SOURCE_KINDS
from ..checks import INVALID, Reader, p_choice, p_experiment_name, p_external_model_name
from ..errors import Collector
from ..registry import performance_blocks
from .base import BlockContext, PerformanceConfig, build
from .refs import ModelRef


@dataclass(frozen=True)
class ModelSource:
    """Модель не из этого конфига: ``{kind: experiment, name}`` или ``{kind: external, name}``."""

    kind: str
    name: str

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        kind = reader.req("kind", p_choice(MODEL_SOURCE_KINDS))
        name_parse = p_experiment_name() if kind == "experiment" else p_external_model_name()
        name = reader.req("name", name_parse)
        reader.finish()
        fields = build({"kind": kind, "name": name})
        return INVALID if fields is INVALID else cls(**fields)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "name": self.name}


NAME = "logits"


@performance_blocks.register(NAME)
@dataclass(frozen=True)
class LogitsPerformanceConfig(PerformanceConfig):
    """Logit по каждому снимку всех выборок и частей.

    ``model`` пишется, только если в конфиге нет блока обучения (межблочная проверка 2).
    """

    model: ModelSource | None

    NAME: ClassVar[str] = NAME

    @classmethod
    def _read_fields(cls, ck: Collector, reader: Reader, context: BlockContext) -> Any:
        return build({"model": reader.opt("model", ModelSource.read)})

    def model_ref(self) -> ModelRef | None:
        return None if self.model is None else ModelRef(kind=self.model.kind, name=self.model.name)

    def _fields_to_dict(self) -> dict:
        return {} if self.model is None else {"model": self.model.to_dict()}
