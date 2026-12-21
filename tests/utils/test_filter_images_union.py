"""Положительный класс из нескольких меток (сердечный класс: cardiomegaly ИЛИ enlarged_cardiomediastinum).

Поддельная SQLite с таблицами ``studies``, ``images``, ``image_acquisition`` и
``chexpert_diagnosis`` по схеме ``sql_scripts/create_hosp_sqlite.sql`` (только
нужные столбцы). Настоящая база не открывается.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from utils.filtering_utils import filter_images, filter_images_any_condition, merge_image_dictionaries
from utils.templates_split import DISEASE_COLUMNS, ClinicalCondition, DetectorType, View

CARDIAC = (ClinicalCondition.CARDIOMEGALY, ClinicalCondition.ENLARGED_CARDIOMEDIASTINUM)


def make_db(path: Path, images: list[dict]) -> Path:
    """``images``: subject, study, image, kvp, detector, mas, view и метки болезней (остальные 0)."""
    columns = ", ".join(f"{column} INTEGER" for column in DISEASE_COLUMNS)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE studies (study_id INTEGER PRIMARY KEY, subject_id INTEGER NOT NULL)")
        connection.execute("CREATE TABLE images (image_id TEXT PRIMARY KEY, study_id INTEGER NOT NULL, file_path TEXT)")
        connection.execute(
            "CREATE TABLE image_acquisition (image_id TEXT PRIMARY KEY, view_code TEXT, kvp REAL,"
            " detector_type_code TEXT, exposure_mas REAL)"
        )
        connection.execute(f"CREATE TABLE chexpert_diagnosis (study_id INTEGER PRIMARY KEY, {columns})")
        studies: dict[int, dict] = {}
        for image in images:
            studies.setdefault(image["study"], image)
            connection.execute(
                "INSERT INTO images VALUES (?, ?, ?)",
                (image["image"], image["study"], f"files/p{image['subject']}/s{image['study']}/{image['image']}.dcm"),
            )
            connection.execute(
                "INSERT INTO image_acquisition VALUES (?, ?, ?, ?, ?)",
                (image["image"], image.get("view", "PA"), image.get("kvp", 110.0),
                 image.get("detector", "DIRECT"), image.get("mas", 3.0)),
            )
        for study, image in studies.items():
            connection.execute("INSERT INTO studies VALUES (?, ?)", (study, image["subject"]))
            labels = [int(image.get("labels", {}).get(column, 0)) for column in DISEASE_COLUMNS]
            connection.execute(
                f"INSERT INTO chexpert_diagnosis VALUES (?, {', '.join('?' * len(DISEASE_COLUMNS))})", (study, *labels)
            )
    connection.close()
    return path


@pytest.fixture
def db(tmp_path):
    both = {"cardiomegaly": 1, "enlarged_cardiomediastinum": 1}
    return make_db(tmp_path / "fake.db", [
        # Пациент 3: одно исследование с обеими метками (два снимка) и одно только с cardiomegaly.
        {"subject": 3, "study": 30, "image": "b", "labels": both},
        {"subject": 3, "study": 30, "image": "a", "labels": both},
        {"subject": 3, "study": 31, "image": "c", "labels": {"cardiomegaly": 1}},
        # Пациент 1: только enlarged_cardiomediastinum.
        {"subject": 1, "study": 10, "image": "z", "labels": {"enlarged_cardiomediastinum": 1}},
        # Пациент 2: cardiomegaly = -1 (неопределённо) — не положительный.
        {"subject": 2, "study": 20, "image": "y", "labels": {"cardiomegaly": -1}},
        # Пациент 4: здоровый.
        {"subject": 4, "study": 40, "image": "h"},
        # Пациент 5: cardiomegaly, но другой домен (S120).
        {"subject": 5, "study": 50, "image": "s", "kvp": 120.0, "detector": "SCINTILLATOR",
         "labels": {"cardiomegaly": 1}},
    ])


def select(db: Path, conditions) -> dict[int, list[str]]:
    return filter_images_any_condition(db, 110, DetectorType.DIRECT, (0, 6.9), conditions, View.PA)


def test_union_of_two_labels_without_duplicates(db):
    result = select(db, CARDIAC)
    assert list(result) == [1, 3]  # по subject_id, как filter_images
    assert result[1] == ["files/p1/s10/z.dcm"]
    # Снимки исследования с обеими метками не повторяются; порядок по file_path.
    assert result[3] == ["files/p3/s30/a.dcm", "files/p3/s30/b.dcm", "files/p3/s31/c.dcm"]


def test_single_condition_equals_filter_images(db):
    assert select(db, [ClinicalCondition.CARDIOMEGALY]) == filter_images(
        db, 110, DetectorType.DIRECT, (0, 6.9), ClinicalCondition.CARDIOMEGALY, View.PA
    )


def test_union_does_not_include_uncertain_healthy_or_other_domain(db):
    result = select(db, CARDIAC)
    assert 2 not in result and 4 not in result and 5 not in result


def test_conditions_must_be_findings(db):
    with pytest.raises(ValueError, match="healthy"):
        select(db, [ClinicalCondition.HEALTHY])
    with pytest.raises(ValueError, match="пуст"):
        select(db, [])


def test_merge_image_dictionaries_keeps_order_and_input():
    a = {5: ["x/2", "x/1"], 1: ["y/1"]}
    b = {5: ["x/1", "x/3"], 2: ["z/1"]}
    merged = merge_image_dictionaries(a, b)
    assert merged == {1: ["y/1"], 2: ["z/1"], 5: ["x/1", "x/2", "x/3"]}
    assert list(merged) == [1, 2, 5]
    assert a == {5: ["x/2", "x/1"], 1: ["y/1"]}  # вход не меняется
