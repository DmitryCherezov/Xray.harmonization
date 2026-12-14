"""Шаги обучения на CPU с крошечными поддельными данными (это юнит-тесты, не эксперимент)."""

from __future__ import annotations

import csv

import pytest
import torch
from torch.utils.data import DataLoader

from experiment_management.config.blocks import FlipAugmentation, InputNormalization, Rotate90Augmentation
from experiment_management.execution import RunContext
from experiment_management.execution.data import PngClassificationCohortDataStep
from experiment_management.execution.harmonization import NoHarmonizationStep
from experiment_management.execution.images import ImagePipeline
from experiment_management.execution.models import load_classifier
from experiment_management.execution.registry import training_steps
from experiment_management.execution.training import (
    Augmenter,
    EpochSampler,
    PngPeanBinaryClassificationTrainingStep,
    PngPeanUntrainedTrainingStep,
    RecordDataset,
    image_seed,
)

from .conftest import deep

UNTRAINED = {
    "block_name": "png_pean_untrained",
    "train_on": [{"data": "main", "parts": ["training"]}],
    "validate_on": [{"data": "main", "parts": ["validation"]}],
    "model": {"name": "pean_tiny", "weights": "scratch", "in_channels": 3, "aggregation": "gap", "evidence_threshold": 0.5},
    "input_normalization": "none",
}


def _context(config, machine, resources):
    run = config.expand_runs()[0]
    ctx = RunContext(run=run, paths=run.resolve_paths(machine), resources=resources)
    PngClassificationCohortDataStep(run.data).run(ctx)
    NoHarmonizationStep(run.harmonization).run(ctx)
    return ctx


def _tiny_training(e1_dict: dict, **changes) -> dict:
    config = deep(e1_dict)
    training = config["training"]
    training.update({"batch_size": 4, "max_epochs": 2})
    training["stopping"] = {"monitor": "val_loss", "patience": 2}
    training["scheduler"] = {"name": "reduce_on_plateau", "factor": 0.5, "patience": 1, "min_lr": 1.0e-6}
    training.update(changes)
    return config


def test_training_steps_registered():
    assert training_steps.get("png_pean_binary_classification") is PngPeanBinaryClassificationTrainingStep
    assert training_steps.get("png_pean_untrained") is PngPeanUntrainedTrainingStep


# --- порядок снимков и балансировка (правило 18) ----------------------------


def test_balanced_sampler_alternates_classes_and_is_seeded():
    labels = [1, 0, 0, 0, 1, 0]
    sampler = EpochSampler(labels, "balanced", 42)
    first = list(sampler)
    assert len(first) == 8 == len(sampler)
    assert [labels[i] for i, _ in first] == [1, 0] * 4
    assert {epoch for _, epoch in first} == {0}
    second = list(sampler)
    assert {epoch for _, epoch in second} == {1}
    again = EpochSampler(labels, "balanced", 42)
    assert list(again) == first and list(again) == second


def test_shuffle_sampler_is_permutation_and_sequential_is_ordered():
    shuffled = [i for i, _ in EpochSampler([0, 1] * 5, "shuffle", 1)]
    assert sorted(shuffled) == list(range(10))
    assert [i for i, _ in EpochSampler([0, 1, 1], "sequential", None)] == [0, 1, 2]


def test_balanced_needs_both_classes():
    with pytest.raises(ValueError, match="одного из классов"):
        EpochSampler([1, 1], "balanced", 0)


@pytest.mark.parametrize("workers", [0, 2])
def test_balancing_and_augmentation_do_not_depend_on_num_workers(e1_dict, parse_config, machine, resources, workers):
    ctx = _context(parse_config(e1_dict), machine, resources)
    records = ctx.data.records("main", "training")
    augment = Augmenter(
        [Rotate90Augmentation("rotate90", [0, 90, 180, 270]), FlipAugmentation("flip", "horizontal", 0.5)], 42
    )
    pipeline = ImagePipeline(ctx.data, 1, InputNormalization("none", None, None), augment)

    def batches(num_workers: int):
        sampler = EpochSampler([r.label for r in records], "balanced", 42)
        loader = DataLoader(RecordDataset(records, pipeline), sampler=sampler, batch_size=4, num_workers=num_workers)
        out = []
        for _ in range(2):
            for images, labels, indices in loader:
                out.append((indices.tolist(), labels.tolist(), images.clone()))
        return out

    reference, other = batches(0), batches(workers)
    assert [b[0] for b in reference] == [b[0] for b in other]
    assert all(torch.equal(a[2], b[2]) for a, b in zip(reference, other))


def test_image_seed_differs_by_epoch_and_index():
    assert len({image_seed(42, 0, 0), image_seed(42, 1, 0), image_seed(42, 0, 1), image_seed(7, 0, 0)}) == 4


# --- заглушка (правило 23) ---------------------------------------------------


