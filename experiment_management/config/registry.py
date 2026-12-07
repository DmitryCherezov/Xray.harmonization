"""Реестры по имени: девять независимых экземпляров ``NameRegistry``.

По имени реестр выдаёт класс параметров. Реализации шагов регистрируются под
теми же именами в пакете выполнения (два реестра с общим ключом).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T", bound=type)


class UnknownNameError(LookupError):
    """Имени нет в реестре; текст называет доступные имена."""


class NameRegistry:
    """Реестр «имя → класс параметров»."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self._names: dict[str, type] = {}

    def register(self, name: str) -> Callable[[T], T]:
        """Декоратор: регистрирует класс под именем ``name``."""

        def decorator(cls: T) -> T:
            if name in self._names:
                raise ValueError(f"{self.kind}: имя {name} уже зарегистрировано")
            self._names[name] = cls
            return cls

        return decorator

    def get(self, name: str) -> type:
        try:
            return self._names[name]
        except KeyError:
            available = ", ".join(self.available_names())
            raise UnknownNameError(
                f"{self.kind}: имя {name} не найдено, есть: {available}"
            ) from None

    def available_names(self) -> list[str]:
        return sorted(self._names)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name in self._names

    def __repr__(self) -> str:
        return f"NameRegistry({self.kind!r}, {self.available_names()})"


# Пять реестров блоков, по одному на блок.
data_blocks = NameRegistry("блок data")
harmonization_blocks = NameRegistry("блок harmonization")
training_blocks = NameRegistry("блок training")
performance_blocks = NameRegistry("блок performance")
report_blocks = NameRegistry("блок report")

# Четыре реестра внутри блоков.
harmonization_methods = NameRegistry("метод гармонизации")
augmentations = NameRegistry("аугментация")
report_types = NameRegistry("вид отчёта")
report_sections = NameRegistry("раздел отчёта")

BLOCK_REGISTRIES: dict[str, NameRegistry] = {
    "data": data_blocks,
    "harmonization": harmonization_blocks,
    "training": training_blocks,
    "performance": performance_blocks,
    "report": report_blocks,
}

ALL_REGISTRIES: tuple[NameRegistry, ...] = (
    *BLOCK_REGISTRIES.values(),
    harmonization_methods,
    augmentations,
    report_types,
    report_sections,
)
