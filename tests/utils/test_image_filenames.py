"""Одна функция разбора имени файла снимка (todo 8)."""

from pathlib import Path

import pandas as pd
import pytest

from utils.image_filenames import ImageName, filename_format_of, parse_image_filename

from ..experiment_management.fake_data import make_database, make_dataset, make_images

PNG = "{pid}_{sid}_{iid}.png"


def test_parse_converted_png_name():
    assert parse_image_filename("p10000032_s50414267_02aa804e-bde0afdd.png", PNG) == ImageName(
        patient_id=10000032, study_id=50414267, image_id="02aa804e-bde0afdd"
    )


def test_parse_accepts_relative_path():
    assert parse_image_filename(Path("images") / "p1_s2_abc.png", PNG).patient_id == 1


def test_parse_copied_original_name():
    name = parse_image_filename("p10_s20_abc-def.dcm", "{pid}_{sid}_{original file name}")
    assert name == ImageName(10, 20, "abc-def")


@pytest.mark.parametrize("filename", ["10000032_s5_x.png", "p1_s2_x.jpg", "p1_x.png", "p1_s2_.png"])
def test_parse_rejects_wrong_names(filename):
    with pytest.raises(ValueError, match="имя файла"):
        parse_image_filename(filename, PNG)


def test_unknown_format_is_an_error():
    with pytest.raises(ValueError, match="формат имени"):
        parse_image_filename("p1_s2_x.png", "{iid}.png")


def test_filename_format_from_certificate():
    assert filename_format_of({"generation": {"filename_format": PNG}}) == PNG
    with pytest.raises(ValueError, match="filename_format"):
        filename_format_of({"generation": {}})


def test_database_statistics_uses_common_parser(tmp_path):
    from utils.data_repository_utils import DatasetLoader
    from utils.database_statistics import get_dataset_split_demographics

    images = make_images(10, 2)
    version = make_dataset(tmp_path, seeds=(1,), images=images, image_size=4)
    database = make_database(tmp_path / "db.sqlite", images)
    dataset = DatasetLoader().load(version / "seed_1" / "config" / "certificate.yaml")
    table = get_dataset_split_demographics(dataset, database)
    assert len(table) == 10
    assert set(table["subject_id"]) == {image.subject_id for image in images}
    assert isinstance(table, pd.DataFrame)
