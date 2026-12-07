"""Строгое чтение YAML: пустое значение и повторный ключ являются ошибками.

PyYAML по умолчанию превращает ``null``, ``~`` и пустое значение в ``None`` и
молча берёт последнее значение повторного ключа. ``StrictSafeLoader`` сначала
обходит дерево узлов и записывает все такие места с путём, затем строит данные.
Пустые значения заменяются маркером ``YAML_NULL``: при дальнейшем чтении они
считаются уже записанными нарушениями и второй раз не сообщаются.
Слово ``none`` остаётся обычной строкой.
"""

from __future__ import annotations

from typing import Any

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from .checks import MISSING_MESSAGE, YAML_NULL, index, join
from .errors import YAML_RULE, Violation, structural

NULL_TAG = "tag:yaml.org,2002:null"
_TOP_LEVEL_FIELDS = ("name", "description", "seeds")


def _null_check(path: str) -> str:
    head = path.partition(".")[0].partition("[")[0]
    return structural(1) if head in _TOP_LEVEL_FIELDS or not path else structural(2)


class StrictSafeLoader(yaml.SafeLoader):
    """``yaml.SafeLoader`` с поиском пустых значений и повторных ключей."""

    def load_checked(self) -> tuple[Any, list[Violation]]:
        """Читает один документ; возвращает данные и найденные нарушения."""
        node = self.get_single_node()
        if node is None:
            return YAML_NULL, [Violation("", "файл конфига пуст", structural(1))]
        violations: list[Violation] = []
        self._inspect(node, "", violations)
        data = self.construct_document(node)
        return _replace_nulls(data), violations

    def _inspect(self, node: Node, path: str, out: list[Violation]) -> None:
        if isinstance(node, ScalarNode):
            if node.tag == NULL_TAG:
                out.append(
                    Violation(
                        path,
                        f"{MISSING_MESSAGE}: пустое значение YAML (null, ~ или ничего после двоеточия), "
                        f"строка {node.start_mark.line + 1}",
                        _null_check(path),
                    )
                )
        elif isinstance(node, SequenceNode):
            for i, item in enumerate(node.value):
                self._inspect(item, index(path, i), out)
        elif isinstance(node, MappingNode):
            seen: dict[tuple[str, str], int] = {}
            for key_node, value_node in node.value:
                if isinstance(key_node, ScalarNode):
                    key_text = key_node.value
                    ident = (key_node.tag, key_node.value)
                    line = key_node.start_mark.line + 1
                    if ident in seen:
                        out.append(
                            Violation(
                                join(path, key_text),
                                f"повторный ключ '{key_text}' в одном словаре (строки {seen[ident]} и {line})",
                                YAML_RULE,
                            )
                        )
                    else:
                        seen[ident] = line
                else:
                    key_text = "<составной ключ>"
                self._inspect(value_node, join(path, key_text), out)


def _replace_nulls(value: Any) -> Any:
    if value is None:
        return YAML_NULL
    if isinstance(value, dict):
        return {key: _replace_nulls(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace_nulls(item) for item in value]
    return value


def load_yaml(text: str) -> tuple[Any, list[Violation]]:
    """Читает текст YAML. Синтаксическая ошибка поднимается как ``yaml.YAMLError``."""
    loader = StrictSafeLoader(text)
    try:
        return loader.load_checked()
    finally:
        loader.dispose()
