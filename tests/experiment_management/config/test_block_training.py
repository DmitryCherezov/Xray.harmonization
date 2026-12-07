"""Блок training: структурные проверки 2, 3, 4, 7."""

import pytest

from experiment_management.config.allowed_values import IMAGENET_MEAN, IMAGENET_STD

from .conftest import S

T = "блок training"


# --- структурная проверка 2 -------------------------------------------------


def test_structural_2_training_missing_parameter(e1, expect_error):
    del e1["training"]["max_epochs"]
    expect_error(e1, f"{T}, max_epochs: пропущен параметр", S(2))


def test_structural_2_training_extra_key(e1, expect_error):
    e1["training"]["num_workers"] = 4
    expect_error(e1, f"{T}, num_workers: лишний ключ", S(2))


def test_structural_2_training_null_value(e1, expect_error):
    e1["training"]["batch_size"] = None
    expect_error(e1, f"{T}, batch_size", "пропущен параметр", S(2))


def test_structural_2_training_nested_missing(e1, expect_error):
    del e1["training"]["model"]["weights"]
    expect_error(e1, f"{T}, model.weights: пропущен параметр", S(2))


def test_structural_2_training_nested_extra(e1, expect_error):
    e1["training"]["optimizer"]["betas"] = [0.9, 0.999]
    expect_error(e1, f"{T}, optimizer.betas: лишний ключ", S(2))


def test_structural_2_selection_missing_parts(e1, expect_error):
    del e1["training"]["train_on"][0]["parts"]
    expect_error(e1, f"{T}, train_on[0].parts: пропущен параметр", S(2))


def test_structural_2_augmentation_missing_parameter(e1, expect_error):
    e1["training"]["augmentation"] = [{"name": "flip", "direction": "horizontal"}]
    expect_error(e1, f"{T}, augmentation[0].probability: пропущен параметр", S(2))


def test_structural_2_augmentation_extra_parameter(e1, expect_error):
    e1["training"]["augmentation"] = [{"name": "rotate90", "angles": [90], "probability": 0.5}]
    expect_error(e1, f"{T}, augmentation[0].probability: лишний ключ", S(2))


# --- структурная проверка 3 -------------------------------------------------


@pytest.mark.parametrize(
    "path, value, fragment",
    [
        (("model", "name"), "resnet50", "model.name"),
        (("model", "weights"), "random", "model.weights"),
        (("model", "in_channels"), 2, "model.in_channels"),
        (("model", "aggregation"), "max", "model.aggregation"),
        (("model", "evidence_threshold"), 0, "model.evidence_threshold"),
        (("model", "evidence_threshold"), -0.5, "model.evidence_threshold"),
        (("batch_size",), 0, "batch_size"),
        (("batch_size",), 4.0, "batch_size"),
        (("balance_classes",), "yes", "balance_classes"),
        (("max_epochs",), 0, "max_epochs"),
        (("optimizer", "name"), "adamw", "optimizer.name"),
        (("optimizer", "learning_rate"), 0, "optimizer.learning_rate"),
        (("optimizer", "learning_rate"), "1e-3", "optimizer.learning_rate"),
        (("optimizer", "weight_decay"), -0.1, "optimizer.weight_decay"),
        (("scheduler", "name"), "step", "scheduler.name"),
        (("scheduler", "factor"), 1.0, "scheduler.factor"),
        (("scheduler", "factor"), 0, "scheduler.factor"),
        (("scheduler", "patience"), 0, "scheduler.patience"),
        (("scheduler", "min_lr"), -1.0e-6, "scheduler.min_lr"),
        (("loss", "pos_weight"), 0, "loss.pos_weight"),
        (("loss", "pos_weight"), "auto", "loss.pos_weight"),
        (("stopping", "monitor"), "val_acc", "stopping.monitor"),
        (("stopping", "patience"), 0, "stopping.patience"),
        (("input_normalization",), "zscore", "input_normalization"),
    ],
)
def test_structural_3_training_values(e1, expect_error, path, value, fragment):
    target = e1["training"]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    expect_error(e1, f"{T}, {fragment}", S(3))


def test_structural_3_reduce_on_plateau_needs_monitor(e1, expect_error):
    e1["training"]["stopping"] = {"monitor": "none"}
    expect_error(e1, f"{T}, scheduler.name", "reduce_on_plateau допустим только при stopping.monitor", S(3))


@pytest.mark.parametrize("patience", [25, 30])
def test_structural_3_scheduler_patience_less_than_stopping(e1, expect_error, patience):
    e1["training"]["scheduler"]["patience"] = patience
    expect_error(e1, f"{T}, scheduler.patience", "меньше stopping.patience (25)", S(3))


