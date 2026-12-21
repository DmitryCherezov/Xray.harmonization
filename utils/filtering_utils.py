from __future__ import annotations

import os
from datetime import datetime, timezone

import yaml
import csv
import random
import shutil
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Callable, Sequence

import numpy as np
from PIL import Image

from utils.dataset_demographics import (
    CERTIFICATE_SCHEMA_VERSION,
    require_dataset_demographics,
)
from utils.templates_split import (
    ClinicalCondition,
    DetectorType,
    DISEASE_COLUMNS,
    SplitNames,
    SplitType,
    View,
    BinaryClassDatasetSplitStatistic,
    BinaryClassDatasetReadError
)


def _calculate_split_counts(
    number_of_patients: int,
    fractions: Sequence[float],
) -> list[int]:
    """
    Convert fractional split sizes into integer patient counts.

    The returned counts always sum to number_of_patients.
    """
    raw_counts = [number_of_patients * fraction for fraction in fractions]
    counts = [int(value) for value in raw_counts]

    remaining = number_of_patients - sum(counts)

    fractional_parts = [
        raw - integer
        for raw, integer in zip(raw_counts, counts)
    ]

    order = sorted(
        range(len(fractions)),
        key=lambda index: fractional_parts[index],
        reverse=True,
    )

    for index in order[:remaining]:
        counts[index] += 1

    return counts


def _random_patient_partition(
    patient_ids: Sequence[int],
    split_names: Sequence[SplitNames],
    patient_quotas: Sequence[int],
    random_state: int,
) -> dict[SplitNames, list[int]]:
    """
    Randomly assign patients to splits with exact patient quotas.

    Patients are shuffled with random_state and cut into consecutive
    groups of the requested sizes. The number of images per patient is
    not used, so every patient has the same chance to be placed in any
    split, and different seeds give independent random splits.
    """
    if len(split_names) != len(patient_quotas):
        raise ValueError(
            "split_names and patient_quotas must have the same length."
        )

    if any(quota < 0 for quota in patient_quotas):
        raise ValueError("Patient quotas must not be negative.")

    if sum(patient_quotas) != len(patient_ids):
        raise ValueError(
            "The patient quotas must sum to the number of patients."
        )

    # Sort first, so that the result depends only on the patient IDs and
    # random_state, not on the order of the input dictionary.
    shuffled_patients = sorted(patient_ids)
    random.Random(random_state).shuffle(shuffled_patients)

    partition: dict[SplitNames, list[int]] = {}
    start = 0

    for split_name, quota in zip(split_names, patient_quotas):
        partition[split_name] = shuffled_patients[start:start + quota]
        start += quota

    return partition


def _split_60_20_20(
    patient_images: dict[int, list[str]],
    random_state: int,
) -> dict[SplitNames, list[int]]:
    """
    Randomly split one dictionary into 60%, 20%, and 20% of its
    patients (patient-level split).
    """
    split_names = tuple(SplitNames)

    patient_quotas = _calculate_split_counts(
        len(patient_images),
        (0.60, 0.20, 0.20),
    )

    return _random_patient_partition(
        patient_ids=list(patient_images),
        split_names=split_names,
        patient_quotas=patient_quotas,
        random_state=random_state,
    )


def _split_balanced_training(
    dictionary_a: dict[int, list[str]],
    dictionary_b: dict[int, list[str]],
    random_state: int,
) -> tuple[
    dict[SplitNames, list[int]],
    dict[SplitNames, list[int]],
]:
    """
    Create training sets with an equal number of patients per class.

    Both training sets contain 60% of the patient count of the smaller
    dictionary. Patients are chosen at random; the number of images per
    patient is not balanced (class balance by images is handled during
    training, see balance_training in the data module).

    Remaining patients from each dictionary are divided equally between
    validation and test.
    """
    smaller_patient_count = min(
        len(dictionary_a),
        len(dictionary_b),
    )

    training_patient_count = round(
        0.60 * smaller_patient_count
    )

    def split_one_dictionary(
        patient_images: dict[int, list[str]],
        seed: int,
    ) -> dict[SplitNames, list[int]]:
        remaining_patient_count = (
            len(patient_images) - training_patient_count
        )

        validation_count, test_count = _calculate_split_counts(
            remaining_patient_count,
            (0.50, 0.50),
        )

        return _random_patient_partition(
            patient_ids=list(patient_images),
            split_names=tuple(SplitNames),
            patient_quotas=(
                training_patient_count,
                validation_count,
                test_count,
            ),
            random_state=seed,
        )

    split_a = split_one_dictionary(
        dictionary_a,
        random_state,
    )

    split_b = split_one_dictionary(
        dictionary_b,
        random_state + 10_000,
    )

    return split_a, split_b


