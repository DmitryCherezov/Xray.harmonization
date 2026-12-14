"""Шаг производительности ``logits``: строки, точность logit, пометка пересечения пациентов (todo 7)."""

from __future__ import annotations

import pandas as pd
import pytest
import torch

from experiment_management.execution import ExperimentManager, RunContext
from experiment_management.execution.data import PngClassificationCohortDataStep
from experiment_management.execution.harmonization import NoHarmonizationStep
from experiment_management.execution.images import ImagePipeline
from experiment_management.execution.models import load_classifier
from experiment_management.execution.performance import OUTPUT_COLUMNS, LogitsPerformanceStep, read_outputs
from experiment_management.execution.registry import performance_steps
from experiment_management.execution.training import PngPeanUntrainedTrainingStep

from ..fake_data import make_dataset
from .conftest import deep
from .test_training import UNTRAINED


def _smoke(e1_dict: dict, *, copy: bool = False) -> dict:
    config = deep(e1_dict)
    config["name"] = "a1_e1_smoke_test"
    config["training"] = deep(UNTRAINED)
    del config["report"]
    if copy:
        config["data"]["datasets"]["Mcopy"] = dict(config["data"]["datasets"]["main"])
        config["seeds"]["dataset"]["Mcopy"] = list(config["seeds"]["dataset"]["main"])
    return config


def _run_until_performance(config, machine, resources):
    run = config.expand_runs()[0]
    ctx = RunContext(run=run, paths=run.resolve_paths(machine), resources=resources)
    PngClassificationCohortDataStep(run.data).run(ctx)
    NoHarmonizationStep(run.harmonization).run(ctx)
    PngPeanUntrainedTrainingStep(run.training).run(ctx)
    details = LogitsPerformanceStep(run.performance).run(ctx)
    return ctx, details


def test_registered():
    assert performance_steps.get("logits") is LogitsPerformanceStep


def test_one_row_per_image_of_every_dataset_and_part(e1_dict, parse_config, machine, resources, images):
    ctx, details = _run_until_performance(parse_config(_smoke(e1_dict, copy=True)), machine, resources)
    table = read_outputs(ctx.paths.outputs_file)
    assert list(table.columns) == list(OUTPUT_COLUMNS)
    assert len(table) == 2 * len(images) == details["rows"]
    assert set(table["dataset"]) == {"main", "Mcopy"}
    assert set(table["part"]) == {"training", "validation", "test"}
    assert table.groupby("dataset").size().to_dict() == {"main": len(images), "Mcopy": len(images)}
    labels = {image.filename: image.label for image in images}
    assert all(labels[f] == label for f, label in zip(table["file"], table["label"]))


def test_logits_keep_full_precision(e1_dict, parse_config, machine, resources):
    ctx, _ = _run_until_performance(parse_config(_smoke(e1_dict)), machine, resources)
    table = read_outputs(ctx.paths.outputs_file)
    model = load_classifier(ctx.paths.trained_model_file, ctx.run.training.model)
    pipeline = ImagePipeline(ctx.data, 3, ctx.run.training.input_normalization, None)
    records = ctx.data.all_records()
    with torch.no_grad():
        batch = torch.stack([pipeline(r, i, 0) for i, r in enumerate(records)])
        expected = model(batch)[:, 0].double().tolist()
    assert table["logit"].tolist() == expected  # точное равенство после записи и чтения
    assert table["logit"].dtype == "float64"


def test_patient_seen_flag(e1_dict, parse_config, machine, resources):
    ctx, _ = _run_until_performance(parse_config(_smoke(e1_dict, copy=True)), machine, resources)
    table = read_outputs(ctx.paths.outputs_file)
    expected = {"training": "training", "validation": "validation", "test": "unseen"}
    for part, flag in expected.items():
        assert set(table.loc[table["part"] == part, "patient_seen"]) == {flag}
    # копия выборки: те же пациенты, пометка по пациенту, а не по выборке
    copy = table[table["dataset"] == "Mcopy"]
    assert set(copy.loc[copy["part"] == "training", "patient_seen"]) == {"training"}


def test_overlap_across_datasets_marks_patient(e1_dict, parse_config, machine, resources, images):
    # Другая выборка с теми же пациентами и другим разбиением (как один пациент в D110 и S120).
    make_dataset(machine.datasets_root, dataset="other", task="other-task", seeds=(1, 2, 3), images=images, image_size=16)
    config = _smoke(e1_dict)
    config["data"]["datasets"]["B"] = {"dataset": "other", "task": "other-task", "dataset_version": "v1.0.0"}
    config["seeds"]["dataset"]["B"] = [2, 3, 1]
    ctx, _ = _run_until_performance(parse_config(config), machine, resources)
    table = read_outputs(ctx.paths.outputs_file)
    main = table[table["dataset"] == "main"]
    role = {pid: "training" for pid in main.loc[main["part"] == "training", "patient_id"]}
    role.update({pid: "validation" for pid in main.loc[main["part"] == "validation", "patient_id"]})
    other = table[table["dataset"] == "B"]
    expected = [role.get(pid, "unseen") for pid in other["patient_id"]]
    assert other["patient_seen"].tolist() == expected
    # разбиения разные: часть тестовых снимков B — пациенты, которых модель видела
    other_test = other[other["part"] == "test"]
    assert set(other_test["patient_seen"]) - {"unseen"}


def test_model_by_reference_uses_source_model_and_patients(e1_dict, parse_config, machine, resources):
    source = _smoke(e1_dict)
    ExperimentManager(parse_config(source), machine, resources).run()
    config = deep(source)
    config["name"] = "a1_e3_by_reference"
    del config["training"]
    config["performance"]["model"] = {"kind": "experiment", "name": "a1_e1_smoke_test"}
    summary = ExperimentManager(parse_config(config), machine, resources).run()
    assert summary.failed == {}
    run_id = "dataset_main-001_training_042"
    own = read_outputs(summary.paths[run_id].outputs_file)
    source_outputs = read_outputs(machine.results_root / "a1_e1_smoke_test" / run_id / "outputs" / "outputs.csv")
    pd.testing.assert_frame_equal(own, source_outputs)


def test_manager_runs_real_steps_without_report(e1_dict, parse_config, machine, resources):
    summary = ExperimentManager(parse_config(_smoke(e1_dict)), machine, resources).run()
    assert summary.failed == {}
    assert len(summary.finished_runs()) == 3
    status = summary.runs["dataset_main-002_training_042"]
    assert status.steps["training"].details["untrained"] is True
    assert set(status.steps["performance"].file_hashes) == {"outputs"}
