"""Структурная проверка 1 (верхний уровень и seeds) и непустые списки сидов (проверка 7)."""

import pytest

from .conftest import S


def test_structural_1_name_required(e1, expect_error):
    del e1["name"]
    expect_error(e1, "верхний уровень, name: пропущен параметр", S(1))


def test_structural_1_description_required(e1, expect_error):
    del e1["description"]
    expect_error(e1, "верхний уровень, description: пропущен параметр", S(1))


def test_structural_1_description_not_empty(e1, expect_error):
    e1["description"] = "  "
    expect_error(e1, "description", S(1))


def test_structural_1_extra_top_level_key(e1, expect_error):
    e1["owner"] = "me"
    expect_error(e1, "верхний уровень, owner: лишний ключ", S(1))


@pytest.mark.parametrize("name", ["A1_e1", "a1-e1", "a1 e1", "a1.e1", "эксп"])
def test_structural_1_name_pattern(e1, expect_error, name):
    e1["name"] = name
    expect_error(e1, "верхний уровень, name", "[a-z0-9_]+", S(1))


def test_structural_1_name_not_string(e1, expect_error):
    e1["name"] = 123
    expect_error(e1, "name", S(1))


def test_structural_1_name_length(e1, parse, expect_error):
    e1["name"] = "a" * 64
    assert parse(e1).name == "a" * 64
    e1["name"] = "a" * 65
    expect_error(e1, "длина 65 больше 64", S(1))


def test_structural_1_seeds_required_with_data(e1, expect_error):
    del e1["seeds"]
    expect_error(e1, "верхний уровень, seeds: пропущен параметр", "есть блок data", S(1))


def test_structural_1_seeds_forbidden_without_data(cmp, expect_error):
    cmp["seeds"] = {"dataset": {"A": [1]}, "training": [1]}
    expect_error(cmp, "верхний уровень, seeds: параметр писать нельзя", S(1))


def test_structural_1_seeds_extra_key(e1, expect_error):
    e1["seeds"]["split"] = [1]
    expect_error(e1, "seeds.split: лишний ключ", S(1))


def test_structural_1_seeds_missing_key(e1, expect_error):
    del e1["seeds"]["training"]
    expect_error(e1, "seeds.training: пропущен параметр", S(1))


def test_structural_1_training_seeds_no_repeats(e1, expect_error):
    e1["seeds"]["training"] = [42, 7, 42]
    expect_error(e1, "seeds.training", "сиды обучения повторяются: 42", S(1))


@pytest.mark.parametrize("seed", ["42", True, 4.2])
def test_structural_1_training_seeds_integers(e1, expect_error, seed):
    e1["seeds"]["training"] = [seed]
    expect_error(e1, "seeds.training[0]", "целым числом", S(1))


def test_structural_1_seeds_not_negative(e1, expect_error):
    e1["seeds"]["dataset"]["main"][0] = -1
    expect_error(e1, "seeds.dataset.main[0]", "не меньше 0", S(1))


def test_structural_1_dataset_lists_same_length(rich, expect_error):
    rich["seeds"]["dataset"]["A"] = [3, 5]
    expect_error(rich, "seeds.dataset", "списки сидов разной длины", S(1))


@pytest.mark.parametrize("key", ["ma_in", "ma-in", "мейн"])
def test_structural_1_dataset_key_pattern(e1, expect_error, key):
    e1["seeds"]["dataset"] = {key: e1["seeds"]["dataset"]["main"]}
    expect_error(e1, f"seeds.dataset.{key}", "[A-Za-z0-9]+", S(1))


def test_structural_1_dataset_keys_differ_only_by_case(rich, expect_error):
    rich["seeds"]["dataset"]["a"] = [9, 9, 9]
    expect_error(rich, "seeds.dataset", "отличаются только регистром: A, a", S(1))


def test_structural_1_duplicate_seed_sets(e1, expect_error):
    e1["seeds"]["dataset"]["main"] = [1, 2, 1]
    expect_error(e1, "seeds.dataset", "номера 0 и 2", "одинаковый набор сидов", S(1))


def test_structural_1_duplicate_seed_sets_across_datasets(rich, expect_error):
    rich["seeds"]["dataset"]["A"] = [3, 5, 3]
    expect_error(rich, "номера 0 и 2", S(1))


def test_structural_1_repeat_inside_one_list_allowed(rich, parse):
    config = parse(rich)
    assert config.seeds.dataset["B"] == [7, 7, 7]


def test_structural_1_top_level_must_be_mapping(expect_error):
    expect_error(["a", "b"], "ожидался словарь", S(1))


def test_structural_7_seeds_dataset_not_empty(e1, expect_error):
    e1["seeds"]["dataset"] = {}
    expect_error(e1, "seeds.dataset", "не может быть пустым", S(7))


def test_structural_7_seeds_training_not_empty(e1, expect_error):
    e1["seeds"]["training"] = []
    expect_error(e1, "seeds.training", "не может быть пустым", S(7))


def test_structural_7_seed_list_not_empty(e1, expect_error):
    e1["seeds"]["dataset"]["main"] = []
    expect_error(e1, "seeds.dataset.main", "не может быть пустым", S(7))


@pytest.mark.parametrize("name", ["con", "prn", "aux", "nul", "com1", "com9", "lpt1", "lpt9"])
def test_structural_1_name_not_windows_reserved(e1, expect_error, name):
    e1["name"] = name
    expect_error(e1, "верхний уровень, name", "зарезервировано Windows", S(1))


@pytest.mark.parametrize("name", ["con1", "console", "com10", "a_con"])
def test_structural_1_name_close_to_reserved_allowed(e1, parse, name):
    e1["name"] = name
    assert parse(e1).name == name


def test_file_not_utf8_gives_config_error(tmp_path):
    from experiment_management.config import ConfigError, ConfigParser

    path = tmp_path / "config.yaml"
    path.write_bytes("name: a1\ndescription: Описание\n".encode("cp1251"))
    with pytest.raises(ConfigError) as info:
        ConfigParser().parse(path)
    assert len(info.value.violations) == 1
    assert "UTF-8" in str(info.value)
