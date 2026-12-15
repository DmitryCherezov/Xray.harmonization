"""Файл демографии версии выборки (todo 21, правило 24 ``experiment_implementation.md``).

Сведения о пациентах (пол, возраст, год, раса как в базе) собираются один раз
на версию выборки и хранятся рядом с ней::

    data_path/
        version/
            images/              снимки версии
            images.yaml          справка о снимках (filename_format)
            demographics.csv     строка на пациента версии
            demographics.yaml    справка: база, запросы, счётчики, sha256 CSV

Отчёт эксперимента и отчёт по популяции читают пол и возраст только из
``demographics.csv`` через ``read_dataset_demographics``; база при построении
отчёта не открывается. Расу код не сводит к категориям: ``race_values`` хранит
все разные значения ``admissions.race`` пациента как в базе (todo 9, 10).

Модуль не импортирует torch, PIL и пакет выполнения: его читает и проверка на
машине пакета конфига.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from utils.image_filenames import parse_image_filename

DEMOGRAPHICS_CSV = "demographics.csv"
DEMOGRAPHICS_INFO = "demographics.yaml"
DEMOGRAPHICS_SCHEMA_VERSION = "1.0"
RACE_SEPARATOR = ";"
DEMOGRAPHICS_COLUMNS = ("subject_id", "gender", "anchor_age", "anchor_year", "race_values", "n_admissions")

# Те же имена, что в utils.filtering_utils (IMAGES_DIRECTORY_NAME, IMAGES_INFO_FILENAME);
# filtering_utils импортирует этот модуль, поэтому обратного импорта здесь нет.
_IMAGES_DIRECTORY_NAME = "images"
_IMAGES_INFO_FILENAME = "images.yaml"

# Не больше 900 параметров в одном запросе, как в execution/report/data.py.
_SQLITE_CHUNK = 900

_PATIENTS_QUERY = "SELECT subject_id, gender, anchor_age, anchor_year FROM patients WHERE subject_id IN ({})"
_ADMISSIONS_QUERY = "SELECT subject_id, race FROM admissions WHERE subject_id IN ({})"


def file_sha256(path: Path) -> str:
    """sha256 файла (hex), так же как ``execution/run_folder.py::file_sha256``."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def demographics_paths(data_path: str | Path, version: str) -> tuple[Path, Path]:
    """Пути ``demographics.csv`` и ``demographics.yaml`` версии ``version``."""
    version_root = Path(data_path).expanduser() / version
    return version_root / DEMOGRAPHICS_CSV, version_root / DEMOGRAPHICS_INFO


def _info_path(csv_path: Path) -> Path:
    return Path(csv_path).with_name(DEMOGRAPHICS_INFO)


###############################################################################
#   Запись
###############################################################################


def _images_patients(version_root: Path) -> tuple[list[int], str]:
    """Пациенты версии по именам файлов в ``images/`` и формат имени из ``images.yaml``."""
    images_root = version_root / _IMAGES_DIRECTORY_NAME
    info_path = version_root / _IMAGES_INFO_FILENAME
    if not images_root.is_dir():
        raise FileNotFoundError(f"нет папки снимков версии: {images_root}")
    if not info_path.is_file():
        raise FileNotFoundError(f"нет справки о снимках {_IMAGES_INFO_FILENAME}: {info_path}")
    with info_path.open("r", encoding="utf-8") as stream:
        info = yaml.safe_load(stream)
    filename_format = info.get("filename_format") if isinstance(info, Mapping) else None
    if not isinstance(filename_format, str) or not filename_format:
        raise ValueError(f"в {info_path} нет filename_format")

    patients: set[int] = set()
    for entry in sorted(images_root.iterdir()):
        if not entry.is_file():
            raise ValueError(f"в папке снимков не файл: {entry}")
        try:
            patients.add(parse_image_filename(entry.name, filename_format).patient_id)
        except ValueError as error:
            raise ValueError(f"имя файла в {images_root} не разбирается: {entry.name} ({error})") from None
    if not patients:
        raise ValueError(f"в папке снимков нет файлов: {images_root}")
    return sorted(patients), filename_format


def _chunks(values: list[int]) -> Iterable[list[int]]:
    for start in range(0, len(values), _SQLITE_CHUNK):
        yield values[start:start + _SQLITE_CHUNK]