@pytest.mark.parametrize("min_lr", [0.001, 0.01])
def test_structural_3_scheduler_min_lr_less_than_learning_rate(e1, expect_error, min_lr):
    e1["training"]["scheduler"]["min_lr"] = min_lr
    expect_error(e1, f"{T}, scheduler.min_lr", "меньше optimizer.learning_rate", S(3))


def test_structural_3_momentum_range(e1, expect_error):
    e1["training"]["optimizer"].update({"name": "sgd", "momentum": 1.5})
    expect_error(e1, f"{T}, optimizer.momentum", S(3))


def test_structural_3_unknown_augmentation(e1, expect_error):
    e1["training"]["augmentation"] = [{"name": "blur", "sigma": 1.0}]
    expect_error(e1, f"{T}, augmentation[0].name", "аугментация: имя blur не найдено, есть: flip, rotate90", S(3))


@pytest.mark.parametrize("angles", [[45], [], [90, 90], [90.0]])
def test_structural_3_rotate90_angles(e1, expect_error, angles):
    e1["training"]["augmentation"] = [{"name": "rotate90", "angles": angles}]
    expect_error(e1, f"{T}, augmentation[0].angles", S(3))


def test_structural_3_flip_direction(e1, expect_error):
    e1["training"]["augmentation"] = [{"name": "flip", "direction": "diagonal", "probability": 0.5}]
    expect_error(e1, f"{T}, augmentation[0].direction", S(3))


@pytest.mark.parametrize("probability", [1.5, -0.1])
def test_structural_3_flip_probability(e1, expect_error, probability):
    e1["training"]["augmentation"] = [{"name": "flip", "direction": "vertical", "probability": probability}]
    expect_error(e1, f"{T}, augmentation[0].probability", S(3))


def test_structural_3_two_flips_allowed(e1, parse):
    e1["training"]["augmentation"] = [
        {"name": "flip", "direction": "horizontal", "probability": 0.5},
        {"name": "flip", "direction": "vertical", "probability": 0.5},
    ]
    assert len(parse(e1).training.augmentation) == 2


def test_structural_3_part_all_not_allowed(e1, expect_error):
    e1["training"]["train_on"][0]["parts"] = ["all"]
    expect_error(e1, f"{T}, train_on[0].parts[0]", "допустимы: training, validation, test", S(3))


def test_structural_3_parts_not_empty(e1, expect_error):
    e1["training"]["train_on"][0]["parts"] = []
    expect_error(e1, f"{T}, train_on[0].parts", "не может быть пустым", S(3))


def test_structural_3_parts_no_repeats(e1, expect_error):
    e1["training"]["train_on"][0]["parts"] = ["training", "training"]
    expect_error(e1, f"{T}, train_on[0].parts", "повторяются", S(3))


def test_structural_3_imagenet_normalization_needs_three_channels(e1, expect_error):
    e1["training"]["input_normalization"] = "imagenet"
    e1["training"]["model"]["in_channels"] = 1
    expect_error(e1, f"{T}, input_normalization", "in_channels: 3", S(3))


def test_structural_3_custom_normalization_length(rich, expect_error):
    rich["training"]["input_normalization"]["mean"] = [0.5]
    expect_error(rich, f"{T}, input_normalization.mean", "не равна model.in_channels: 3", S(3))


def test_structural_3_custom_normalization_std_positive(rich, expect_error):
    rich["training"]["input_normalization"]["std"] = [0.25, 0.0, 0.25]
    expect_error(rich, f"{T}, input_normalization.std[1]", S(3))


def test_imagenet_normalization_filled_and_saved_by_name(e1, parse):
    e1["training"]["input_normalization"] = "imagenet"
    e1["training"]["model"]["name"] = "pean_resnet18"
    e1["training"]["model"]["weights"] = "imagenet"
    normalization = parse(e1).training.input_normalization
    assert normalization.kind == "imagenet"
    assert normalization.mean == list(IMAGENET_MEAN) and normalization.std == list(IMAGENET_STD)
    assert normalization.to_dict() == "imagenet"


def test_none_values(e1, parse):
    training = parse(e1).training
    assert training.loss.pos_weight is None
    assert training.input_normalization.kind == "none"
    assert training.input_normalization.mean is None
    assert training.to_dict()["loss"] == {"pos_weight": "none"}


# --- структурная проверка 4 (условные параметры в обе стороны) --------------


def test_structural_4_top_k_only_with_topk(e1, expect_error):
    e1["training"]["model"]["top_k"] = 8
    expect_error(e1, f"{T}, model.top_k: параметр писать нельзя", "aggregation: topk", S(4))


def test_structural_4_top_k_required_with_topk(e1, expect_error):
    e1["training"]["model"]["aggregation"] = "topk"
    expect_error(e1, f"{T}, model.top_k: пропущен параметр", "aggregation: topk", S(4))


