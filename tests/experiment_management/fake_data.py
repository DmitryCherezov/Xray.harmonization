"""Поддельные выборки, сертификаты, снимки и база данных для юнит-тестов.

Раскладка как у настоящей выборки: ``<datasets_root>/<task>/<version>/images/``
(снимки один раз на версию) и ``<task>/<version>/seed_<N>/`` с CSV частей и
``config/certificate.yaml``. Имена снимков ``p<subject>_s<study>_<image>.png``.
Ничего не скачивается и не читается с настоящих дисков.
"""

from __future__ import annotations

import csv
import random
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import yaml

FILENAME_FORMAT = "{pid}_{sid}_{iid}.png"
PARTS = ("training", "validation", "test")


@dataclass(frozen=True)
class FakeImage:
    subject_id: int
    study_id: int
    image_id: str
    label: int

    @property
    def filename(self) -> str:
        return f"p{self.subject_id}_s{self.study_id}_{self.image_id}.png"


def write_png(path: Path, value: int, size: int, *, noise_seed: int | None = None) -> None:
    """Серый 8-битный PNG ``size``×``size``; яркость около ``value``."""
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(noise_seed if noise_seed is not None else value)
    array = np.clip(value + rng.integers(-10, 11, size=(size, size)), 0, 255).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(array, mode="L").save(path)


def make_images(n_patients: int, images_per_patient: int, *, first_subject: int = 10000000) -> list[FakeImage]:
    """Пациенты попеременно класса 0 и 1; у каждого ``images_per_patient`` снимков."""
    images = []
    for p in range(n_patients):
        subject = first_subject + p
        for i in range(images_per_patient):
            images.append(FakeImage(subject, 50000000 + p * 10 + i, f"img{p:03d}{i}", p % 2))
    return images


def split_patients(images: list[FakeImage], seed: int) -> dict[str, list[FakeImage]]:
    """Деление по пациентам 60/20/20 (каждая часть содержит оба класса при ≥ 10 пациентах)."""
    subjects = sorted({image.subject_id for image in images})
    by_label = {0: [s for s in subjects if (s - subjects[0]) % 2 == 0], 1: [s for s in subjects if (s - subjects[0]) % 2 == 1]}
    rng = random.Random(seed)
    parts: dict[str, set[int]] = {part: set() for part in PARTS}
    for group in by_label.values():
        group = list(group)
        rng.shuffle(group)
        n = len(group)
        n_val = max(1, n // 5)
        n_test = max(1, n // 5)
        parts["validation"].update(group[:n_val])
        parts["test"].update(group[n_val:n_val + n_test])
        parts["training"].update(group[n_val + n_test:])
    return {part: [image for image in images if image.subject_id in parts[part]] for part in PARTS}


def make_dataset(
    datasets_root: Path,
    *,
    dataset: str = "fake_dataset",
    task: str = "domain-detection",
    version: str = "v1.0.0",
    seeds: tuple[int, ...] = (1, 2, 3),
    images: list[FakeImage] | None = None,
    image_size: int = 32,
) -> Path:
    """Создаёт выборку с сертификатами по сидам; возвращает папку версии."""
    images = images if images is not None else make_images(10, 2)
    version_root = datasets_root / task / version
    images_root = version_root / "images"
    for image in images:
        write_png(images_root / image.filename, 80 + 80 * image.label, image_size, noise_seed=image.study_id)
    for seed in seeds:
        seed_root = version_root / f"seed_{seed}"
        config_root = seed_root / "config"
        config_root.mkdir(parents=True, exist_ok=True)
        splits = split_patients(images, seed)
        certificate_splits = {}
        for part, part_images in splits.items():
            csv_path = seed_root / f"{part}.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(["filename", "label"])
                for image in part_images:
                    writer.writerow([image.filename, image.label])
            certificate_splits[part] = {"csv": f"../{part}.csv", "data_directory": "."}
        certificate = {
            "schema_version": "1.0",
            "dataset": {"name": dataset, "version": version, "seed": seed},
            "generation": {"filename_format": FILENAME_FORMAT, "random_state": seed},
            "storage": {"csv_root": "..", "data_root": "../../images"},
            "splits": certificate_splits,
        }
        (config_root / "certificate.yaml").write_text(yaml.safe_dump(certificate), encoding="utf-8")
    return version_root


def make_database(path: Path, images: list[FakeImage]) -> Path:
    """SQLite с таблицей ``patients`` (``subject_id``, ``gender``, ``anchor_age``, ``anchor_year``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE patients (subject_id INTEGER PRIMARY KEY, gender TEXT, anchor_age INTEGER, anchor_year INTEGER)"
        )
        for subject in sorted({image.subject_id for image in images}):
            gender = "F" if subject % 3 == 0 else "M"
            age = 20 + (subject * 7) % 70
            connection.execute("INSERT INTO patients VALUES (?, ?, ?, ?)", (subject, gender, age, 2150))
    return path