def _query_database(db_path: Path, subjects: list[int]) -> tuple[dict[int, tuple], dict[int, list[Any]]]:
    """Строки ``patients`` и значения ``admissions.race`` пациентов; база только для чтения."""
    if not db_path.is_file():
        raise FileNotFoundError(f"нет файла базы данных: {db_path}")
    patients: dict[int, tuple] = {}
    races: dict[int, list[Any]] = {}
    # URI из абсолютного пути (пробелы, «#» и диск Windows кодируются); ?mode=ro — только чтение.
    connection = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        for chunk in _chunks(subjects):
            placeholders = ",".join("?" * len(chunk))
            for subject, gender, age, year in connection.execute(_PATIENTS_QUERY.format(placeholders), chunk):
                patients[int(subject)] = (gender, age, year)
            for subject, race in connection.execute(_ADMISSIONS_QUERY.format(placeholders), chunk):
                races.setdefault(int(subject), []).append(race)
    finally:
        connection.close()
    return patients, races


def _optional_int(value: Any, column: str, subject: int) -> Any:
    if value is None:
        return pd.NA
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"patients.{column} пациента {subject} не целое: {value!r}")
    return value


def _demographics_table(
    subjects: list[int], patients: dict[int, tuple], races: dict[int, list[Any]]
) -> pd.DataFrame:
    rows = []
    for subject in subjects:
        gender, age, year = patients.get(subject, (None, None, None))
        values = races.get(subject, [])
        distinct = sorted({race for race in values if race is not None and race != ""})
        for race in distinct:
            if not isinstance(race, str):
                raise ValueError(f"admissions.race пациента {subject} не строка: {race!r}")
            if RACE_SEPARATOR in race:
                raise ValueError(
                    f"значение admissions.race пациента {subject} содержит разделитель {RACE_SEPARATOR!r}: {race!r}"
                )
        rows.append(
            {
                "subject_id": subject,
                "gender": gender if gender is not None else pd.NA,
                "anchor_age": _optional_int(age, "anchor_age", subject),
                "anchor_year": _optional_int(year, "anchor_year", subject),
                "race_values": RACE_SEPARATOR.join(distinct) if distinct else pd.NA,
                "n_admissions": len(values),
            }
        )
    table = pd.DataFrame(rows, columns=list(DEMOGRAPHICS_COLUMNS))
    return table.astype(
        {
            "subject_id": "int64",
            "gender": "string",
            "anchor_age": "Int64",
            "anchor_year": "Int64",
            "race_values": "string",
            "n_admissions": "int64",
        }
    )


def _counts(table: pd.DataFrame, patients: dict[int, tuple]) -> dict[str, int]:
    return {
        "patients": int(len(table)),
        "not_in_patients_table": int((~table["subject_id"].isin(list(patients))).sum()),
        "gender_missing": int(_missing_strings(table["gender"]).sum()),
        "anchor_age_missing": int(table["anchor_age"].isna().sum()),
        "no_admissions": int((table["n_admissions"] == 0).sum()),
        "race_missing": int(table["race_values"].isna().sum()),
        "race_multiple_values": int(
            table["race_values"].fillna("").map(lambda value: len(race_values_list(value)) > 1).sum()
        ),
    }


def _missing_strings(column: pd.Series) -> pd.Series:
    return column.isna() | (column.fillna("") == "")


def write_dataset_demographics(db_path: str | Path, data_path: str | Path, version: str) -> Path:
    """Записывает ``demographics.csv`` и ``demographics.yaml`` версии; возвращает путь CSV.

    Пациенты — все ``patient_id`` из имён файлов ``data_path/version/images/``
    (формат имени из ``images.yaml``). База открывается только для чтения.
    Существующий файл демографии или справка не перезаписываются: ``FileExistsError``
    (чтобы пересобрать, автор удаляет оба файла сам).
    """
    db_path = Path(db_path).expanduser()
    version_root = Path(data_path).expanduser() / version
    csv_path, info_path = demographics_paths(data_path, version)
    for path in (csv_path, info_path):
        if path.exists():
            raise FileExistsError(
                f"файл демографии уже есть, не перезаписывается: {path}. "
                "Чтобы собрать заново, удалите demographics.csv и demographics.yaml."
            )

    subjects, filename_format = _images_patients(version_root)
    patients, races = _query_database(db_path, subjects)
    table = _demographics_table(subjects, patients, races)
    text = table.to_csv(index=False, lineterminator="\n", na_rep="")

    created: list[Path] = []
    try:
        with csv_path.open("x", encoding="utf-8", newline="") as stream:
            created.append(csv_path)
            stream.write(text)
        info = {
            "schema_version": DEMOGRAPHICS_SCHEMA_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source": {"images_folder": _IMAGES_DIRECTORY_NAME, "filename_format": filename_format},
            "database": {"file_name": db_path.name, "sha256": file_sha256(db_path)},
            "queries": {
                "patients": _PATIENTS_QUERY.format("..."),
                "admissions": _ADMISSIONS_QUERY.format("..."),
            },
            "columns": list(DEMOGRAPHICS_COLUMNS),
            "race_separator": RACE_SEPARATOR,
            "counts": _counts(table, patients),
            "csv": {"file": DEMOGRAPHICS_CSV, "sha256": file_sha256(csv_path)},
        }
        with info_path.open("x", encoding="utf-8") as stream:
            created.append(info_path)
            yaml.safe_dump(info, stream, sort_keys=False, allow_unicode=True)
    except BaseException:
        # Удаляются только файлы, созданные этим вызовом.
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return csv_path


