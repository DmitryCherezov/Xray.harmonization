"""Поддельные выборки, сертификаты, снимки и база данных для юнит-тестов.

Раскладка как у настоящей выборки: ``<datasets_root>/<task>/<version>/images/``
(снимки один раз на версию, ``images.yaml``, файл демографии ``demographics.csv``
и справка ``demographics.yaml``) и ``<task>/<version>/seed_<N>/`` с CSV частей и
``config/certificate.yaml`` (ссылка ``storage.demographics``, todo 21). Имена
снимков ``p<subject>_s<study>_<image>.png``. Ничего не скачивается и не читается
с настоящих дисков.
"""

from __future__ import annotations

import csv
import random
import sqlite3
import tempfile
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
    demographics: bool = True,
    stub_subjects: frozenset[int] = frozenset(),
) -> Path:
    """Создаёт выборку с сертификатами по сидам; возвращает папку версии.

    ``demographics`` — файл демографии версии (по поддельной базе ``make_database``
    во временной папке вне ``datasets_root``) и ссылка в сертификатах (схема 1.2);
    без него — сертификаты 1.0 без ссылки. ``stub_subjects`` — заглушки базы.
    """
    images = images if images is not None else make_images(10, 2)
    version_root = datasets_root / task / version
    images_root = version_root / "images"
    for image in images:
        write_png(images_root / image.filename, 80 + 80 * image.label, image_size, noise_seed=image.study_id)
    (version_root / "images.yaml").write_text(
        yaml.safe_dump({"schema_version": "1.0", "version": version, "filename_format": FILENAME_FORMAT}),
        encoding="utf-8",
    )
    if demographics and not (version_root / "demographics.csv").exists():
        from utils.dataset_demographics import write_dataset_demographics

        with tempfile.TemporaryDirectory() as folder:
            database = make_database(Path(folder) / "fake-mimic.db", images, stub_subjects=stub_subjects)
            write_dataset_demographics(database, datasets_root / task, version)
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
        storage = {"csv_root": "..", "data_root": "../../images"}
        if demographics:
            storage["demographics"] = "../../demographics.csv"
        certificate = {
            "schema_version": "1.2" if demographics else "1.0",
            "dataset": {"name": dataset, "version": version, "seed": seed},
            "generation": {"filename_format": FILENAME_FORMAT, "random_state": seed},
            "storage": storage,
            "splits": certificate_splits,
        }
        (config_root / "certificate.yaml").write_text(yaml.safe_dump(certificate), encoding="utf-8")
    return version_root


def fake_sex(subject: int) -> str:
    return "F" if subject % 3 == 0 else "M"


def fake_age(subject: int) -> int:
    return 20 + (subject * 7) % 70


def make_database(path: Path, images: list[FakeImage], *, stub_subjects: frozenset[int] = frozenset()) -> Path:
    """SQLite с таблицами ``patients`` (``subject_id``, ``gender``, ``anchor_age``, ``anchor_year``)
    и ``admissions`` (``subject_id``, ``hadm_id``, ``race``) по схеме ``create_hosp_sqlite.sql``.

    Пол ``fake_sex``, возраст ``fake_age``; у ``stub_subjects`` (заглушки) только
    ``subject_id``. Каждый пациент, кроме заглушек, — одна госпитализация с расой ``WHITE``.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "CREATE TABLE patients (subject_id INTEGER PRIMARY KEY, gender TEXT, anchor_age INTEGER, anchor_year INTEGER)"
        )
        connection.execute("CREATE TABLE admissions (subject_id INTEGER NOT NULL, hadm_id INTEGER PRIMARY KEY, race TEXT)")
        for subject in sorted({image.subject_id for image in images}):
            if subject in stub_subjects:
                connection.execute("INSERT INTO patients (subject_id) VALUES (?)", (subject,))
                continue
            connection.execute(
                "INSERT INTO patients VALUES (?, ?, ?, ?)", (subject, fake_sex(subject), fake_age(subject), 2150)
            )
            connection.execute("INSERT INTO admissions (subject_id, race) VALUES (?, ?)", (subject, "WHITE"))
    connection.close()
    return path