def test_structural_4_momentum_only_with_sgd(e1, expect_error):
    e1["training"]["optimizer"]["momentum"] = 0.9
    expect_error(e1, f"{T}, optimizer.momentum: параметр писать нельзя", "sgd", S(4))


def test_structural_4_momentum_required_with_sgd(e1, expect_error):
    e1["training"]["optimizer"]["name"] = "sgd"
    expect_error(e1, f"{T}, optimizer.momentum: пропущен параметр", "sgd", S(4))


def test_structural_4_stopping_patience_required_with_monitor(e1, expect_error):
    del e1["training"]["stopping"]["patience"]
    expect_error(e1, f"{T}, stopping.patience: пропущен параметр", S(4))


def test_structural_4_stopping_patience_forbidden_without_monitor(rich, expect_error):
    rich["training"]["stopping"]["patience"] = 10
    expect_error(rich, f"{T}, stopping.patience: параметр писать нельзя", S(4))


@pytest.mark.parametrize("key", ["factor", "patience", "min_lr"])
def test_structural_4_scheduler_parameter_required_with_reduce_on_plateau(e1, expect_error, key):
    del e1["training"]["scheduler"][key]
    expect_error(e1, f"{T}, scheduler.{key}: пропущен параметр", "reduce_on_plateau", S(4))


@pytest.mark.parametrize("key, value", [("factor", 0.5), ("patience", 3), ("min_lr", 1.0e-6)])
def test_structural_4_scheduler_parameter_forbidden_with_none(rich, expect_error, key, value):
    rich["training"]["scheduler"][key] = value
    expect_error(rich, f"{T}, scheduler.{key}: параметр писать нельзя", "reduce_on_plateau", S(4))


@pytest.mark.parametrize("key", ["mean", "std"])
def test_structural_4_mean_std_required_when_numeric(rich, expect_error, key):
    del rich["training"]["input_normalization"][key]
    expect_error(rich, f"{T}, input_normalization.{key}: пропущен параметр", "числами", S(4))


def test_structural_4_mean_std_not_with_named_normalization(rich, expect_error):
    # Запись «есть, когда нельзя» для mean/std в YAML выразима только как лишний ключ рядом с ними.
    rich["training"]["input_normalization"]["kind"] = "imagenet"
    expect_error(rich, f"{T}, input_normalization.kind: лишний ключ", S(2))


# --- структурная проверка 7 -------------------------------------------------


def test_structural_7_train_on_not_empty(e1, expect_error):
    e1["training"]["train_on"] = []
    expect_error(e1, f"{T}, train_on", "не может быть пустым", S(7))


def test_structural_7_validate_on_and_augmentation_may_be_empty(rich, parse):
    training = parse(rich).training
    assert training.validate_on == []
    rich["training"]["augmentation"] = []
    assert parse(rich).training.augmentation == []


# --- ревью 2026-12-07: бесконечности и ключи нормализации ---------------------


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
@pytest.mark.parametrize(
    "path",
    [
        ("optimizer", "learning_rate"),
        ("optimizer", "weight_decay"),
        ("optimizer", "momentum"),
        ("model", "evidence_threshold"),
        ("loss", "pos_weight"),
    ],
)
def test_structural_3_float_must_be_finite(rich, expect_error, path, value):
    rich["training"][path[0]][path[1]] = value
    expect_error(rich, f"{T}, {'.'.join(path)}", S(3))


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
@pytest.mark.parametrize("key", ["mean", "std"])
def test_structural_3_custom_normalization_finite(rich, expect_error, key, value):
    rich["training"]["input_normalization"][key][1] = value
    expect_error(rich, f"{T}, input_normalization.{key}[1]", S(3))


def test_structural_2_normalization_non_string_key(rich, expect_error):
    rich["training"]["input_normalization"][1] = "x"
    expect_error(rich, f"{T}, input_normalization.1", "ключ должен быть строкой", S(2))


# --- заморозка 2026-12-07: веса ImageNet только для трёх каналов ---------------


def test_structural_3_imagenet_weights_need_three_channels(e1, expect_error):
    e1["training"]["model"].update({"name": "pean_resnet18", "weights": "imagenet", "in_channels": 1})
    expect_error(e1, f"{T}, model.weights", "imagenet", "in_channels: 3", S(3))


def test_imagenet_weights_with_three_channels_read(e1, parse):
    e1["training"]["model"].update({"name": "pean_resnet18", "weights": "imagenet", "in_channels": 3})
    assert parse(e1).training.model.weights == "imagenet"


def test_scratch_weights_with_one_channel_read(e1, parse):
    e1["training"]["model"].update({"in_channels": 1})
    assert parse(e1).training.model.in_channels == 1
