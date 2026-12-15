"""Отчёт по популяции читает файл демографии версии, а не базу (todo 21, этап 3)."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
import yaml

from utils.data_repository_utils import DatasetLoader
from utils.database_reports import generate_population_pdf_report
from utils.database_statistics import get_dataset_split_demographics

from ..experiment_management.fake_data import fake_age, fake_sex, make_dataset, make_images


def load(version_root: Path, seed: int = 1):
    return DatasetLoader().load(version_root / f"seed_{seed}" / "config" / "certificate.yaml")


def test_demographics_from_file_with_stub(tmp_path):
    images = make_images(10, 2)
    stub = images[0].subject_id
    version = make_dataset(tmp_path, seeds=(1,), images=images, image_size=4, stub_subjects=frozenset({stub}))
    table = get_dataset_split_demographics(load(version)).set_index("subject_id")
    assert list(table.columns) == ["split", "label", "gender", "anchor_age"]
    assert table.loc[stub, "gender"] is None and table.loc[stub, "anchor_age"] is None
    other = images[2].subject_id
    assert table.loc[other, "gender"] == fake_sex(other)
    assert table.loc[other, "anchor_age"] == fake_age(other)


def test_no_reference_is_error(tmp_path):
    version = make_dataset(tmp_path, seeds=(1,), images=make_images(10, 1), image_size=4, demographics=False)
    with pytest.raises(ValueError, match="storage.demographics"):
        get_dataset_split_demographics(load(version))


def test_patient_without_row_is_error(tmp_path):
    images = make_images(10, 1)
    version = make_dataset(tmp_path, seeds=(1,), images=images, image_size=4)
    # Пациент в CSV части, которого нет в файле демографии.
    training = version / "seed_1" / "training.csv"
    with training.open("a", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerow(["p77777777_s1_x.png", 0])
    with pytest.raises(ValueError, match="77777777"):
        get_dataset_split_demographics(load(version))


def test_changed_file_is_error(tmp_path):
    version = make_dataset(tmp_path, seeds=(1,), images=make_images(10, 1), image_size=4)
    csv_path = version / "demographics.csv"
    csv_path.write_text(csv_path.read_text(encoding="utf-8").replace(",M,", ",F,", 1), encoding="utf-8")
    with pytest.raises(ValueError, match="sha256"):
        get_dataset_split_demographics(load(version))


def test_population_pdf_from_demographics_file(tmp_path):
    images = make_images(20, 1)
    version = make_dataset(tmp_path, seeds=(1,), images=images, image_size=4, stub_subjects=frozenset({images[0].subject_id}))
    output = tmp_path / "reports" / "population.pdf"
    table = generate_population_pdf_report(load(version), [output.resolve()], max_percent=100.0)
    assert output.read_bytes().startswith(b"%PDF")
    assert len(table) == 20
    # Существующий PDF не перезаписывается.
    with pytest.raises(FileExistsError):
        generate_population_pdf_report(load(version), [output.resolve()], max_percent=100.0)
    info = yaml.safe_load((version / "demographics.yaml").read_text(encoding="utf-8"))
    assert info["counts"]["gender_missing"] == 1