###############################################################################
#   Чтение и сверка
###############################################################################


def _parse_int(value: str, column: str, line: int, *, optional: bool) -> Any:
    if value == "":
        if optional:
            return pd.NA
        raise ValueError(f"пустое значение {column} в строке {line}")
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"{column} в строке {line} не целое: {value!r}") from None


def read_dataset_demographics(csv_path: str | Path) -> pd.DataFrame:
    """Таблица демографии версии: единственный читатель ``demographics.csv``.

    Столбцы ровно ``DEMOGRAPHICS_COLUMNS``; ``subject_id`` и ``n_admissions`` —
    ``int64``; ``anchor_age`` и ``anchor_year`` — ``Int64`` (пусто → ``<NA>``);
    ``gender`` и ``race_values`` — строки (``string``), пустая строка → ``<NA>``,
    строка ``NA`` остаётся строкой. Повторяющийся ``subject_id`` — ошибка.
    """
    csv_path = Path(csv_path)
    raw = pd.read_csv(csv_path, dtype=str, keep_default_na=False, encoding="utf-8")
    if tuple(raw.columns) != DEMOGRAPHICS_COLUMNS:
        raise ValueError(
            f"столбцы файла демографии {csv_path}: {list(raw.columns)}, ожидались {list(DEMOGRAPHICS_COLUMNS)}"
        )
    lines = range(2, len(raw) + 2)
    table = pd.DataFrame(
        {
            "subject_id": pd.array(
                [_parse_int(v, "subject_id", n, optional=False) for v, n in zip(raw["subject_id"], lines)],
                dtype="int64",
            ),
            "gender": pd.array([v if v != "" else pd.NA for v in raw["gender"]], dtype="string"),
            "anchor_age": pd.array(
                [_parse_int(v, "anchor_age", n, optional=True) for v, n in zip(raw["anchor_age"], lines)],
                dtype="Int64",
            ),
            "anchor_year": pd.array(
                [_parse_int(v, "anchor_year", n, optional=True) for v, n in zip(raw["anchor_year"], lines)],
                dtype="Int64",
            ),
            "race_values": pd.array([v if v != "" else pd.NA for v in raw["race_values"]], dtype="string"),
            "n_admissions": pd.array(
                [_parse_int(v, "n_admissions", n, optional=False) for v, n in zip(raw["n_admissions"], lines)],
                dtype="int64",
            ),
        }
    )
    duplicated = table["subject_id"][table["subject_id"].duplicated()]
    if not duplicated.empty:
        raise ValueError(
            f"subject_id повторяется в файле демографии {csv_path}: {sorted(set(duplicated.tolist()))[:10]}"
        )
    return table


def demographics_info(csv_path: str | Path) -> dict[str, Any]:
    """Справка ``demographics.yaml`` рядом с ``csv_path``."""
    info_path = _info_path(Path(csv_path))
    if not info_path.is_file():
        raise FileNotFoundError(f"нет справки {DEMOGRAPHICS_INFO} рядом с файлом демографии: {info_path}")
    with info_path.open("r", encoding="utf-8") as stream:
        info = yaml.safe_load(stream)
    if not isinstance(info, dict):
        raise ValueError(f"справка файла демографии не словарь: {info_path}")
    return info


def verify_demographics(csv_path: str | Path) -> str:
    """sha256 ``demographics.csv``; ошибка, если справки нет или хеш не совпадает с ней."""
    csv_path = Path(csv_path)
    if not csv_path.is_file():
        raise FileNotFoundError(f"нет файла демографии: {csv_path}")
    info = demographics_info(csv_path)
    recorded = info.get("csv", {}).get("sha256") if isinstance(info.get("csv"), Mapping) else None
    if not isinstance(recorded, str) or not recorded:
        raise ValueError(f"в справке {_info_path(csv_path)} нет csv.sha256")
    actual = file_sha256(csv_path)
    if actual != recorded:
        raise ValueError(
            f"sha256 файла демографии {csv_path} не совпадает со справкой: {actual} ≠ {recorded} (файл изменён)"
        )
    return actual


def race_values_list(value: Any) -> list[str]:
    """Значения ``race_values`` списком (пусто или пропуск → ``[]``)."""
    if value is None or value is pd.NA or (isinstance(value, float) and pd.isna(value)) or value == "":
        return []
    return str(value).split(RACE_SEPARATOR)


