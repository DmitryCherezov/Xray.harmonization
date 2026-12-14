"""Общий предок блоков и пять абстрактных типов блоков."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

from ..checks import INVALID, Reader, S3, p_str
from ..errors import Collector, ConfigError
from .refs import (
    ArchitectureRef,
    CatalogDatasetRef,
    DatasetSource,
    GroupRef,
    ModelRef,
    SelectionRef,
    TagRef,
)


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


# Абстрактные типы блоков. Межблочные проверки читают блок только через методы
# ниже, а не через поля варианта: новый вариант (DICOM, гармонизация с методами)
# без этих методов не создастся, и проверки не пропустятся молча. Если проверка
# к варианту не относится, метод явно возвращает ``[]`` или ``None``.


@dataclass(frozen=True)
class DataConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "data"

    @abstractmethod
    def dataset_sources(self) -> Mapping[str, DatasetSource]:
        """Короткое имя выборки → ключ источника; у копий одной выборки ключи равны.

        Проверки 3, 8, 9.
        """

    @abstractmethod
    def catalog_datasets(self) -> Mapping[str, CatalogDatasetRef]:
        """Короткое имя выборки → выборка в каталоге; склейка путей и проверка на машине 1."""


@dataclass(frozen=True)
class HarmonizationConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "harmonization"

    @abstractmethod
    def selections(self) -> list[SelectionRef]:
        """Все ссылки на выборки (``fit_on``, ``apply_to``); проверки 3 и 10."""


@dataclass(frozen=True)
class TrainingConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "training"

    @abstractmethod
    def train_selections(self) -> list[SelectionRef]:
        """Данные обучения (``train_on``); проверки 3, 4, 11."""

    @abstractmethod
    def validation_selections(self) -> list[SelectionRef]:
        """Проверочные данные (``validate_on``); проверки 3, 4."""

    @abstractmethod
    def stopping_monitor(self) -> tuple[str, str] | None:
        """(место, метрика остановки) или ``None``, если остановки по метрике нет; проверка 4."""

    @abstractmethod
    def architecture(self) -> ArchitectureRef | None:
        """Архитектура и начальные веса; ``None`` — проверка 5 не применяется."""


@dataclass(frozen=True)
class PerformanceConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "performance"

    @abstractmethod
    def model_ref(self) -> ModelRef | None:
        """Модель не из этого конфига или ``None``; проверки 2 и 12."""


@dataclass(frozen=True)
class ReportConfig(BlockConfig, ABC):
    BLOCK: ClassVar[str] = "report"

    @abstractmethod
    def report_type_name(self) -> str:
        """Вид отчёта (``single_run``, ``experiment``, ``comparison``); проверки 1, 7."""

    @abstractmethod
    def report_scope(self) -> str:
        """Где строится отчёт: ``run`` — шаг запуска, ``experiment`` — менеджер после запусков (правило 11)."""

    @abstractmethod
    def referenced_experiments(self) -> dict[str, str] | None:
        """Короткое имя → имя эксперимента в отчёте по ссылке; ``None`` — отчёт по своим запускам."""

    @abstractmethod
    def group_refs(self) -> dict[str, GroupRef]:
        """Тег → группа; проверки 3, 6, 11."""

    @abstractmethod
    def group_tag_refs(self) -> list[TagRef]:
        """Ссылки на теги групп из разделов отчёта; проверка 6."""

    @abstractmethod
    def threshold_rule(self) -> str:
        """Правило порога (``youden``, ``fixed``); проверки 11, 12."""

    @abstractmethod
    def threshold_chosen_on(self) -> str | dict[str, str] | None:
        """Тег группы выбора порога, словарь «эксперимент → тег» или ``None``; проверки 6, 11."""


def build(fields: dict) -> dict | Any:
    """``INVALID``, если хоть одно поле не прочитано."""
    return INVALID if any(value is INVALID for value in fields.values()) else fields
