"""Шаг данных: манифест снимков запуска ``LoadedData`` (правила 5, 8).

Шаг данных не строит загрузчики: он отдаёт по каждой выборке и части список
``ImageRecord``. Загрузчик строит тот шаг, которому он нужен. Имя файла
разбирается один раз, здесь, общей функцией ``utils.image_filenames`` по
формату из сертификата выборки (todo 8).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from experiment_management.config.allowed_values import PARTS
from experiment_management.config.blocks import DataSelection, PngClassificationCohortDataConfig

from .base import DataStep, RunContext
from .registry import data_steps

if TYPE_CHECKING:
    from .harmonization import Harmonizer

LABELS = (0, 1)


@dataclass(frozen=True)
class ImageRecord:
    """Один снимок запуска: файл, идентификаторы из имени файла, выборка, часть, метка."""

    file: Path
    patient_id: int
    study_id: int
    image_id: str
    dataset: str
    part: str
    label: int


class LoadedData:
    """Манифест запуска: короткое имя выборки → часть → список ``ImageRecord``; гармонизаторы выборок."""

    def __init__(self, datasets: dict[str, dict[str, list[ImageRecord]]]) -> None:
        self.datasets = datasets
        self._harmonizers: dict[str, Harmonizer] = {}

    def records(self, dataset: str, part: str) -> list[ImageRecord]:
        return list(self.datasets[dataset][part])

    def select(self, selections: list[DataSelection]) -> list[ImageRecord]:
        """Снимки по списку «выборка и части» в порядке записи (``train_on``, ``fit_on`` …)."""
        result: list[ImageRecord] = []
        for selection in selections:
            for part in selection.parts:
                result.extend(self.datasets[selection.data][part])
        return result

    def all_records(self) -> list[ImageRecord]:
        """Все снимки всех выборок (включая копии) и всех частей; порядок выборок и частей фиксирован."""
        return [record for name in self.datasets for part in PARTS for record in self.datasets[name][part]]

    def set_harmonizer(self, dataset: str, harmonizer: Harmonizer) -> None:
        if dataset in self._harmonizers:
            raise ValueError(f"выборка {dataset} уже гармонизирована: цепочек гармонизаций нет")
        self._harmonizers[dataset] = harmonizer

    def harmonizer_of(self, dataset: str) -> Harmonizer | None:
        return self._harmonizers.get(dataset)


def read_part(csv_path: Path, dataset_version, short_name: str, part: str, filename_format: str) -> list[ImageRecord]:
    """Снимки одной части выборки по CSV (``filename``, ``label``)."""
    from utils.image_filenames import parse_image_filename

    records: list[ImageRecord] = []
    with csv_path.open("r", newline="", encoding="utf-8-sig") as stream:
        for line, row in enumerate(csv.DictReader(stream), start=2):
            try:
                label = int(row["label"])
            except (TypeError, ValueError):
                raise ValueError(f"{csv_path}, строка {line}: метка {row.get('label')!r} не целое число") from None
            if label not in LABELS:
                raise ValueError(f"{csv_path}, строка {line}: метка {label}, допустимы 0 и 1")
            file = dataset_version.resolve_image_path(row["filename"], require_exists=True)
            name = parse_image_filename(row["filename"], filename_format)
            records.append(
                ImageRecord(
                    file=file,
                    patient_id=name.patient_id,
                    study_id=name.study_id,
                    image_id=name.image_id,
                    dataset=short_name,
                    part=part,
                    label=label,
                )
            )
    return records


@data_steps.register("png_classification_cohort")
class PngClassificationCohortDataStep(DataStep):
    """PNG-выборки классификации: читает сертификаты сидов запуска и CSV частей."""

    config: PngClassificationCohortDataConfig

    def run(self, ctx: RunContext) -> None:
        from utils.data_repository_utils import DatasetLoader
        from utils.image_filenames import filename_format_of

        loader = DatasetLoader(validate_paths=True, validate_csv_headers=True, require_all_splits=True)
        datasets: dict[str, dict[str, list[ImageRecord]]] = {}
        for name in self.config.datasets:
            folder = ctx.paths.dataset_folders[name]
            version = loader.load(folder / "config" / "certificate.yaml")
            filename_format = filename_format_of(version.certificate)
            datasets[name] = {
                part: read_part(version.get_split(part).csv_path, version, name, part, filename_format)
                for part in PARTS
            }
            for part, records in datasets[name].items():
                if not records:
                    raise ValueError(f"выборка {name}: часть {part} пуста ({folder})")
        ctx.data = LoadedData(datasets)
        return None