def _prepare_array_for_png(image_array: np.ndarray) -> np.ndarray:
    """
    Convert an image array into a PNG-compatible NumPy array.
    """
    array = np.asarray(image_array)
    array = np.squeeze(array)

    if array.ndim not in (2, 3):
        raise ValueError(
            "The converting function must return a 2D grayscale image "
            "or a 3D color image."
        )

    if np.issubdtype(array.dtype, np.floating):
        finite_mask = np.isfinite(array)

        if not finite_mask.any():
            raise ValueError(
                "The converted image contains no finite values."
            )

        minimum = array[finite_mask].min()
        maximum = array[finite_mask].max()

        if maximum > minimum:
            array = (
                (array - minimum)
                / (maximum - minimum)
                * 255
            )
        else:
            array = np.zeros_like(array)

        array = np.nan_to_num(
            array,
            nan=0,
            posinf=255,
            neginf=0,
        ).astype(np.uint8)

    elif array.dtype == np.bool_:
        array = array.astype(np.uint8) * 255

    elif np.issubdtype(array.dtype, np.integer):
        minimum = array.min()
        maximum = array.max()

        if minimum >= 0 and maximum <= 255:
            array = array.astype(np.uint8)
        elif minimum >= 0 and maximum <= 65535:
            array = array.astype(np.uint16)
        else:
            if maximum > minimum:
                array = (
                    (array.astype(np.float32) - minimum)
                    / (maximum - minimum)
                    * 255
                ).astype(np.uint8)
            else:
                array = np.zeros_like(
                    array,
                    dtype=np.uint8,
                )
    else:
        raise TypeError(
            f"Unsupported image dtype: {array.dtype}"
        )

    return array


def filter_images(
    db_path: str | Path,
    kvp: float,
    detector_type: DetectorType,
    mas_range: Sequence[float],
    clinical_condition: ClinicalCondition,
    view: View,
) -> dict[int, list[str]]:
    """
    Filter images stored in a SQLite database.

    For a particular finding, the corresponding label must equal 1.

    For ClinicalCondition.HEALTHY, every disease label in
    DISEASE_COLUMNS must explicitly equal 0. Values of -1 or NULL
    are therefore excluded.
    """
    db_path = Path(db_path)

    if not db_path.is_file():
        raise FileNotFoundError(
            f"SQLite database was not found: {db_path}"
        )

    # Runtime validation is retained even though the parameters are typed.
    # This also produces a clear error if a raw invalid string is passed.
    try:
        detector_type = DetectorType(detector_type)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in DetectorType)
        raise ValueError(
            f"Unknown detector type: {detector_type!r}. "
            f"Allowed values are: {allowed}."
        ) from exc

    try:
        clinical_condition = ClinicalCondition(clinical_condition)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in ClinicalCondition)
        raise ValueError(
            f"Unknown clinical condition: {clinical_condition!r}. "
            f"Allowed values are: {allowed}."
        ) from exc

    try:
        view = View(view)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in View)
        raise ValueError(
            f"Unknown view: {view!r}. Allowed values are: {allowed}."
        ) from exc

    if len(mas_range) != 2:
        raise ValueError(
            "mas_range must contain exactly two values: "
            "(minimum_mAs, maximum_mAs)."
        )

    min_mas, max_mas = map(float, mas_range)

    if min_mas > max_mas:
        raise ValueError(
            f"Invalid mAs range: minimum {min_mas} is greater than "
            f"maximum {max_mas}."
        )

    if clinical_condition is ClinicalCondition.HEALTHY:
        clinical_filter = " AND ".join(
            f"cd.{column} = 0"
            for column in DISEASE_COLUMNS
        )
    else:
        # The column name comes from ClinicalCondition, not arbitrary input.
        clinical_filter = (
            f"cd.{clinical_condition.value} = 1"
        )

    query = f"""
        SELECT
            s.subject_id,
            i.file_path
        FROM studies AS s
        INNER JOIN images AS i
            ON i.study_id = s.study_id
        INNER JOIN image_acquisition AS ia
            ON ia.image_id = i.image_id
        INNER JOIN chexpert_diagnosis AS cd
            ON cd.study_id = s.study_id
        WHERE ia.kvp = ?
          AND ia.detector_type_code = ?
          AND ia.exposure_mas BETWEEN ? AND ?
          AND ia.view_code = ?
          AND i.file_path IS NOT NULL
          AND {clinical_filter}
        ORDER BY
            s.subject_id,
            i.file_path
    """

    parameters: tuple[float, str, float, float, str] = (
        float(kvp),
        detector_type.value,
        min_mas,
        max_mas,
        view.value,
    )

    images_by_patient: defaultdict[int, list[str]] = defaultdict(list)

    with sqlite3.connect(db_path) as connection:
        cursor = connection.execute(query, parameters)

        for subject_id, file_path in cursor:
            images_by_patient[int(subject_id)].append(str(file_path))

    return dict(images_by_patient)


