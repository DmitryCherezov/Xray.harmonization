"""Блок data: структурные проверки 2, 3, 7."""

import pytest

from experiment_management.config import ConfigError
from experiment_management.config.blocks import DatasetRef, PngClassificationCohortDataConfig

from .conftest import S


def test_structural_2_data_missing_parameter(e1, expect_error):
    del e1["data"]["image_format"]
    expect_error(e1, "блок data, image_format: пропущен параметр", S(2))


def test_structural_2_data_extra_key(e1, expect_error):
    e1["data"]["seed"] = 3
    expect_error(e1, "блок data, seed: лишний ключ", S(2))


def test_structural_2_data_null_value(e1, expect_error):
    e1["data"]["datasets"]["main"]["task"] = None
    expect_error(e1, "блок data, datasets.main.task", "пропущен параметр", S(2))


def test_structural_2_data_block_name_missing(e1, expect_error):
    del e1["data"]["block_name"]
    expect_error(e1, "блок data, block_name: пропущен параметр", S(2))


def test_structural_2_data_section_must_be_mapping(e1, expect_error):
    e1["data"] = "png_classification_cohort"
    expect_error(e1, "блок data: секция блока должна быть словарём", S(2))


def test_structural_2_dataset_ref_missing_parameter(e1, expect_error):
    del e1["data"]["datasets"]["main"]["dataset_version"]
    expect_error(e1, "datasets.main.dataset_version: пропущен параметр", S(2))


def test_structural_2_dataset_ref_extra_key(e1, expect_error):
    e1["data"]["datasets"]["main"]["seed"] = 3
    expect_error(e1, "datasets.main.seed: лишний ключ", S(2))


def test_structural_3_unknown_data_block_name(e1, expect_error):
    e1["data"]["block_name"] = "dicom_classification_cohort"
    expect_error(
        e1,
        "блок data: имя dicom_classification_cohort не найдено, есть: png_classification_cohort",
        S(3),
    )


def test_structural_3_image_format_only_png(e1, expect_error):
    e1["data"]["image_format"] = "dicom"
    expect_error(e1, "блок data, image_format", "допустимы: png", S(3))


@pytest.mark.parametrize("key", ["ma_in", "ma-in"])
def test_structural_3_dataset_short_name_pattern(e1, expect_error, key):
    e1["data"]["datasets"][key] = e1["data"]["datasets"].pop("main")
    expect_error(e1, f"datasets.{key}", "[A-Za-z0-9]+", S(3))


def test_structural_3_dataset_keys_differ_only_by_case(rich, expect_error):
    rich["data"]["datasets"]["a"] = dict(rich["data"]["datasets"]["A"])
    expect_error(rich, "блок data, datasets", "отличаются только регистром: A, a", S(3))


def test_structural_3_dataset_ref_value_type(e1, expect_error):
    e1["data"]["datasets"]["main"]["dataset_version"] = 1.0
    expect_error(e1, "dataset_version", "ожидалась строка", S(3))


def test_structural_7_data_datasets_not_empty(e1, expect_error):
    e1["data"]["datasets"] = {}
    expect_error(e1, "блок data, datasets", "не может быть пустым", S(7))


def test_from_dict_directly(e1):
    block = PngClassificationCohortDataConfig.from_dict(e1["data"])
    assert block.datasets["main"] == DatasetRef(
        "d110_s120_PA_acquisition_parameters_detection", "domain-detection", "v1.0.0"
    )
    assert PngClassificationCohortDataConfig.from_dict(block.to_dict()) == block


def test_from_dict_collects_all_errors(e1):
    section = e1["data"]
    section["image_format"] = "jpg"
    section["extra"] = 1
    with pytest.raises(ConfigError) as info:
        PngClassificationCohortDataConfig.from_dict(section)
    assert len(info.value.violations) == 2


@pytest.mark.parametrize("parts", [[], ["all"], "training", [["training"]]])
def test_data_selection_read_returns_invalid(parts):
    from experiment_management.config.blocks.data import DataSelection
    from experiment_management.config.checks import INVALID
    from experiment_management.config.errors import Collector

    ck = Collector()
    assert DataSelection.read(ck, {"data": "A", "parts": parts}, "sel") is INVALID
    assert len(ck.violations) == 1