def test_untrained_step_writes_model_and_patients(e1_dict, parse_config, machine, resources):
    config = deep(e1_dict)
    config["training"] = deep(UNTRAINED)
    ctx = _context(parse_config(config), machine, resources)
    step = PngPeanUntrainedTrainingStep(ctx.run.training)
    details = step.run(ctx)
    assert details["best_epoch"] is None and details["monitor"] is None
    checkpoint = torch.load(ctx.paths.trained_model_file, map_location="cpu", weights_only=False)
    assert checkpoint["epoch"] == 0 and checkpoint["untrained"] is True
    assert any(key.startswith("model.") for key in checkpoint["state_dict"])
    assert not ctx.paths.logs_folder.exists()  # CSV показателей по эпохам нет
    model = load_classifier(ctx.paths.trained_model_file, ctx.run.training.model)
    assert sum(p.numel() for p in model.parameters()) > 0
    rows = list(csv.DictReader(ctx.paths.patients_file.open(encoding="utf-8")))
    training_patients = {r.patient_id for r in ctx.data.records("main", "training")}
    validation_patients = {r.patient_id for r in ctx.data.records("main", "validation")}
    assert {int(r["patient_id"]) for r in rows if r["role"] == "training"} == training_patients
    assert {int(r["patient_id"]) for r in rows if r["role"] == "validation"} == validation_patients
    assert set(step.output_files(ctx.paths)) == {"model", "patients"}


def test_untrained_weights_depend_only_on_training_seed(e1_dict, parse_config, machine, resources):
    config = deep(e1_dict)
    config["training"] = deep(UNTRAINED)
    states = []
    for _ in range(2):
        ctx = _context(parse_config(config), machine, resources)
        PngPeanUntrainedTrainingStep(ctx.run.training).run(ctx)
        states.append(torch.load(ctx.paths.trained_model_file, map_location="cpu", weights_only=False)["state_dict"])
    assert all(torch.equal(states[0][key], states[1][key]) for key in states[0])


# --- настоящее обучение: одна-две эпохи на 24 снимках -----------------------


def test_training_step_trains_and_moves_best_checkpoint(e1_dict, parse_config, machine, resources):
    ctx = _context(parse_config(_tiny_training(e1_dict)), machine, resources)
    step = PngPeanBinaryClassificationTrainingStep(ctx.run.training)
    assert step.determinism() is True
    details = step.run(ctx)
    assert details["monitor"] == "val_loss" and details["best_epoch"] in (0, 1)
    assert isinstance(details["monitor_value"], float)
    assert ctx.paths.trained_model_file.is_file()
    assert not (ctx.paths.run_folder / "_training_tmp").exists()  # временная папка удалена (правило 19)
    checkpoint = torch.load(ctx.paths.trained_model_file, map_location="cpu", weights_only=False)
    assert {"state_dict", "optimizer_states", "hyper_parameters", "epoch"} <= set(checkpoint)
    metrics = ctx.paths.logs_folder / "csv" / "metrics.csv"
    assert metrics.is_file()
    header = metrics.read_text(encoding="utf-8").splitlines()[0]
    assert "val_loss" in header and "train_loss" in header and "val_auc" in header
    assert (ctx.paths.logs_folder / "tensorboard").is_dir()
    assert ctx.paths.patients_file.is_file()
    load_classifier(ctx.paths.trained_model_file, ctx.run.training.model)


def test_training_is_repeatable_with_the_same_seed(e1_dict, parse_config, machine, resources):
    config = parse_config(_tiny_training(e1_dict, max_epochs=1))
    states = []
    for _ in range(2):
        ctx = _context(config, machine, resources)
        PngPeanBinaryClassificationTrainingStep(ctx.run.training).run(ctx)
        states.append(torch.load(ctx.paths.trained_model_file, map_location="cpu", weights_only=False)["state_dict"])
        ctx.paths.trained_model_file.unlink()
    assert all(torch.equal(states[0][key], states[1][key]) for key in states[0])


def test_training_without_validation_keeps_last_epoch(e1_dict, parse_config, machine, resources):
    config = _tiny_training(
        e1_dict,
        validate_on=[],
        stopping={"monitor": "none"},
        scheduler={"name": "none"},
        balance_classes=False,
        augmentation=[{"name": "flip", "direction": "vertical", "probability": 0.5}],
    )
    config["report"]["threshold"] = {"rule": "fixed", "value": 0.5}
    ctx = _context(parse_config(config), machine, resources)
    details = PngPeanBinaryClassificationTrainingStep(ctx.run.training).run(ctx)
    assert details["best_epoch"] == 1 and details["monitor"] == "none" and details["monitor_value"] is None
    rows = list(csv.DictReader(ctx.paths.patients_file.open(encoding="utf-8")))
    assert {r["role"] for r in rows} == {"training"}


def test_interrupted_training_restarts_and_keeps_old_logs(e1_dict, parse_config, machine, resources):
    ctx = _context(parse_config(_tiny_training(e1_dict, max_epochs=1)), machine, resources)
    (ctx.paths.run_folder / "_training_tmp").mkdir(parents=True)
    (ctx.paths.run_folder / "_training_tmp" / "best.ckpt").write_bytes(b"old")
    ctx.paths.logs_folder.mkdir(parents=True)
    (ctx.paths.logs_folder / "old.txt").write_text("old", encoding="utf-8")
    PngPeanBinaryClassificationTrainingStep(ctx.run.training).run(ctx)
    archived = [p for p in ctx.paths.run_folder.iterdir() if p.name.startswith("logs_attempt_")]
    assert len(archived) == 1 and (archived[0] / "old.txt").is_file()
    assert ctx.paths.trained_model_file.is_file()
