"""Общий предок блоков и пять абстрактных типов блоков."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

from ..checks import INVALID, Reader, S3, p_str
from ..errors import Collector, ConfigError


@dataclass(frozen=True)
class BlockContext:
    """Что парсер знает о конфиге при разборе секции блока.

    ``by_reference``: в конфиге нет блока ``data`` (отчёт по ссылке);
    ``None`` — неизвестно (``from_dict`` вызван напрямую), тогда отчёт
    определяет вид по наличию ``experiments``.
    """

    by_reference: bool | None = None


@dataclass(frozen=True)
class BlockConfig(ABC):
    """Абстрактный общий предок всех блоков."""

    block_name: str

    BLOCK: ClassVar[str] = ""
    """Ключ блока в конфиге (``data``, ``training``, …)."""
    NAME: ClassVar[str] = ""
    """Имя варианта (``block_name``), под которым класс зарегистрирован."""

    @classmethod
    def from_dict(cls, section: dict) -> BlockConfig:
        """Разбирает и проверяет секцию; при нарушениях ``ConfigError`` со всеми ними."""
        ck = Collector()
        result = cls.read(ck, section, cls.BLOCK, BlockContext())
        if ck.violations or result is INVALID:
            raise ConfigError(ck.violations)
        return result

    @classmethod
    def read(cls, ck: Collector, section: Any, place: str, context: BlockContext) -> Any:
        """Разбор секции с записью нарушений в ``ck``; возвращает объект или ``INVALID``."""
        reader = Reader.open(ck, section, place)
        if reader is None:
            return INVALID
        block_name = reader.req("block_name", p_str())
        if block_name is not INVALID and block_name != cls.NAME:
            ck.add(reader.at("block_name"), f"класс {cls.__name__} читает только вариант {cls.NAME}", S3)
            block_name = INVALID
        fields = cls._read_fields(ck, reader, context)
        reader.finish()
        if block_name is INVALID or fields is INVALID:
            return INVALID
        return cls(block_name=block_name, **fields)

    @classmethod
    @abstractmethod
    def _read_fields(cls, ck: Collector, reader: Reader, context: BlockContext) -> dict | Any:
        """Поля варианта или ``INVALID``."""

    @abstractmethod
    def _fields_to_dict(self) -> dict:
        """Параметры варианта без ``block_name``."""

    def to_dict(self) -> dict:
        return {"block_name": self.block_name, **self._fields_to_dict()}


@dataclass(frozen=True)
class DataConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "data"


@dataclass(frozen=True)
class HarmonizationConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "harmonization"


@dataclass(frozen=True)
class TrainingConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "training"


@dataclass(frozen=True)
class PerformanceConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "performance"


@dataclass(frozen=True)
class ReportConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "report"


def build(fields: dict) -> dict | Any:
    """``INVALID``, если хоть одно поле не прочитано."""
    return INVALID if any(value is INVALID for value in fields.values()) else fields
