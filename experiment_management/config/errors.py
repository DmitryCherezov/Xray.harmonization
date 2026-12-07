"""Ошибка чтения конфига со списком всех найденных нарушений."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

BLOCK_ORDER: tuple[str, ...] = ("data", "harmonization", "training", "performance", "report")


def structural(number: int) -> str:
    """Подпись структурной проверки из дизайна."""
    return f"структурная проверка {number}"


def cross_block(number: int) -> str:
    """Подпись межблочной проверки из дизайна."""
    return f"межблочная проверка {number}"


YAML_RULE = "правило чтения YAML"


@dataclass(frozen=True)
class Violation:
    """Одно нарушение.

    ``place`` — путь к параметру от корня конфига (``training.scheduler.patience``);
    пустая строка означает конфиг целиком. ``check`` — нарушенное правило
    (например, «межблочная проверка 11»), если оно есть в дизайне.
    """

    place: str
    message: str
    check: str | None = None

    def location(self) -> str:
        head, _, rest = self.place.partition(".")
        block, bracket, tail = head.partition("[")
        if block in BLOCK_ORDER:
            inner = (bracket + tail if bracket else "") + ("." + rest if rest else "")
            inner = inner.lstrip(".")
            return f"блок {block}" + (f", {inner}" if inner else "")
        if self.place:
            return f"верхний уровень, {self.place}"
        return "конфиг"

    def __str__(self) -> str:
        tail = f" ({self.check})" if self.check else ""
        return f"{self.location()}: {self.message}{tail}"


class Collector:
    """Копит нарушения, чтобы выдать их все одной ошибкой."""

    def __init__(self) -> None:
        self.violations: list[Violation] = []

    def add(self, place: str, message: str, check: str | None = None) -> None:
        self.violations.append(Violation(place, message, check))

    def extend(self, violations: Iterable[Violation]) -> None:
        self.violations.extend(violations)

    def __len__(self) -> int:
        return len(self.violations)


class ConfigError(Exception):
    """Конфиг не прочитан; ``violations`` содержит все найденные нарушения."""

    def __init__(self, violations: Iterable[Violation], source: str | Path | None = None) -> None:
        self.violations: tuple[Violation, ...] = tuple(violations)
        self.source = source
        head = f"конфиг {source} не прочитан" if source is not None else "конфиг не прочитан"
        lines = [f"{head}, нарушений: {len(self.violations)}"]
        lines += [f"  - {violation}" for violation in self.violations]
        super().__init__("\n".join(lines))
