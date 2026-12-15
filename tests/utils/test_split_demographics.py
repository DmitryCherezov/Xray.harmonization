"""Ссылка на файл демографии в сертификате сида (todo 21, этап 2).

``split_datasets`` требует файл демографии версии и пишет сертификат 1.2 со
ссылкой ``storage.demographics``; ``link_demographics`` дописывает ссылку в
существующие сертификаты; загрузчик отдаёт путь (``None`` у 1.1). Всё на
``tmp_path`` с поддельной SQLite.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import yaml

from tests.utils.test_dataset_demographics import make_db
from utils.data_repository_utils import DatasetCatalog, DatasetLoader
from utils.dataset_demographics import DEMOGRAPHICS_CSV, DEMOGRAPHICS_INFO, link_demographics, write_dataset_demographics
from utils.filtering_utils import split_datasets
from utils.templates_split import SplitType

VERSION = "v1.0.0"
TASK = "pleural-effusion"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dictionaries() -> tuple[dict[int, list[str]], dict[int, list[str]]]:
    a = {pid: [f"/src/p{pid}/s{pid * 10}/img{pid}.dcm"] for pid in range(100, 110)}
    b = {pid: [f"/src/p{pid}/s{pid * 10}/img{pid}.dcm"] for pid in range(200, 210)}
    return a, b


def prepare_version(data_path: Path) -> Path:
    """Папка версии как после ``prepare_dataset_images`` (снимки — пустышки)."""
    version_root = data_path / VERSION
    images = version_root / "images"
    images.mkdir(parents=True)
    a, b = dictionaries()
    for pid in [*a, *b]:
        (images / f"p{pid}_s{pid * 10}_img{pid}.png").write_bytes(b"png")
    info = {
        "schema_version": "1.0",
        "version": VERSION,
        "image_conversion": {"enabled": True, "function": "convert"},
        "filename_format": "{pid}_{sid}_{iid}.png",
    }
    (version_root / "images.yaml").write_text(yaml.safe_dump(info, sort_keys=False), encoding="utf-8")
    return version_root


def database(tmp_path: Path) -> Path:
    a, b = dictionaries()
    pids = [*a, *b]
    return make_db(tmp_path / "fake.db", [(p, "F", 50, 2150) for p in pids], [(p, "WHITE") for p in pids])


def split(config_path: Path, data_path: Path, seed: int) -> Path:
    a, b = dictionaries()
    split_datasets(a, b, SplitType.STANDARD, "fake_dataset", config_path, data_path, VERSION, random_state=seed)
    return config_path / VERSION / f"seed_{seed}" / "config" / "certificate.yaml"


@pytest.fixture(params=["same", "separate"])
def folders(request, tmp_path):
    """Папки сертификатов и данных совпадают или различаются."""
    config_path = tmp_path / "datasets" / TASK
    data_path = config_path if request.param == "same" else tmp_path / "disk" / TASK
    prepare_version(data_path)
    return config_path, data_path, database(tmp_path)


def test_split_without_demographics_is_error(folders):
    config_path, data_path, _ = folders
    with pytest.raises(FileNotFoundError, match="Demographics"):
        split(config_path, data_path, 1)
    assert not (config_path / VERSION / "seed_1").exists()


def test_split_with_changed_demographics_is_error(folders):
    config_path, data_path, db = folders
    csv_path = write_dataset_demographics(db, data_path, VERSION)
    csv_path.write_bytes(csv_path.read_bytes() + b"999,,,,,0\n")
    with pytest.raises(ValueError, match="sha256"):
        split(config_path, data_path, 1)
    assert not (config_path / VERSION / "seed_1").exists()


def test_split_writes_reference_and_loader_returns_path(folders):
    config_path, data_path, db = folders
    csv_path = write_dataset_demographics(db, data_path, VERSION)
    certificate_path = split(config_path, data_path, 1)
    certificate = yaml.safe_load(certificate_path.read_text(encoding="utf-8"))
    assert certificate["schema_version"] == "1.2"
    assert list(certificate["storage"]) == ["csv_root", "data_root", "demographics", "csv_filename_paths"]
    dataset = DatasetLoader().load(certificate_path)
    assert dataset.schema_version == "1.2"
    assert dataset.demographics_path == csv_path.resolve()


def test_loader_reads_certificate_without_reference(folders):
    config_path, data_path, db = folders
    write_dataset_demographics(db, data_path, VERSION)
    certificate_path = split(config_path, data_path, 1)
    make_old(certificate_path)
    dataset = DatasetLoader().load(certificate_path)
    assert dataset.schema_version == "1.1"
    assert dataset.demographics_path is None


def test_loader_does_not_check_that_file_exists(folders):
    config_path, data_path, db = folders
    csv_path = write_dataset_demographics(db, data_path, VERSION)
    certificate_path = split(config_path, data_path, 1)
    csv_path.unlink()
    dataset = DatasetLoader(validate_paths=True).load(certificate_path)
    assert dataset.demographics_path == csv_path.resolve()


def make_old(certificate_path: Path) -> None:
    """Сертификат как у v1.0.0: schema 1.1 без ссылки."""
    certificate = yaml.safe_load(certificate_path.read_text(encoding="utf-8"))
    certificate["schema_version"] = "1.1"
    del certificate["storage"]["demographics"]
    certificate_path.write_text(yaml.safe_dump(certificate, sort_keys=False, allow_unicode=True), encoding="utf-8")


def old_version(folders) -> tuple[Path, Path, Path, list[Path]]:
    config_path, data_path, db = folders
    csv_path = write_dataset_demographics(db, data_path, VERSION)
    certificates = [split(config_path, data_path, seed) for seed in (1, 2, 3)]
    for path in certificates:
        make_old(path)
    return config_path, data_path, csv_path, certificates


def test_link_adds_reference_and_backup(folders):
    config_path, data_path, csv_path, certificates = old_version(folders)
    old = {path: path.read_text(encoding="utf-8") for path in certificates}
    changed = link_demographics(config_path, data_path, VERSION)
    assert changed == certificates
    for path in certificates:
        backup = path.with_name("certificate.schema-1.1.yaml")
        assert backup.read_text(encoding="utf-8") == old[path]
        certificate = yaml.safe_load(path.read_text(encoding="utf-8"))
        before = yaml.safe_load(old[path])
        assert certificate["schema_version"] == "1.2"
        assert list(certificate) == list(before)
        assert list(certificate["storage"]) == ["csv_root", "data_root", "demographics", "csv_filename_paths"]
        for key in before:
            if key not in ("schema_version", "storage"):
                assert certificate[key] == before[key]
        assert DatasetLoader().load(path).demographics_path == csv_path.resolve()


def test_link_twice_changes_nothing(folders):
    config_path, data_path, _, certificates = old_version(folders)
    link_demographics(config_path, data_path, VERSION)
    hashes = {path: sha256(path) for path in certificates}
    assert link_demographics(config_path, data_path, VERSION) == []
    assert {path: sha256(path) for path in certificates} == hashes


def test_link_to_other_file_is_error(folders):
    config_path, data_path, _, certificates = old_version(folders)
    link_demographics(config_path, data_path, VERSION)
    certificate = yaml.safe_load(certificates[1].read_text(encoding="utf-8"))
    certificate["storage"]["demographics"] = {"path": "/elsewhere/demographics.csv", "path_type": "absolute"}
    certificates[1].write_text(yaml.safe_dump(certificate, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="другой файл"):
        link_demographics(config_path, data_path, VERSION)


def test_link_with_existing_backup_is_error_and_changes_nothing(folders):
    config_path, data_path, _, certificates = old_version(folders)
    certificates[2].with_name("certificate.schema-1.1.yaml").write_text("old: copy\n", encoding="utf-8")
    hashes = {path: sha256(path) for path in certificates}
    with pytest.raises(FileExistsError, match="certificate.schema-1.1.yaml"):
        link_demographics(config_path, data_path, VERSION)
    # Проверка идёт до записи: ни один сертификат не изменён.
    assert {path: sha256(path) for path in certificates} == hashes
    assert not certificates[0].with_name("certificate.schema-1.1.yaml").exists()


def test_link_requires_valid_demographics(folders):
    config_path, data_path, csv_path, _ = old_version(folders)
    (csv_path.parent / DEMOGRAPHICS_INFO).unlink()
    with pytest.raises(FileNotFoundError, match=DEMOGRAPHICS_INFO):
        link_demographics(config_path, data_path, VERSION)


def test_link_without_certificates_is_error(tmp_path):
    prepare_version(tmp_path / "data")
    write_dataset_demographics(database(tmp_path), tmp_path / "data", VERSION)
    with pytest.raises(FileNotFoundError, match="certificate.yaml"):
        link_demographics(tmp_path / "config", tmp_path / "data", VERSION)


def test_catalog_after_link_finds_same_seeds(folders):
    config_path, data_path, csv_path, _ = old_version(folders)
    before = DatasetCatalog.from_paths(config_path)
    link_demographics(config_path, data_path, VERSION)
    after = DatasetCatalog.from_paths(config_path)
    assert sorted(d.key for d in after.datasets) == sorted(d.key for d in before.datasets)
    assert len(after.datasets) == 3
    assert {d.demographics_path for d in after.datasets} == {csv_path.resolve()}
    assert csv_path.name == DEMOGRAPHICS_CSV
