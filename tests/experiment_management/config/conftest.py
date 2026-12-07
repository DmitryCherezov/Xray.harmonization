"""Общие помощники тестов пакета конфига.

Негативные тесты берут валидную фикстуру, ломают в ней ровно одно правило и
проверяют, что ошибка одна и что в её тексте названы правило и место.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Callable

import pytest
import yaml

from experiment_management.config import ConfigError, ConfigParser, ExperimentConfig

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "configs"
VALID = FIXTURES / "valid"
INVALID = FIXTURES / "invalid"


def S(number: int) -> str:
    return f"структурная проверка {number}"


def X(number: int) -> str:
    return f"межблочная проверка {number}"


def load(name: str) -> dict:
    with open(VALID / f"{name}.yaml", encoding="utf-8") as stream:
        return yaml.safe_load(stream)


@pytest.fixture
def e1() -> dict:
    """Полный пример эксперимента 1 (отчёт experiment по своим запускам)."""
    return load("a1_e1_pean_tiny")


@pytest.fixture
def cmp() -> dict:
    """Полный пример отчёта comparison по ссылке."""
    return load("a1_e2_effusion_compare_a_b")


@pytest.fixture
def rich() -> dict:
    """Две выборки и копия, single_run, все необязательные ветки обучения."""
    return load("rich_copies_single_run")


@pytest.fixture
def ext() -> dict:
    """Внешняя модель, порог задан числом."""
    return load("external_model_fixed")


@pytest.fixture
def ref_exp() -> dict:
    """Отчёт experiment по ссылке."""
    return load("report_by_reference_experiment")


@pytest.fixture
def parse(tmp_path: Path) -> Callable[[Any], ExperimentConfig]:
    """Пишет словарь в YAML и читает его через ``ConfigParser.parse``."""

    def _parse(config: Any) -> ExperimentConfig:
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return ConfigParser().parse(path)

    return _parse


@pytest.fixture
def expect_error(parse: Callable[[Any], ExperimentConfig]) -> Callable[..., ConfigError]:
    """Ожидает ``ConfigError``; все фрагменты есть в тексте; по умолчанию нарушение одно."""

    def _expect(config: Any, *fragments: str, count: int | None = 1) -> ConfigError:
        with pytest.raises(ConfigError) as info:
            parse(config)
        text = str(info.value)
        for fragment in fragments:
            assert fragment in text, f"нет фрагмента {fragment!r} в:\n{text}"
        if count is not None:
            assert len(info.value.violations) == count, text
        return info.value

    return _expect


def deep(config: dict) -> dict:
    return copy.deepcopy(config)


def section(config: dict, name: str) -> dict:
    """Раздел отчёта по имени."""
    for item in config["report"]["sections"]:
        if item["name"] == name:
            return item
    raise KeyError(name)
