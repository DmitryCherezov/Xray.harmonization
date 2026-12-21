"""Метаданные паспорта диагностической выборки."""

from __future__ import annotations

import pytest

from utils.database_reports import _validate_dataset_report_metadata
from utils.experiments_metadata import get_diagnosis_dataset_metadata
from utils.templates_split import ClinicalCondition, DetectorType, View


def test_cardiac_metadata_names_both_labels_and_domain():
    metadata = get_diagnosis_dataset_metadata(
        disease="cardiomegaly",
        positive_conditions=(ClinicalCondition.CARDIOMEGALY, ClinicalCondition.ENLARGED_CARDIOMEDIASTINUM),
        detector_type=DetectorType.DIRECT, kvp=110, view=View.PA, mas_range=(0, 6.9),
    )
    _validate_dataset_report_metadata(metadata)
    text = " ".join(vars(metadata).values())
    assert "cardiomegaly = 1 OR enlarged_cardiomediastinum = 1" in metadata.positive_class_description
    assert "DIRECT" in text and "110 kVp" in text and "PA" in text and "6.9 mAs" in text
    assert "label 0" in metadata.negative_class_description and "healthy" in metadata.negative_class_description.lower()
    assert "not equalized" in metadata.task_description


def test_d90_metadata_says_test_only():
    metadata = get_diagnosis_dataset_metadata(
        disease="atelectasis", positive_conditions=(ClinicalCondition.ATELECTASIS,),
        detector_type=DetectorType.DIRECT, kvp=90, view=View.AP, mas_range=(0, 6.9), note="test only",
    )
    assert "atelectasis = 1" in metadata.positive_class_description
    assert "test only" in metadata.task_description


def test_healthy_is_not_a_positive_condition():
    with pytest.raises(ValueError):
        get_diagnosis_dataset_metadata(
            disease="x", positive_conditions=(ClinicalCondition.HEALTHY,),
            detector_type=DetectorType.DIRECT, kvp=110, view=View.PA, mas_range=(0, 6.9),
        )