def merge_image_dictionaries(
    *dictionaries: dict[int, list[str]],
) -> dict[int, list[str]]:
    """
    Union of image dictionaries {subject_id: [file paths]} by patient.

    Each image path occurs once (a study may carry several of the
    merged labels). The order is the same as in filter_images: patients
    by subject_id, images of a patient by file path. The inputs are not
    modified.
    """
    merged: defaultdict[int, set[str]] = defaultdict(set)

    for dictionary in dictionaries:
        for subject_id, paths in dictionary.items():
            merged[int(subject_id)].update(str(path) for path in paths)

    return {
        subject_id: sorted(merged[subject_id])
        for subject_id in sorted(merged)
    }


def filter_images_any_condition(
    db_path: str | Path,
    kvp: float,
    detector_type: DetectorType,
    mas_range: Sequence[float],
    clinical_conditions: Sequence[ClinicalCondition],
    view: View,
) -> dict[int, list[str]]:
    """
    Images of one acquisition domain where at least one of the findings
    in clinical_conditions equals 1 (other labels are not restricted).

    Used for the merged cardiac class of the diagnostic cohorts:
    cardiomegaly = 1 OR enlarged_cardiomediastinum = 1. One filter_images
    call per finding; the results are merged with
    merge_image_dictionaries (no repeated images, same order as
    filter_images). ClinicalCondition.HEALTHY is not a finding and is
    rejected.
    """
    conditions = [
        ClinicalCondition(condition)
        for condition in clinical_conditions
    ]

    if not conditions:
        raise ValueError("clinical_conditions пуст: нужна хотя бы одна болезнь.")

    if ClinicalCondition.HEALTHY in conditions:
        raise ValueError(
            "ClinicalCondition.HEALTHY is not a finding: use filter_images "
            "for the healthy class."
        )

    return merge_image_dictionaries(
        *(
            filter_images(
                db_path,
                kvp,
                detector_type,
                mas_range,
                condition,
                view,
            )
            for condition in conditions
        )
    )


def filter_patients(
    images_dict_1: dict[int, list[str]],
    images_dict_2: dict[int, list[str]],
) -> list[int]:
    """
    Return patient IDs present in both dictionaries.
    """
    intersecting_pids = images_dict_1.keys() & images_dict_2.keys()
    return list(intersecting_pids)


def clear_patients(
    images_dict_1: dict[int, list[str]],
    images_dict_2: dict[int, list[str]],
    pids: list[int],
) -> None:
    """
    Delete the specified patient IDs from the dictionary containing
    the largest number of patients.

    The input dictionary is modified in place. Nothing is returned.

    If both dictionaries have the same number of keys, images_dict_1
    is selected.
    """
    if len(images_dict_1) >= len(images_dict_2):
        largest_dict = images_dict_1
    else:
        largest_dict = images_dict_2

    for pid in pids:
        largest_dict.pop(pid, None)





def _validate_version(version: str) -> str:
    """
    Validate that version is a single directory name, not a path.
    """
    if not isinstance(version, str):
        raise TypeError("version must be a string.")

    if not version:
        raise ValueError("version must not be empty.")

    if version != version.strip():
        raise ValueError(
            "version must not contain leading or trailing whitespace."
        )

    version_path = Path(version)

    if (
        version in {".", ".."}
        or version_path.is_absolute()
        or bool(version_path.drive)
        or "/" in version
        or "\\" in version
        or len(version_path.parts) != 1
    ):
        raise ValueError(
            "version must be a single directory name. "
            "Absolute paths, '.', '..', '/' and '\\' are not allowed."
        )

    return version


