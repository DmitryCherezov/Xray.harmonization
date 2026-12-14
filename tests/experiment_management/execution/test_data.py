"""Шаг данных, манифест ``LoadedData``, гармонизация ``none`` и порядок обработки снимка (правила 5, 8, 9)."""

from __future__ import annotations

import csv

import numpy as np
import pytest
import torch

from experiment_management.config.blocks import DataSelection, InputNormalization
from experiment_management.execution import RunContext
from experiment_management.execution.data import ImageRecord, LoadedData, PngClassificationCohortDataStep
from experiment_management.execution.harmonization import Harmonizer, NoHarmonizationStep, NoneHarmonizer
from experiment_management.execution.images import ImagePipeline, read_grayscale
from experiment_management.execution.registry import data_steps, harmonization_steps, harmonizers

from ..fake_data import write_png


@pytest.fixture
def run(e1_dict, parse_config):
    return parse_config(e1_dict).expand_runs()[0]


@pytest.fixture
def ctx(run, machine, resources):
    return RunContext(run=run, paths=run.resolve_paths(machine), resources=resources)


def test_steps_registered_under_config_names():
    assert data_steps.get("png_classification_cohort") is PngClassificationCohortDataStep
    assert harmonization_steps.get("no_harmonization") is NoHarmonizationStep
    assert harmonizers.get("none") is NoneHarmonizer


def test_data_step_builds_manifest(ctx, run, images):
    PngClassificationCohortDataStep(run.data).run(ctx)
    data = ctx.data
    assert set(data.datasets) == {"main"}
    parts = data.datasets["main"]
    assert set(parts) == {"training", "validation", "test"}
    total = sum(len(records) for records in parts.values())
    assert total == len(images)
    patients = {part: {r.patient_id for r in records} for part, records in parts.items()}
    assert not (patients["training"] & patients["test"])  # деление по пациентам
    record = parts["test"][0]
    assert record.dataset == "main" and record.part == "test"
    assert record.file.is_file()
    assert record.file.name == f"p{record.patient_id}_s{record.study_id}_{record.image_id}.png"
    expected = {image.filename: image.label for image in images}
    assert all(expected[r.file.name] == r.label for records in parts.values() for r in records)


def test_select_follows_selection_order(ctx, run):
    PngClassificationCohortDataStep(run.data).run(ctx)
    selected = ctx.data.select([DataSelection("main", ["validation", "training"])])
    assert selected == ctx.data.records("main", "validation") + ctx.data.records("main", "training")
    assert len(ctx.data.all_records()) == sum(len(v) for v in ctx.data.datasets["main"].values())


def test_data_step_missing_image_is_an_error(ctx, run, machine):
    images_root = machine.datasets_root / "domain-detection" / "v1.0.0" / "images"
    next(images_root.iterdir()).unlink()
    with pytest.raises(FileNotFoundError, match="Dataset image was not found"):
        PngClassificationCohortDataStep(run.data).run(ctx)


def test_data_step_bad_label_is_an_error(ctx, run, machine):
    csv_path = machine.datasets_root / "domain-detection" / "v1.0.0" / "seed_1" / "test.csv"
    rows = list(csv.reader(csv_path.open(encoding="utf-8")))
    rows[1][1] = "2"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerows(rows)
    with pytest.raises(ValueError, match="метка 2"):
        PngClassificationCohortDataStep(run.data).run(ctx)


def test_no_harmonization_leaves_data_unchanged(ctx, run):
    PngClassificationCohortDataStep(run.data).run(ctx)
    NoHarmonizationStep(run.harmonization).run(ctx)
    assert ctx.data.harmonizer_of("main") is None


def test_none_harmonizer_is_identity():
    image = np.random.default_rng(0).random((4, 4), dtype=np.float32)
    harmonizer = NoneHarmonizer()
    harmonizer.fit([])
    assert harmonizer.apply(image) is image


def test_dataset_is_harmonized_at_most_once():
    data = LoadedData({"B": {"training": [], "validation": [], "test": []}})
    data.set_harmonizer("B", NoneHarmonizer())
    with pytest.raises(ValueError, match="цепочек"):
        data.set_harmonizer("B", NoneHarmonizer())


# --- порядок обработки снимка (правило 9) -----------------------------------


class Recording(Harmonizer):
    def __init__(self):
        self.shapes = []

    def fit(self, records):
        pass

    def apply(self, image):
        self.shapes.append(image.shape)
        return 1.0 - image


def _record(tmp_path, dataset="B"):
    path = tmp_path / "p1_s2_x.png"
    write_png(path, 100, 8)
    return ImageRecord(file=path, patient_id=1, study_id=2, image_id="x", dataset=dataset, part="test", label=0)


def test_pipeline_harmonizes_single_channel_before_channel_replication(tmp_path):
    record = _record(tmp_path)
    data = LoadedData({"B": {"training": [], "validation": [], "test": [record]}})
    recording = Recording()
    data.set_harmonizer("B", recording)
    seen = []

    def augment(tensor, index, epoch):
        seen.append(tuple(tensor.shape))
        return tensor

    pipeline = ImagePipeline(data, 3, InputNormalization("none", None, None), augment)
    tensor = pipeline(record, 0, 0)
    assert recording.shapes == [(8, 8)]
    assert seen == [(3, 8, 8)]  # аугментация после размножения каналов
    original = read_grayscale(record.file)
    assert torch.allclose(tensor[0], torch.from_numpy(1.0 - original))
    assert torch.equal(tensor[0], tensor[2])


def test_pipeline_normalization_after_augmentation(tmp_path):
    record = _record(tmp_path, dataset="A")
    data = LoadedData({"A": {"training": [], "validation": [], "test": [record]}})
    norm = InputNormalization("custom", [0.5], [0.25])
    pipeline = ImagePipeline(data, 1, norm, lambda t, i, e: t * 0 + 1.0)
    tensor = pipeline(record, 0, 0)
    assert torch.allclose(tensor, torch.full((1, 8, 8), 2.0))


def test_read_grayscale_rejects_rgb(tmp_path):
    from PIL import Image

    path = tmp_path / "rgb.png"
    Image.new("RGB", (4, 4)).save(path)
    with pytest.raises(ValueError, match="режим PNG 'RGB'"):
        read_grayscale(path)
