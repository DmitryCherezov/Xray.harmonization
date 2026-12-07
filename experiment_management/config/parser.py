"""``ConfigParser``: читает файл конфига и собирает проверенный ``ExperimentConfig``.

Порядок (диаграмма 4 в ``config_parsing.md``): чтение YAML, верхний уровень,
разбор каждого блока по имени из реестра блока, сборка ``ExperimentConfig``,
межблочные проверки. Нарушения собираются все. Межблочные проверки
выполняются, только если структурных нарушений нет: иначе сломанный блок
давал бы ложные межблочные нарушения.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from . import blocks as _blocks  # noqa: F401  регистрирует варианты блоков
from .blocks.base import BlockConfig, BlockContext
from .checks import INVALID, Reader, S3, is_null, p_experiment_name, p_str
from .errors import BLOCK_ORDER, Collector, ConfigError, structural
from .experiment_config import ExperimentConfig, cross_block_violations
from .registry import BLOCK_REGISTRIES, NameRegistry, UnknownNameError
from .seeds import read_seeds
from .yaml_reading import load_yaml

S1 = structural(1)
S2 = structural(2)


class ConfigParser:
    """Читает конфиг эксперимента; локальные папки ему не нужны."""

    def __init__(self) -> None:
        self._block_registries: dict[str, NameRegistry] = dict(BLOCK_REGISTRIES)

    def parse(self, path: str | Path) -> ExperimentConfig:
        path = Path(path)
        ck = Collector()
        raw = self._read_yaml(path, ck)
        if raw is INVALID:
            raise ConfigError(ck.violations, source=path)
        return self._parse_raw(raw, ck, source=path)

    # -----------------------------------------------------------------------

    def _read_yaml(self, path: Path, ck: Collector) -> Any:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            ck.add("", f"файл конфига не прочитан: {error}")
            return INVALID
        except UnicodeError as error:
            ck.add(
                "",
                f"файл конфига не прочитан: кодировка не UTF-8 ({error}); "
                "сохраните файл в кодировке UTF-8",
            )
            return INVALID
        try:
            data, violations = load_yaml(text)
        except yaml.YAMLError as error:
            ck.add("", f"ошибка синтаксиса YAML: {error}")
            return INVALID
        ck.extend(violations)
        return data

    def _parse_raw(self, raw: Any, ck: Collector | None = None, source: Path | None = None) -> ExperimentConfig:
        ck = ck if ck is not None else Collector()
        top = self._check_top_level(raw, ck)
        if top is INVALID:
            raise ConfigError(ck.violations, source=source)
        by_reference = "data" not in raw
        parsed: dict[str, Any] = {}
        for name in BLOCK_ORDER:
            if name in raw:
                parsed[name] = self._parse_block(name, raw[name], ck, by_reference)
        if ck.violations or any(value is INVALID for value in (*top.values(), *parsed.values())):
            raise ConfigError(ck.violations, source=source)
        config = ExperimentConfig(
            name=top["name"],
            description=top["description"],
            seeds=top["seeds"],
            **{name: parsed.get(name) for name in BLOCK_ORDER},
        )
        violations = cross_block_violations(config)
        if violations:
            raise ConfigError(violations, source=source)
        return config

    def _check_top_level(self, raw: Any, ck: Collector) -> dict | Any:
        """Структурная проверка 1: ``name``, ``description``, ``seeds``, лишние ключи."""
        reader = Reader.open(ck, raw, "", S1)
        if reader is None:
            return INVALID
        has_data = "data" in raw
        top = {
            "name": reader.req("name", p_experiment_name(S1), S1),
            "description": reader.req("description", p_str(S1), S1),
            "seeds": reader.cond(
                "seeds",
                read_seeds,
                has_data,
                "тогда и только тогда, когда в конфиге есть блок data",
                S1,
            ),
        }
        reader.mark(*BLOCK_ORDER)
        reader.finish(S1)
        return top

    def _parse_block(self, name: str, section: Any, ck: Collector, by_reference: bool) -> BlockConfig | Any:
        """Выбирает класс варианта по ``block_name`` и разбирает секцию."""
        if is_null(ck, section, name, S2):
            return INVALID
        if not isinstance(section, dict):
            ck.add(name, "секция блока должна быть словарём", S2)
            return INVALID
        if "block_name" not in section:
            ck.add(f"{name}.block_name", "пропущен параметр", S2)
            return INVALID
        block_name = p_str()(ck, section["block_name"], f"{name}.block_name")
        if block_name is INVALID:
            return INVALID
        try:
            cls = self._block_registries[name].get(block_name)
        except UnknownNameError as error:
            ck.add(f"{name}.block_name", str(error), S3)
            return INVALID
        return cls.read(ck, section, name, BlockContext(by_reference=by_reference))