def _path_reference(
    target_path: Path,
    certificate_directory: Path,
) -> dict[str, str]:
    """
    Create a path reference for certificate.yaml.

    Relative paths are preferred. On Windows, an absolute path is used
    when target_path and certificate_directory are on different drives.
    """
    target_path = target_path.resolve()
    certificate_directory = certificate_directory.resolve()

    try:
        relative_path = os.path.relpath(
            target_path,
            start=certificate_directory,
        )
    except ValueError:
        return {
            "path": str(target_path),
            "path_type": "absolute",
        }

    return {
        "path": Path(relative_path).as_posix(),
        "path_type": "relative",
        "relative_to": "certificate_directory",
    }


###############################################################################
#   DATASET IMAGES AND SEED SPLITS
#
#   One dataset version stores its images once and any number of seed
#   splits that reference them:
#
#       data_path/
#           version/
#               images/                 converted images, shared by all seeds
#               images.yaml             conversion information
#               demographics.csv        patients of the version (todo 21,
#               demographics.yaml       utils.dataset_demographics)
#
#       config_path/
#           version/
#               seed_<N>/
#                   config/
#                       csv/
#                           training.csv
#                           validation.csv
#                           test.csv
#                       certificate.yaml
#
#   config_path and data_path may point to the same task directory.
###############################################################################

IMAGES_DIRECTORY_NAME = "images"
IMAGES_INFO_FILENAME = "images.yaml"
SEED_DIRECTORY_PREFIX = "seed_"


def _validate_seed(seed: int) -> int:
    """
    Validate that seed is a non-negative integer.
    """
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
        raise TypeError(
            f"seed must be an integer. Received: {seed!r}"
        )

    seed = int(seed)

    if seed < 0:
        raise ValueError(
            f"seed must be a non-negative integer. Received: {seed}"
        )

    return seed


def seed_directory_name(seed: int) -> str:
    """
    Return the directory name of one seed split: seed_<N>.
    """
    return f"{SEED_DIRECTORY_PREFIX}{_validate_seed(seed)}"


def _image_filename(
    source_path: Path,
    converted: bool,
) -> str:
    """
    Build the output filename of one source image.

    The format is the same as in the previous dataset versions:

        converted image:  {pid}_{sid}_{iid}.png
        copied image:     {pid}_{sid}_{original file name}

    pid is the patient folder, sid is the study folder, and iid is the
    source file name without its extension.
    """
    pid = source_path.parent.parent.name
    sid = source_path.parent.name

    if converted:
        return f"{pid}_{sid}_{source_path.stem}.png"

    return f"{pid}_{sid}_{source_path.name}"


def _conversion_info(
    image_converting_function: Callable[[str | Path], np.ndarray] | None,
) -> dict[str, object]:
    """
    Describe the image conversion for images.yaml and certificate.yaml.
    """
    return {
        "enabled": image_converting_function is not None,
        "function": (
            getattr(
                image_converting_function,
                "__qualname__",
                None,
            )
            if image_converting_function is not None
            else None
        ),
    }


def _read_images_info(
    images_info_path: Path,
) -> dict[str, object]:
    """
    Read images.yaml written by prepare_dataset_images.
    """
    with images_info_path.open(
        "r",
        encoding="utf-8",
    ) as info_file:
        content = yaml.safe_load(info_file)

    if not isinstance(content, dict):
        raise ValueError(
            f"Invalid images information file: {images_info_path}"
        )

    return content


