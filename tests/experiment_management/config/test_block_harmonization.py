"""Блок harmonization (вариант no_harmonization): структурные проверки 2, 3."""

from experiment_management.config.blocks import NoHarmonizationConfig

from .conftest import S


def test_no_harmonization_reads(e1, parse):
    assert parse(e1).harmonization == NoHarmonizationConfig(block_name="no_harmonization", method="none")


def test_structural_2_harmonization_missing_method(e1, expect_error):
    del e1["harmonization"]["method"]
    expect_error(e1, "блок harmonization, method: пропущен параметр", S(2))


def test_structural_2_harmonization_extra_key(e1, expect_error):
    e1["harmonization"]["fit_on"] = []
    expect_error(e1, "блок harmonization, fit_on: лишний ключ", S(2))


def test_structural_2_harmonization_null_method(e1, expect_error):
    e1["harmonization"]["method"] = None
    expect_error(e1, "блок harmonization, method", "пропущен параметр", S(2))


def test_structural_3_unknown_harmonization_method(e1, expect_error):
    e1["harmonization"]["method"] = "histogram_matching"
    expect_error(e1, "метод гармонизации: имя histogram_matching не найдено, есть: none", S(3))


def test_structural_3_unknown_harmonization_block_name(e1, expect_error):
    e1["harmonization"]["block_name"] = "population_harmonization"
    expect_error(
        e1,
        "блок harmonization: имя population_harmonization не найдено, есть: no_harmonization",
        S(3),
    )
