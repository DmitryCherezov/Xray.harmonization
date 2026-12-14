"""Заглушка обучения ``png_pean_untrained`` (todo 20, правило 23)."""

from pathlib import Path

import pytest
import yaml

from experiment_management.config import ConfigParser
from experiment_management.config.blocks import PngPeanUntrainedTrainingConfig
from experiment_management.config.registry import training_blocks

from .conftest import S, X, deep

T = "блок training"

CODE_ROOT = Path(__file__).resolve().parents[3]
EXPERIMENT_CONFIGS = CODE_ROOT / "experiment_configs"

UNTRAINED_TRAINING = {
    "block_name": "png_pean_untrained",
    "train_on": [{"data": "main", "parts": ["training"]}],
    "validate_on": [{"data": "main", "parts": ["validation"]}],
    "model": {
        "name": "pean_tiny",
        "weights": "scratch",
        "in_channels": 3,
        "aggregation": "gap",
        "evidence_threshold": 0.5,
    },
    "input_normalization": "none",
}


@pytest.fixture
def smoke(e1) -> dict:
    config = deep(e1)
    config["training"] = deep(UNTRAINED_TRAINING)
    return config


def test_untrained_is_registered():
    assert training_blocks.get("png_pean_untrained") is PngPeanUntrainedTrainingConfig


def test_untrained_valid_config_reads(smoke, parse):
    config = parse(smoke)
    training = config.training
    assert isinstance(training, PngPeanUntrainedTrainingConfig)
    assert training.model.name == "pean_tiny"
    assert training.input_normalization.kind == "none"
    assert training.stopping_monitor() is None
    assert training.architecture().name == "pean_tiny"


@pytest.mark.parametrize(
    "key, value",
    [
        ("batch_size", 32),
        ("balance_classes", True),
        ("augmentation", []),
        ("optimizer", {"name": "adam", "learning_rate": 0.001, "weight_decay": 0.0}),
        ("scheduler", {"name": "none"}),
        ("loss", {"pos_weight": "none"}),
        ("max_epochs", 1),
        ("stopping", {"monitor": "none"}),
    ],
)
def test_untrained_training_parameter_is_extra_key(smoke, expect_error, key, value):
    smoke["training"][key] = value
    expect_error(smoke, f"{T}, {key}: лишний ключ", S(2))


@pytest.mark.parametrize("key", ["train_on", "validate_on", "model", "input_normalization"])
def test_untrained_missing_parameter(smoke, expect_error, key):
    del smoke["training"][key]
    expect_error(smoke, f"{T}, {key}: пропущен параметр", S(2))


def test_untrained_imagenet_normalization_needs_three_channels(smoke, expect_error):
    smoke["training"]["model"]["in_channels"] = 1
    smoke["training"]["input_normalization"] = "imagenet"
    expect_error(smoke, f"{T}, input_normalization", "in_channels: 3", S(3))


def test_untrained_custom_normalization_length(smoke, expect_error):
    smoke["training"]["input_normalization"] = {"mean": [0.5], "std": [0.2]}
    expect_error(smoke, "длина списка 1 не равна model.in_channels: 3", S(3), count=2)


def test_untrained_validation_dataset_must_be_in_train_on(smoke, expect_error):
    smoke["training"]["validate_on"] = [{"data": "other", "parts": ["validation"]}]
    expect_error(smoke, X(4), count=None)


def test_untrained_validate_part_overlaps_train(smoke, expect_error):
    smoke["training"]["validate_on"] = [{"data": "main", "parts": ["training"]}]
    expect_error(smoke, "есть и в train_on, и в validate_on", X(4))


def test_untrained_threshold_part_in_train_on(smoke, expect_error):
    smoke["training"]["train_on"] = [{"data": "main", "parts": ["training", "validation"]}]
    smoke["training"]["validate_on"] = []
    expect_error(smoke, X(11), count=None)


def test_untrained_round_trip(smoke, parse, tmp_path):
    config = parse(smoke)
    run = config.expand_runs()[0]
    path = tmp_path / "run.yaml"
    path.write_text(yaml.safe_dump(run.to_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
    again = ConfigParser().parse(path)
    assert again.training == run.training
    assert again.expand_runs() == [run]


def test_experiment_configs_read():
    real = ConfigParser().parse(EXPERIMENT_CONFIGS / "a1_e1_pean_tiny.yaml")
    smoke = ConfigParser().parse(EXPERIMENT_CONFIGS / "a1_e1_pean_tiny_smoke.yaml")
    assert len(real.expand_runs()) == 10
    assert len(smoke.expand_runs()) == 3
    assert isinstance(smoke.training, PngPeanUntrainedTrainingConfig)