def prepare_dataset_images(
    dictionary_a: dict[int, list[str]],
    dictionary_b: dict[int, list[str]],
    data_path: str | Path,
    version: str,
    image_converting_function: Callable[[str | Path], np.ndarray] | None = None,
    progress_every: int = 1000,
) -> dict[str, list[str]]:
    """
    Convert (or copy) all images of one dataset version once.

    dictionary_a represents the negative class, label 0.
    dictionary_b represents the positive class, label 1.

    Images are written to:

        data_path / version / "images"

    and the conversion information to:

        data_path / version / "images.yaml"

    Seed splits created later by split_datasets only reference these
    images, so the slow conversion runs once per version, not once per
    seed.

    Images that already exist in the images directory are not converted
    again. An interrupted run can therefore be restarted with the same
    arguments. The conversion function of an existing version cannot be
    changed: create a new version instead.

    Images that cannot be read, converted, copied, or saved are skipped
    and returned in the error report.

    Returns
    -------
    dict[str, list[str]]
        Source paths of failed images:
        {"negative": [...], "positive": [...]}
    """
    version = _validate_version(version)

    data_version_root = Path(data_path).expanduser() / version
    images_root = data_version_root / IMAGES_DIRECTORY_NAME
    images_info_path = data_version_root / IMAGES_INFO_FILENAME

    conversion = _conversion_info(image_converting_function)
    converted = image_converting_function is not None

    created_at = datetime.now(timezone.utc).isoformat()

    if images_info_path.exists():
        existing_info = _read_images_info(images_info_path)
        existing_conversion = existing_info.get("image_conversion")

        if existing_conversion != conversion:
            raise ValueError(
                "The images of this version were prepared with a "
                f"different conversion: {existing_conversion}. "
                f"Requested: {conversion}. Create a new version instead."
            )

        created_at = str(
            existing_info.get("created_at", created_at)
        )

    images_root.mkdir(
        parents=True,
        exist_ok=True,
    )

    error_report: dict[str, list[str]] = {
        "negative": [],
        "positive": [],
    }

    counts = {
        class_name: {
            "source": 0,
            "converted_now": 0,
            "already_present": 0,
            "failed": 0,
        }
        for class_name in ("negative", "positive")
    }

    total_images = sum(
        len(paths)
        for dictionary in (dictionary_a, dictionary_b)
        for paths in dictionary.values()
    )
    processed_images = 0

    for class_name, patient_dictionary in (
        ("negative", dictionary_a),
        ("positive", dictionary_b),
    ):
        for source_paths in patient_dictionary.values():
            for source_path_value in source_paths:
                source_path = Path(source_path_value)
                counts[class_name]["source"] += 1
                processed_images += 1

                destination_path = (
                    images_root
                    / _image_filename(source_path, converted)
                )

                if destination_path.is_file():
                    counts[class_name]["already_present"] += 1
                else:
                    # Write to a temporary file first, so that an
                    # interrupted run never leaves a broken image under
                    # the final name.
                    temporary_path = destination_path.with_name(
                        destination_path.name + ".part"
                    )

                    try:
                        if not source_path.is_file():
                            raise FileNotFoundError(
                                f"Image was not found: {source_path}"
                            )

                        if converted:
                            image_array = _prepare_array_for_png(
                                image_converting_function(source_path)
                            )

                            Image.fromarray(image_array).save(
                                temporary_path,
                                format="PNG",
                            )
                        else:
                            shutil.copy2(
                                source_path,
                                temporary_path,
                            )

                        temporary_path.replace(destination_path)

                    except Exception as error:
                        if temporary_path.exists():
                            temporary_path.unlink()

                        error_report[class_name].append(
                            str(source_path)
                        )
                        counts[class_name]["failed"] += 1

                        print(
                            f"Failed image: {source_path}. "
                            f"Error: {error}"
                        )

                    else:
                        counts[class_name]["converted_now"] += 1

                if (
                    progress_every > 0
                    and processed_images % progress_every == 0
                ):
                    print(
                        f"Processed images: "
                        f"{processed_images} / {total_images}"
                    )

    total_counts = {
        key: (
            counts["negative"][key]
            + counts["positive"][key]
        )
        for key in counts["negative"]
    }

    images_info = {
        "schema_version": "1.0",
        "version": version,
        "created_at": created_at,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "image_conversion": conversion,
        "filename_format": (
            "{pid}_{sid}_{iid}.png"
            if converted
            else "{pid}_{sid}_{original file name}"
        ),
        "counts": {
            "negative": counts["negative"],
            "positive": counts["positive"],
            "total": total_counts,
        },
    }

    with images_info_path.open(
        "w",
        encoding="utf-8",
    ) as info_file:
        yaml.safe_dump(
            images_info,
            info_file,
            sort_keys=False,
            allow_unicode=True,
        )

    print(
        f"Images ready: converted now {total_counts['converted_now']}, "
        f"already present {total_counts['already_present']}, "
        f"failed {total_counts['failed']}."
    )

    return error_report