###############################################################################
#   Ссылка в сертификатах сидов
###############################################################################

CERTIFICATE_SCHEMA_VERSION = "1.2"
DEMOGRAPHICS_STORAGE_KEY = "demographics"


def require_dataset_demographics(data_path: str | Path, version: str) -> Path:
    """Путь ``demographics.csv`` версии; ошибка с подсказкой, если файла или справки нет или хеш не совпал."""
    csv_path, info_path = demographics_paths(data_path, version)
    for path in (csv_path, info_path):
        if not path.is_file():
            raise FileNotFoundError(
                f"нет файла демографии версии: {path}. Сначала выполните ячейку Demographics "
                "(write_dataset_demographics) для этой версии."
            )
    verify_demographics(csv_path)
    return csv_path


def _with_demographics(storage: Mapping[str, Any], reference: dict[str, str]) -> dict[str, Any]:
    """Раздел ``storage`` со ссылкой сразу после ``data_root``; порядок остальных ключей тот же."""
    result: dict[str, Any] = {}
    for key, value in storage.items():
        result[key] = value
        if key == "data_root":
            result[DEMOGRAPHICS_STORAGE_KEY] = reference
    if DEMOGRAPHICS_STORAGE_KEY not in result:
        result[DEMOGRAPHICS_STORAGE_KEY] = reference
    return result


def link_demographics(config_path: str | Path, data_path: str | Path, version: str) -> list[Path]:
    """Дописывает ссылку ``storage.demographics`` в существующие сертификаты сидов версии (разово, для v1.0.0).

    Для каждого ``config_path/version/seed_<N>/config/certificate.yaml``: ссылка
    на тот же файл — пропуск; на другой — ошибка; нет ссылки — копия старого
    сертификата ``certificate.schema-<старая версия>.yaml`` рядом, затем сертификат
    с ``storage.demographics`` и ``schema_version: "1.2"``. Все сертификаты
    проверяются до первой записи. Возвращает изменённые сертификаты.
    """
    import os

    # filtering_utils импортирует этот модуль; обратный импорт — внутри функции.
    from utils.data_repository_utils import DatasetLoader
    from utils.filtering_utils import _path_reference

    csv_path = require_dataset_demographics(data_path, version).resolve()
    version_root = Path(config_path).expanduser() / version
    certificates = sorted(
        (path for path in version_root.glob("seed_*/config/certificate.yaml") if path.parent.parent.name[5:].isdigit()),
        key=lambda path: int(path.parent.parent.name[5:]),
    )
    if not certificates:
        raise FileNotFoundError(f"нет сертификатов сидов (seed_<N>/config/certificate.yaml) в {version_root}")

    planned: list[tuple[Path, Path, dict[str, Any]]] = []
    for certificate_path in certificates:
        config_root = certificate_path.parent
        with certificate_path.open("r", encoding="utf-8") as stream:
            certificate = yaml.safe_load(stream)
        if not isinstance(certificate, dict) or not isinstance(certificate.get("storage"), Mapping):
            raise ValueError(f"в сертификате нет раздела storage: {certificate_path}")
        storage = certificate["storage"]
        if DEMOGRAPHICS_STORAGE_KEY in storage:
            linked = DatasetLoader._resolve_path_reference(
                storage[DEMOGRAPHICS_STORAGE_KEY],
                base_directory=config_root,
                field_name="storage.demographics",
            )
            if linked != csv_path:
                raise ValueError(
                    f"сертификат {certificate_path} уже ссылается на другой файл демографии: {linked} (ожидался {csv_path})"
                )
            continue
        old_schema = certificate.get("schema_version")
        if not isinstance(old_schema, str) or not old_schema:
            raise ValueError(f"в сертификате нет schema_version: {certificate_path}")
        backup = config_root / f"certificate.schema-{old_schema}.yaml"
        if backup.exists():
            raise FileExistsError(f"копия сертификата уже есть, не перезаписывается: {backup}")
        updated = {
            key: (
                CERTIFICATE_SCHEMA_VERSION
                if key == "schema_version"
                else _with_demographics(value, _path_reference(csv_path, config_root))
                if key == "storage"
                else value
            )
            for key, value in certificate.items()
        }
        planned.append((certificate_path, backup, updated))

    changed: list[Path] = []
    for certificate_path, backup, updated in planned:
        with backup.open("xb") as stream:
            stream.write(certificate_path.read_bytes())
        temporary = certificate_path.with_name(certificate_path.name + ".tmp")
        with temporary.open("x", encoding="utf-8") as stream:
            yaml.safe_dump(updated, stream, sort_keys=False, allow_unicode=True)
        os.replace(temporary, certificate_path)
        changed.append(certificate_path)
    return changed
