"""Файл демографии версии выборки (todo 21): запись по поддельной SQLite и чтение.

Поддельная база — таблицы ``patients`` и ``admissions`` по схеме
``sql_scripts/create_hosp_sqlite.sql`` (только нужные столбцы и ``hadm_id``);
поддельная папка версии — ``images/`` и ``images.yaml``. Настоящие данные не читаются.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
import yaml

from utils.dataset_demographics import (
    DEMOGRAPHICS_COLUMNS,
    DEMOGRAPHICS_CSV,
    DEMOGRAPHICS_INFO,
    demographics_info,
    race_values_list,
    read_dataset_demographics,
    verify_demographics,
    write_dataset_demographics,
)

VERSION = "v9.9.9"
FORMAT = "{pid}_{sid}_{iid}.png"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_version(data_path: Path, filenames: list[str], *, filename_format: str = FORMAT) -> Path:
    images = data_path / VERSION / "images"
    images.mkdir(parents=True)
    for name in filenames:
        (images / name).write_bytes(b"png")
    info = {"schema_version": "1.0", "version": VERSION, "filename_format": filename_format}
    (data_path / VERSION / "images.yaml").write_text(yaml.safe_dump(info), encoding="utf-8")
    return data_path / VERSION


def make_db(
    path: Path,
    patients: list[tuple],
    admissions: list[tuple[int, str | None]],
) -> Path:
    """``patients``: (subject_id, gender, anchor_age, anchor_year); ``admissions``: (subject_id, race)."""
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE patients (subject_id INTEGER PRIMARY KEY NOT NULL, gender TEXT, anchor_age INTEGER,"
            " anchor_year INTEGER, anchor_year_group TEXT, dod TEXT)"
        )
        connection.execute(
            "CREATE TABLE admissions (subject_id INTEGER NOT NULL, hadm_id INTEGER PRIMARY KEY NOT NULL, race TEXT)"
        )
        for row in patients:
            row = tuple(row) + (None,) * (4 - len(row))
            connection.execute(
                "INSERT INTO patients (subject_id, gender, anchor_age, anchor_year) VALUES (?, ?, ?, ?)", row
            )
        for hadm, (subject, race) in enumerate(admissions, start=1):
            connection.execute("INSERT INTO admissions VALUES (?, ?, ?)", (subject, hadm, race))
    connection.close()
    return path


PATIENTS = [
    (10, "F", 54, 2150),  # обычный
    (11,),  # заглушка: только subject_id
    (12, "M", 91, 2160),  # две разные расы и госпитализация без расы
    (14, "M", 30, 2170),  # UNKNOWN
    (15, "F", 40, 2180),  # раса «NA» — строка, не пропуск
]
ADMISSIONS = [
    (10, "WHITE"),
    (10, "WHITE"),
    (12, "WHITE - RUSSIAN"),
    (12, "WHITE"),
    (12, None),
    (14, "UNKNOWN"),
    (15, "NA"),
    (99, "ASIAN"),  # пациент не из выборки
]
FILES = [
    "p10_s100_a.png",
    "p10_s101_b.png",
    "p11_s110_a.png",
    "p12_s120_a.png",
    "p13_s130_a.png",  # нет в patients
    "p14_s140_a.png",
    "p15_s150_a.png",
]


@pytest.fixture()
def setup(tmp_path):
    data_path = tmp_path / "data"
    make_version(data_path, FILES)
    db = make_db(tmp_path / "fake-mimic.db", PATIENTS, ADMISSIONS)
    return data_path, db


def written(setup):
    data_path, db = setup
    csv_path = write_dataset_demographics(db, data_path, VERSION)
    return csv_path, read_dataset_demographics(csv_path).set_index("subject_id")


def test_paths_and_columns(setup):
    data_path, _ = setup
    csv_path, table = written(setup)
    assert csv_path == data_path / VERSION / DEMOGRAPHICS_CSV
    assert (data_path / VERSION / DEMOGRAPHICS_INFO).is_file()
    assert tuple(read_dataset_demographics(csv_path).columns) == DEMOGRAPHICS_COLUMNS
    assert list(table.index) == [10, 11, 12, 13, 14, 15]


def test_regular_patient(setup):
    _, table = written(setup)
    row = table.loc[10]
    assert (row["gender"], row["anchor_age"], row["anchor_year"]) == ("F", 54, 2150)
    assert row["race_values"] == "WHITE"
    assert row["n_admissions"] == 2


def test_stub_patient(setup):
    _, table = written(setup)
    row = table.loc[11]
    assert pd.isna(row["gender"]) and pd.isna(row["anchor_age"]) and pd.isna(row["anchor_year"])
    assert pd.isna(row["race_values"])
    assert row["n_admissions"] == 0


def test_patient_not_in_patients_table(setup):
    data_path, _ = setup
    _, table = written(setup)
    row = table.loc[13]
    assert pd.isna(row["gender"]) and pd.isna(row["anchor_age"]) and row["n_admissions"] == 0
    info = demographics_info(data_path / VERSION / DEMOGRAPHICS_CSV)
    assert info["counts"]["not_in_patients_table"] == 1


def test_race_values_as_in_database(setup):
    _, table = written(setup)
    assert table.loc[12, "race_values"] == "WHITE;WHITE - RUSSIAN"
    assert table.loc[12, "n_admissions"] == 3  # строка с NULL race тоже считается
    assert table.loc[14, "race_values"] == "UNKNOWN"
    assert table.loc[15, "race_values"] == "NA"  # не пропуск
    assert race_values_list(table.loc[12, "race_values"]) == ["WHITE", "WHITE - RUSSIAN"]
    assert race_values_list(table.loc[11, "race_values"]) == []


def test_types(setup):
    csv_path, _ = written(setup)
    table = read_dataset_demographics(csv_path)
    assert str(table["subject_id"].dtype) == "int64"
    assert str(table["n_admissions"].dtype) == "int64"
    assert str(table["anchor_age"].dtype) == "Int64"
    assert str(table["anchor_year"].dtype) == "Int64"
    assert table.loc[table["subject_id"] == 11, "anchor_age"].iloc[0] is pd.NA


def test_csv_line_endings_and_integers(setup):
    csv_path, _ = written(setup)
    raw = csv_path.read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"\n")
    lines = raw.decode("utf-8").splitlines()
    assert lines[0] == ",".join(DEMOGRAPHICS_COLUMNS)
    assert lines[1] == "10,F,54,2150,WHITE,2"
    assert lines[2] == "11,,,,,0"


def test_race_with_separator_is_error(tmp_path):
    data_path = tmp_path / "data"
    make_version(data_path, ["p10_s100_a.png"])
    db = make_db(tmp_path / "db.sqlite", [(10, "F", 50, 2150)], [(10, "WHITE;BLACK")])
    with pytest.raises(ValueError, match=";"):
        write_dataset_demographics(db, data_path, VERSION)
    assert not (data_path / VERSION / DEMOGRAPHICS_CSV).exists()
    assert not (data_path / VERSION / DEMOGRAPHICS_INFO).exists()


def test_existing_file_is_not_overwritten(setup):
    data_path, db = setup
    csv_path, _ = written(setup)
    before_csv, before_info = sha256(csv_path), sha256(data_path / VERSION / DEMOGRAPHICS_INFO)
    with pytest.raises(FileExistsError, match="demographics"):
        write_dataset_demographics(db, data_path, VERSION)
    assert sha256(csv_path) == before_csv
    assert sha256(data_path / VERSION / DEMOGRAPHICS_INFO) == before_info


def test_existing_info_alone_blocks_writing(setup):
    data_path, db = setup
    (data_path / VERSION / DEMOGRAPHICS_INFO).write_text("x: 1\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_dataset_demographics(db, data_path, VERSION)
    assert not (data_path / VERSION / DEMOGRAPHICS_CSV).exists()


def test_unparsable_image_name_is_error(tmp_path):
    data_path = tmp_path / "data"
    make_version(data_path, ["p10_s100_a.png", "Thumbs.db"])
    db = make_db(tmp_path / "db.sqlite", [(10, "F", 50, 2150)], [])
    with pytest.raises(ValueError, match="Thumbs.db"):
        write_dataset_demographics(db, data_path, VERSION)


def test_missing_images_folder_info_or_database(tmp_path):
    data_path = tmp_path / "data"
    db = make_db(tmp_path / "db.sqlite", [(10, "F", 50, 2150)], [])
    with pytest.raises(FileNotFoundError):
        write_dataset_demographics(db, data_path, VERSION)
    make_version(data_path, ["p10_s100_a.png"])
    (data_path / VERSION / "images.yaml").write_text(yaml.safe_dump({"version": VERSION}), encoding="utf-8")
    with pytest.raises(ValueError, match="filename_format"):
        write_dataset_demographics(db, data_path, VERSION)
    (data_path / VERSION / "images.yaml").unlink()
    with pytest.raises(FileNotFoundError, match="images.yaml"):
        write_dataset_demographics(db, data_path, VERSION)
    make_version(tmp_path / "other", ["p10_s100_a.png"])
    with pytest.raises(FileNotFoundError, match="missing.db"):
        write_dataset_demographics(tmp_path / "missing.db", tmp_path / "other", VERSION)
    assert not (tmp_path / "missing.db").exists()


def test_database_is_not_changed_and_opened_read_only(setup, monkeypatch):
    data_path, db = setup
    before = sha256(db)
    connections = []
    real_connect = sqlite3.connect

    def spy(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        connections.append((args, kwargs, connection))
        return connection

    monkeypatch.setattr(sqlite3, "connect", spy)
    write_dataset_demographics(db, data_path, VERSION)
    monkeypatch.undo()
    assert sha256(db) == before
    assert connections, "база не открывалась"
    for args, kwargs, _ in connections:
        assert kwargs.get("uri") is True and str(args[0]).endswith("?mode=ro")
    # Соединение в режиме ro запись не допускает.
    probe = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        probe.execute("INSERT INTO patients (subject_id) VALUES (1)")
    probe.close()


def test_info_contents_and_counts(setup):
    data_path, db = setup
    csv_path, table = written(setup)
    info = demographics_info(csv_path)
    assert info["schema_version"] == "1.0"
    assert info["source"] == {"images_folder": "images", "filename_format": FORMAT}
    assert info["database"] == {"file_name": db.name, "sha256": sha256(db)}
    assert "FROM patients" in info["queries"]["patients"] and "FROM admissions" in info["queries"]["admissions"]
    assert info["columns"] == list(DEMOGRAPHICS_COLUMNS)
    assert info["race_separator"] == ";"
    assert info["csv"] == {"file": DEMOGRAPHICS_CSV, "sha256": sha256(csv_path)}
    counts = info["counts"]
    assert counts == {
        "patients": len(table),
        "not_in_patients_table": 1,
        "gender_missing": int(table["gender"].isna().sum()),
        "anchor_age_missing": int(table["anchor_age"].isna().sum()),
        "no_admissions": int((table["n_admissions"] == 0).sum()),
        "race_missing": int(table["race_values"].isna().sum()),
        "race_multiple_values": 1,
    }
    assert counts["gender_missing"] == 2 and counts["no_admissions"] == 2 and counts["race_missing"] == 2
    assert list(info) == [
        "schema_version", "created_at", "source", "database", "queries", "columns", "race_separator", "counts", "csv",
    ]


def test_info_failure_removes_new_csv(setup, monkeypatch):
    data_path, db = setup
    import utils.dataset_demographics as module

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(module.yaml, "safe_dump", broken)
    with pytest.raises(OSError, match="disk full"):
        write_dataset_demographics(db, data_path, VERSION)
    assert not (data_path / VERSION / DEMOGRAPHICS_CSV).exists()
    assert not (data_path / VERSION / DEMOGRAPHICS_INFO).exists()


def test_many_patients_are_queried_in_chunks(tmp_path):
    data_path = tmp_path / "data"
    subjects = list(range(1000, 3000))
    make_version(data_path, [f"p{s}_s{s}_a.png" for s in subjects])
    db = make_db(tmp_path / "db.sqlite", [(s, "M", 50, 2150) for s in subjects], [(s, "WHITE") for s in subjects])
    table = read_dataset_demographics(write_dataset_demographics(db, data_path, VERSION))
    assert len(table) == 2000 and (table["n_admissions"] == 1).all() and (table["gender"] == "M").all()


def test_verify(setup):
    data_path, _ = setup
    csv_path, _ = written(setup)
    assert verify_demographics(csv_path) == sha256(csv_path)
    csv_path.write_bytes(csv_path.read_bytes() + b"16,,,,,0\n")
    with pytest.raises(ValueError, match="sha256"):
        verify_demographics(csv_path)
    (data_path / VERSION / DEMOGRAPHICS_INFO).unlink()
    with pytest.raises(FileNotFoundError, match=DEMOGRAPHICS_INFO):
        verify_demographics(csv_path)


def test_reader_rejects_wrong_columns_and_duplicates(tmp_path):
    path = tmp_path / DEMOGRAPHICS_CSV
    path.write_text("subject_id,gender\n1,F\n", encoding="utf-8")
    with pytest.raises(ValueError, match="столбц"):
        read_dataset_demographics(path)
    header = ",".join(DEMOGRAPHICS_COLUMNS)
    path.write_text(f"{header}\n1,F,50,2150,WHITE,1\n1,F,50,2150,WHITE,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="subject_id"):
        read_dataset_demographics(path)


def test_reader_keeps_string_na(tmp_path):
    path = tmp_path / DEMOGRAPHICS_CSV
    header = ",".join(DEMOGRAPHICS_COLUMNS)
    path.write_text(f"{header}\n1,NA,,,NA,1\n", encoding="utf-8")
    table = read_dataset_demographics(path)
    assert table.loc[0, "gender"] == "NA" and table.loc[0, "race_values"] == "NA"
    assert table.loc[0, "anchor_age"] is pd.NA


def test_database_path_with_space_and_hash(tmp_path):
    data_path = tmp_path / "data"
    make_version(data_path, ["p10_s100_a.png"])
    folder = tmp_path / "003.Data Base #1"
    folder.mkdir()
    db = make_db(folder / "mimic-iv-v3.1.db", [(10, "F", 50, 2150)], [(10, "WHITE")])
    table = read_dataset_demographics(write_dataset_demographics(db, data_path, VERSION))
    assert table.loc[0, "gender"] == "F"
    assert demographics_info(data_path / VERSION / DEMOGRAPHICS_CSV)["database"]["file_name"] == "mimic-iv-v3.1.db"