def split_datasets(
    dictionary_a: dict[int, list[str]],
    dictionary_b: dict[int, list[str]],
    split_type: SplitType,
    dataset_name: str,
    config_path: str | Path,
    data_path: str | Path,
    version: str,
    random_state: int = 42,
) -> tuple[
    dict[BinaryClassDatasetSplitStatistic, int],
    dict[BinaryClassDatasetReadError, list[str]],
]:
    """
    Split two image dictionaries for one seed and write the split files.

    The images must be prepared first with prepare_dataset_images,
    using the same dictionaries, data_path, and version, and the
    demographics file of the version must exist (Demographics cell,
    utils.dataset_demographics.write_dataset_demographics). The
    certificate (schema 1.2) references it as storage.demographics.

    dictionary_a represents the negative class, label 0.
    dictionary_b represents the positive class, label 1.

    random_state is the split seed. The generated structure is:

        config_path/
            version/
                seed_<random_state>/
                    config/
                        csv/
                            training.csv
                            validation.csv
                            test.csv
                        certificate.yaml

    No images are copied. Filenames in the CSV files are relative to the
    shared images directory:

        data_path / version / "images"

    If the seed directory already exists, FileExistsError is raised.
    Other seeds of the same version are not affected.

    Patient statistics contain the number of patients assigned to each
    split. Image statistics contain only images present in the images
    directory. Images missing there (for example, because their
    conversion failed) are added to error_report.

    If a fatal error occurs after output creation begins, the seed
    directory created by this call is removed.

    Returns
    -------
    tuple
        (
            split_report,
            error_report,
        )
    """
    try:
        split_type = SplitType(split_type)
    except ValueError as exc:
        allowed = ", ".join(
            item.value
            for item in SplitType
        )

        raise ValueError(
            f"Unknown split type: {split_type!r}. "
            f"Allowed values are: {allowed}."
        ) from exc

    if not isinstance(dataset_name, str):
        raise TypeError("dataset_name must be a string.")

    dataset_name = dataset_name.strip()

    if not dataset_name:
        raise ValueError("dataset_name must not be empty.")

    version = _validate_version(version)
    random_state = _validate_seed(random_state)

    overlapping_patients = set(dictionary_a) & set(dictionary_b)

    if overlapping_patients:
        raise ValueError(
            f"The two dictionaries contain "
            f"{len(overlapping_patients)} overlapping patient IDs. "
            "Remove overlapping patients before splitting."
        )

    if not dictionary_a:
        raise ValueError("dictionary_a is empty.")

    if not dictionary_b:
        raise ValueError("dictionary_b is empty.")

    config_path = Path(config_path).expanduser()
    data_path = Path(data_path).expanduser()

    data_version_root = data_path / version
    images_root = data_version_root / IMAGES_DIRECTORY_NAME
    images_info_path = data_version_root / IMAGES_INFO_FILENAME

    if not images_root.is_dir() or not images_info_path.is_file():
        raise FileNotFoundError(
            f"Prepared images were not found in {data_version_root}. "
            "Run prepare_dataset_images for this version first."
        )

    # Patient demographics of the version (todo 21): required, unchanged.
    demographics_path = require_dataset_demographics(
        data_path,
        version,
    )

    images_info = _read_images_info(images_info_path)
    conversion = images_info.get("image_conversion", {})
    converted = bool(
        isinstance(conversion, dict)
        and conversion.get("enabled")
    )

    seed_root = (
        config_path
        / version
        / seed_directory_name(random_state)
    )

    if seed_root.exists():
        raise FileExistsError(
            f"Seed split already exists: {seed_root}"
        )

    config_root = seed_root / "config"
    csv_root = config_root / "csv"

    split_names = tuple(SplitNames)

    if split_type is SplitType.BALANCED:
        splits_a, splits_b = _split_balanced_training(
            dictionary_a=dictionary_a,
            dictionary_b=dictionary_b,
            random_state=random_state,
        )
    else:
        splits_a = _split_60_20_20(
            patient_images=dictionary_a,
            random_state=random_state,
        )

        splits_b = _split_60_20_20(
            patient_images=dictionary_b,
            random_state=random_state + 10_000,
        )

    patient_statistic_keys: dict[
        tuple[SplitNames, int],
        BinaryClassDatasetSplitStatistic,
    ] = {
        (SplitNames.TRAINING, 1): BinaryClassDatasetSplitStatistic.TRAIN_POSITIVE_PATIENT_NUM,
        (SplitNames.TRAINING, 0): BinaryClassDatasetSplitStatistic.TRAIN_NEGATIVE_PATIENT_NUM,
        (SplitNames.VALIDATION, 1): BinaryClassDatasetSplitStatistic.VALIDATION_POSITIVE_PATIENT_NUM,
        (SplitNames.VALIDATION, 0): BinaryClassDatasetSplitStatistic.VALIDATION_NEGATIVE_PATIENT_NUM,
        (SplitNames.TEST, 1): BinaryClassDatasetSplitStatistic.TEST_POSITIVE_PATIENT_NUM,
        (SplitNames.TEST, 0): BinaryClassDatasetSplitStatistic.TEST_NEGATIVE_PATIENT_NUM,
    }

    image_statistic_keys: dict[
        tuple[SplitNames, int],
        BinaryClassDatasetSplitStatistic,
    ] = {
        (SplitNames.TRAINING, 1): BinaryClassDatasetSplitStatistic.TRAIN_POSITIVE_IMAGE_NUM,
        (SplitNames.TRAINING, 0): BinaryClassDatasetSplitStatistic.TRAIN_NEGATIVE_IMAGE_NUM,
        (SplitNames.VALIDATION, 1): BinaryClassDatasetSplitStatistic.VALIDATION_POSITIVE_IMAGE_NUM,
        (SplitNames.VALIDATION, 0): BinaryClassDatasetSplitStatistic.VALIDATION_NEGATIVE_IMAGE_NUM,
        (SplitNames.TEST, 1): BinaryClassDatasetSplitStatistic.TEST_POSITIVE_IMAGE_NUM,
        (SplitNames.TEST, 0): BinaryClassDatasetSplitStatistic.TEST_NEGATIVE_IMAGE_NUM,
    }

    error_report_keys: dict[
        tuple[SplitNames, int],
        BinaryClassDatasetReadError,
    ] = {
        (SplitNames.TRAINING, 1): BinaryClassDatasetReadError.TRAIN_POSITIVE,
        (SplitNames.TRAINING, 0): BinaryClassDatasetReadError.TRAIN_NEGATIVE,
        (SplitNames.VALIDATION, 1): BinaryClassDatasetReadError.VALIDATION_POSITIVE,
        (SplitNames.VALIDATION, 0): BinaryClassDatasetReadError.VALIDATION_NEGATIVE,
        (SplitNames.TEST, 1): BinaryClassDatasetReadError.TEST_POSITIVE,
        (SplitNames.TEST, 0): BinaryClassDatasetReadError.TEST_NEGATIVE,
    }

    split_report: dict[
        BinaryClassDatasetSplitStatistic,
        int,
    ] = {
        statistic: 0
        for statistic in BinaryClassDatasetSplitStatistic
    }

    error_report: dict[
        BinaryClassDatasetReadError,
        list[str],
    ] = {
        error_type: []
        for error_type in BinaryClassDatasetReadError
    }

    # Patient counts are based on the split assignment, regardless of
    # whether all images are available.
    for label, patient_splits in (
        (0, splits_a),
        (1, splits_b),
    ):
        for split_name in split_names:
            split_report[
                patient_statistic_keys[split_name, label]
            ] = len(patient_splits[split_name])

    csv_rows: dict[
        SplitNames,
        list[dict[str, str | int]],
    ] = {
        split_name: []
        for split_name in split_names
    }

    for label, patient_dictionary, patient_splits in (
        (0, dictionary_a, splits_a),
        (1, dictionary_b, splits_b),
    ):
        for split_name in split_names:
            image_statistic_key = image_statistic_keys[split_name, label]
            error_report_key = error_report_keys[split_name, label]

            for patient_id in patient_splits[split_name]:
                for source_path_value in patient_dictionary[patient_id]:
                    source_path = Path(source_path_value)
                    filename = _image_filename(source_path, converted)

                    if not (images_root / filename).is_file():
                        error_report[error_report_key].append(
                            str(source_path)
                        )
                        continue

                    split_report[image_statistic_key] += 1

                    # Relative to data_path / version / "images".
                    csv_rows[split_name].append(
                        {
                            "filename": filename,
                            "label": label,
                        }
                    )

    seed_root_created = False

    try:
        seed_root.mkdir(
            parents=True,
            exist_ok=False,
        )
        seed_root_created = True

        csv_root.mkdir(
            parents=True,
            exist_ok=False,
        )

        csv_paths: dict[SplitNames, Path] = {}

        for split_name in split_names:
            csv_path = csv_root / f"{split_name.value}.csv"
            csv_paths[split_name] = csv_path

            with csv_path.open(
                "w",
                newline="",
                encoding="utf-8",
            ) as csv_file:
                writer = csv.DictWriter(
                    csv_file,
                    fieldnames=[
                        "filename",
                        "label",
                    ],
                )

                writer.writeheader()
                writer.writerows(csv_rows[split_name])

        def _class_counts(
            values: dict[int, int],
        ) -> dict[str, int]:
            return {
                "negative": values[0],
                "positive": values[1],
                "total": values[0] + values[1],
            }

        split_certificate: dict[str, dict[str, object]] = {}

        for split_name in split_names:
            split_certificate[split_name.value] = {
                "csv": (
                    Path("csv")
                    / csv_paths[split_name].name
                ).as_posix(),

                # All splits share the images directory (data_root).
                "data_directory": ".",

                "patients": _class_counts({
                    label: split_report[
                        patient_statistic_keys[split_name, label]
                    ]
                    for label in (0, 1)
                }),

                "images": _class_counts({
                    label: split_report[
                        image_statistic_keys[split_name, label]
                    ]
                    for label in (0, 1)
                }),

                "failed_images": _class_counts({
                    label: len(
                        error_report[
                            error_report_keys[split_name, label]
                        ]
                    )
                    for label in (0, 1)
                }),
            }

        def _total(
            per_split: str,
        ) -> dict[str, int]:
            return {
                key: sum(
                    split_certificate[split_name.value][per_split][key]
                    for split_name in split_names
                )
                for key in ("negative", "positive", "total")
            }

        source_image_counts = {
            "negative": sum(
                len(paths)
                for paths in dictionary_a.values()
            ),
            "positive": sum(
                len(paths)
                for paths in dictionary_b.values()
            ),
        }

        source_image_counts["total"] = (
            source_image_counts["negative"]
            + source_image_counts["positive"]
        )

        certificate = {
            "schema_version": CERTIFICATE_SCHEMA_VERSION,

            "dataset": {
                "name": dataset_name,
                "version": version,
                "seed": random_state,
                "task_type": "binary_classification",
                "created_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            },

            "classes": {
                "negative": {
                    "label": 0,
                    "source": "dictionary_a",
                },
                "positive": {
                    "label": 1,
                    "source": "dictionary_b",
                },
            },

            "generation": {
                "split_type": split_type.value,
                "random_state": random_state,
                "image_conversion": conversion,
                "filename_format": images_info.get("filename_format"),
            },

            "storage": {
                # Relative to the directory containing certificate.yaml.
                "csv_root": _path_reference(
                    csv_root,
                    config_root,
                ),

                # Shared images directory of the version. Relative when
                # possible, absolute on different Windows drives.
                "data_root": _path_reference(
                    images_root,
                    config_root,
                ),

                # demographics.csv of the version (todo 21); its sha256
                # is in demographics.yaml next to it.
                "demographics": _path_reference(
                    demographics_path,
                    config_root,
                ),

                "csv_filename_paths": {
                    "path_type": "relative",
                    "relative_to": "data_root",
                },
            },

            "splits": split_certificate,

            "totals": {
                "patients": {
                    "negative": len(dictionary_a),
                    "positive": len(dictionary_b),
                    "total": (
                        len(dictionary_a)
                        + len(dictionary_b)
                    ),
                },

                "source_images": source_image_counts,
                "saved_images": _total("images"),
                "failed_images": _total("failed_images"),
            },
        }

        with (config_root / "certificate.yaml").open(
            "w",
            encoding="utf-8",
        ) as certificate_file:
            yaml.safe_dump(
                certificate,
                certificate_file,
                sort_keys=False,
                allow_unicode=True,
            )

    except Exception:
        # Remove only the seed directory created by this call.
        if seed_root_created and seed_root.exists():
            shutil.rmtree(seed_root)

        raise

    return split_report, error_report
