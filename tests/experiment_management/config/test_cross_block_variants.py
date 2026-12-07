"""Межблочные проверки работают для любого варианта блока, а не только для первых (ревью, 2.4).

Каждый вариант блока подменяется заглушкой: другой класс того же абстрактного
типа, зарегистрированный под другим именем, с единственным полем ``spec``
(настоящий разобранный блок). Поля первого варианта у заглушки не видны,
поэтому проверка, которая читает их напрямую или через ``isinstance``,
на заглушке не сработает. Методы, которые межблочные проверки вызывают
у абстрактных типов, заглушка передаёт в ``spec``.

Все негативные тесты из ``test_consistency.py`` повторяются здесь на заглушках.
"""

from __future__ import annotations

import ast
import inspect
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import pytest
import yaml

from experiment_management.config import ConfigParser, ExperimentConfig
from experiment_management.config.blocks import (
    DataConfig,
    HarmonizationConfig,
    LogitsPerformanceConfig,
    NoHarmonizationConfig,
    PerformanceConfig,
    PngBinaryClassificationReportConfig,
    PngClassificationCohortDataConfig,
    PngPeanBinaryClassificationTrainingConfig,
    ReportConfig,
    TrainingConfig,
)
from experiment_management.config.checks import INVALID
from experiment_management.config.registry import ALL_REGISTRIES, BLOCK_REGISTRIES

from . import test_consistency as _consistency
from .conftest import VALID

_BASES = (DataConfig, HarmonizationConfig, TrainingConfig, PerformanceConfig, ReportConfig)
_REAL = (
    PngClassificationCohortDataConfig,
    NoHarmonizationConfig,
    PngPeanBinaryClassificationTrainingConfig,
    LogitsPerformanceConfig,
    PngBinaryClassificationReportConfig,
)
_OWN_METHODS = {"_read_fields", "_fields_to_dict"}


def _delegate(method: str) -> Callable[..., Any]:
    def call(self: Any, *args: Any, **kwargs: Any) -> Any:
        return getattr(self.spec, method)(*args, **kwargs)

    call.__name__ = method
    return call


def _make_stub(real: type) -> type:
    """Заглушка-вариант того же абстрактного типа, что ``real``, под именем ``stub_<имя>``."""
    base = next(b for b in _BASES if issubclass(real, b))

    def _read_fields(cls: type, ck: Any, reader: Any, context: Any) -> Any:
        fields = real._read_fields(ck, reader, context)
        if fields is INVALID:
            return INVALID
        return {"spec": real(block_name=real.NAME, **fields)}

    namespace: dict[str, Any] = {
        "__annotations__": {"spec": "Any"},
        "__module__": __name__,
        "NAME": f"stub_{real.NAME}",
        "_read_fields": classmethod(_read_fields),
        "_fields_to_dict": lambda self: self.spec._fields_to_dict(),
    }
    for method in base.__abstractmethods__ - _OWN_METHODS:
        namespace[method] = _delegate(method)
    return dataclass(frozen=True)(type(f"Stub{real.__name__}", (base,), namespace))


STUBS: dict[str, type] = {real.BLOCK: _make_stub(real) for real in _REAL}


@pytest.fixture(autouse=True)
def _register_stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    for block, stub in STUBS.items():
        monkeypatch.setitem(BLOCK_REGISTRIES[block]._names, stub.NAME, stub)


def _to_stubs(config: Any) -> Any:
    if not isinstance(config, dict):
        return config
    result = dict(config)
    for block, stub in STUBS.items():
        section = result.get(block)
        if isinstance(section, dict) and section.get("block_name") == stub.NAME.removeprefix("stub_"):
            result[block] = {**section, "block_name": stub.NAME}
    return result


@pytest.fixture
def parse(tmp_path: Path) -> Callable[[Any], ExperimentConfig]:
    """Как ``parse`` из conftest, но каждый блок заменён заглушкой."""

    def _parse(config: Any) -> ExperimentConfig:
        path = tmp_path / "config.yaml"
        text = yaml.safe_dump(_to_stubs(config), allow_unicode=True, sort_keys=False)
        path.write_text(text, encoding="utf-8")
        return ConfigParser().parse(path)

    return _parse


# Негативные тесты межблочных проверок, повторённые на заглушках. ``expect_error``
# из conftest берёт ``parse`` отсюда.
for _name, _test in vars(_consistency).items():
    if _name.startswith("test_") and "expect_error" in inspect.signature(_test).parameters:
        globals()[f"{_name}__on_stubs"] = _test


@pytest.mark.parametrize("path", sorted(VALID.glob("*.yaml")), ids=lambda p: p.stem)
def test_valid_fixture_reads_with_stub_blocks(path, parse):
    with open(path, encoding="utf-8") as stream:
        raw = yaml.safe_load(stream)
    config = parse(raw)
    for block, stub in STUBS.items():
        if block in raw:
            assert isinstance(getattr(config, block), stub)


def test_every_registered_class_is_concrete():
    """Новый вариант без методов, которые вызывают межблочные проверки, не создаётся."""
    for registry in ALL_REGISTRIES:
        for name in registry.available_names():
            cls = registry.get(name)
            assert not inspect.isabstract(cls), f"{registry.kind}: {name} не реализует {sorted(cls.__abstractmethods__)}"


def test_block_bases_declare_check_methods():
    """У каждого абстрактного типа блока есть методы для межблочных проверок, кроме разбора."""
    for base in _BASES:
        assert base.__abstractmethods__ - _OWN_METHODS, f"{base.__name__}: нет абстрактных методов для проверок"


def test_cross_block_checks_import_no_variant():
    """Межблочные проверки знают только абстрактные типы блоков, а не модули вариантов."""
    import experiment_management.config.experiment_config as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    variant_modules = {"data", "harmonization", "training", "performance", "report"}
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            parts = node.module.split(".")
            if "blocks" in parts:
                imported.update(parts[parts.index("blocks") + 1 :])
            if node.module == "blocks":
                imported.update(alias.name for alias in node.names)
    assert not imported & variant_modules, sorted(imported & variant_modules)
