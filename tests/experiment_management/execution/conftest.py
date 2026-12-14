"""Общие помощники тестов пакета выполнения: поддельная машина, конфиги, ресурсы."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from experiment_management.config import ConfigParser, ExperimentConfig, MachineFolders
from experiment_management.execution import MachineResources

from ..fake_data import make_database, make_dataset, make_images

CODE_ROOT = Path(__file__).resolve().parents[3]
VALID = CODE_ROOT / "tests" / "fixtures" / "configs" / "valid"
E1_DATASET = "d110_s120_PA_acquisition_parameters_detection"


def load_dict(name: str) -> dict:
    return yaml.safe_load((VALID / f"{name}.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def resources() -> MachineResources:
    return MachineResources(accelerator="cpu", devices=1, num_workers=0, eval_batch_size=4, log_every_n_steps=1)


@pytest.fixture
def images():
    return make_images(12, 2)


@pytest.fixture
def machine(tmp_path: Path, images) -> MachineFolders:
    folders = MachineFolders(
        datasets_root=tmp_path / "cohorts",
        database_file=tmp_path / "db" / "mimic.db",
        pretrained_root=None,
        results_root=tmp_path / "results",
    )
    make_dataset(folders.datasets_root, dataset=E1_DATASET, seeds=(1, 2, 3), images=images, image_size=16)
    make_database(folders.database_file, images)
    return folders


@pytest.fixture
def e1_dict() -> dict:
    """Эксперимент 1 с тремя разбиениями (сиды 1–3)."""
    config = load_dict("a1_e1_pean_tiny")
    config["seeds"]["dataset"]["main"] = [1, 2, 3]
    return config


@pytest.fixture
def parse_config(tmp_path: Path):
    def _parse(config: dict) -> ExperimentConfig:
        path = tmp_path / "configs" / f"{config['name']}.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return ConfigParser().parse(path)

    return _parse


def deep(config: dict) -> dict:
    return copy.deepcopy(config)
