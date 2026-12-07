"""Блок performance (вариант logits): структурные проверки 2, 3."""

import pytest

from experiment_management.config.blocks import ModelSource

from .conftest import S, load

P = "блок performance"


def test_logits_without_model(e1, parse):
    assert parse(e1).performance.model is None
    assert parse(e1).performance.to_dict() == {"block_name": "logits"}


def test_logits_with_model(parse):
    config = parse(load("min_model_by_reference_passport"))
    assert config.performance.model == ModelSource("experiment", "a1_e2_effusion_a")


def test_structural_2_performance_extra_key(e1, expect_error):
    e1["performance"]["datasets"] = ["main"]
    expect_error(e1, f"{P}, datasets: лишний ключ", S(2))


def test_structural_2_model_source_missing_kind(ext, expect_error):
    del ext["performance"]["model"]["kind"]
    expect_error(ext, f"{P}, model.kind: пропущен параметр", S(2))


def test_structural_2_model_source_extra_key(ext, expect_error):
    ext["performance"]["model"]["seed"] = 3
    expect_error(ext, f"{P}, model.seed: лишний ключ", S(2))


def test_structural_3_model_source_kind(ext, expect_error):
    ext["performance"]["model"]["kind"] = "local"
    expect_error(ext, f"{P}, model.kind", "experiment, external", S(3))


@pytest.mark.parametrize("name", ["A1_e2_effusion_a", "a1-e2", "a" * 65])
def test_structural_3_model_experiment_name_rule(expect_error, name):
    config = load("min_model_by_reference_passport")
    config["performance"]["model"]["name"] = name
    expect_error(config, f"{P}, model.name", "имя эксперимента", S(3))


def test_external_model_name_is_free_text(ext, parse):
    ext["performance"]["model"]["name"] = "CheXpert-DenseNet121"
    assert parse(ext).performance.model.name == "CheXpert-DenseNet121"


def test_structural_3_unknown_performance_block_name(e1, expect_error):
    e1["performance"]["block_name"] = "probabilities"
    expect_error(e1, "блок performance: имя probabilities не найдено, есть: logits", S(3))


@pytest.mark.parametrize(
    "name",
    ["../../evil", "..", "sub/model", "sub\\model", "/abs/model", "C:\\weights\\model", "C:model", "a b", ".hidden"],
)
def test_structural_3_external_model_name_is_safe(ext, expect_error, name):
    ext["performance"]["model"]["name"] = name
    expect_error(ext, f"{P}, model.name", "имя внешней модели", S(3))
