import pytest
import yaml

from experiment_management.config.checks import YAML_NULL
from experiment_management.config.yaml_reading import StrictSafeLoader, load_yaml

from .conftest import S


def test_strict_loader_is_safe_loader():
    assert issubclass(StrictSafeLoader, yaml.SafeLoader)


@pytest.mark.parametrize("written", ["", " null", " ~", " Null", " NULL"])
def test_null_forms_are_missing_parameter(written):
    data, violations = load_yaml(f"a:\n  b:{written}\n  c: 1\n")
    assert data == {"a": {"b": YAML_NULL, "c": 1}}
    assert len(violations) == 1
    text = str(violations[0])
    assert "пропущен параметр" in text and "a.b" in text and S(2) in text


def test_null_in_list_has_index_in_path():
    _, violations = load_yaml("a: [1, ~, 3]\n")
    assert [v.place for v in violations] == ["a[1]"]


def test_top_level_null_is_structural_1():
    _, violations = load_yaml("name:\n")
    assert violations[0].check == S(1)


def test_none_word_is_plain_string():
    data, violations = load_yaml("a: none\nb: [none]\n")
    assert data == {"a": "none", "b": ["none"]}
    assert violations == []


def test_duplicate_key_is_error_with_lines():
    data, violations = load_yaml("a:\n  b: 1\n  c: 2\n  b: 3\n")
    assert len(violations) == 1
    text = str(violations[0])
    assert "повторный ключ 'b'" in text and "строки 2 и 4" in text and "a.b" in text


def test_same_key_in_different_dicts_is_fine():
    _, violations = load_yaml("a: {x: 1}\nb: {x: 2}\n")
    assert violations == []


def test_all_violations_collected():
    _, violations = load_yaml("a: ~\nb:\nc: 1\nc: 2\n")
    assert len(violations) == 3


def test_empty_file():
    _, violations = load_yaml("")
    assert "файл конфига пуст" in str(violations[0])


def test_syntax_error_raises_yaml_error():
    with pytest.raises(yaml.YAMLError):
        load_yaml("a: [1, 2\n")
