"""Разбор имени файла снимка: одна общая функция (todo 8).

Имя файла собирает ``filtering_utils._image_filename``; его формат записан в
сертификате выборки (``generation.filename_format``). По названию формата
выбирается разбор, который возвращает пациента, исследование и снимок.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ImageName:
    """Пациент (``subject_id`` MIMIC), исследование (``study_id``) и снимок из имени файла."""

    patient_id: int
    study_id: int
    image_id: str


# Название формата из сертификата → выражение для имени файла (без папок).
_FORMATS: dict[str, re.Pattern[str]] = {
    # Конвертированный снимок: {pid}_{sid}_{iid}.png, pid = p<subject>, sid = s<study>.
    "{pid}_{sid}_{iid}.png": re.compile(r"p(\d+)_s(\d+)_(.+)\.png"),
    # Скопированный исходный файл: {pid}_{sid}_{исходное имя}; снимок — исходное имя без расширения.
    "{pid}_{sid}_{original file name}": re.compile(r"p(\d+)_s(\d+)_(.+?)(?:\.[^.]+)?"),
}


def known_formats() -> list[str]:
    return sorted(_FORMATS)


def parse_image_filename(filename: str | Path, filename_format: str) -> ImageName:
    """Пациент, исследование и снимок по имени файла ``filename`` формата ``filename_format``."""
    try:
        pattern = _FORMATS[filename_format]
    except KeyError:
        raise ValueError(
            f"неизвестный формат имени файла {filename_format!r}, известны: {', '.join(known_formats())}"
        ) from None
    name = Path(str(filename)).name
    match = pattern.fullmatch(name)
    if match is None or not match.group(3):
        raise ValueError(f"имя файла {name!r} не соответствует формату {filename_format!r}")
    return ImageName(patient_id=int(match.group(1)), study_id=int(match.group(2)), image_id=match.group(3))


def filename_format_of(certificate: Mapping[str, Any]) -> str:
    """Название формата имени файла из сертификата выборки."""
    generation = certificate.get("generation")
    value = generation.get("filename_format") if isinstance(generation, Mapping) else None
    if not isinstance(value, str) or not value:
        raise ValueError("в сертификате выборки нет generation.filename_format")
    return value
