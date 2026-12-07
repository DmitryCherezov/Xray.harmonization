import pytest

from experiment_management.config import ConfigParser  # noqa: F401  регистрирует варианты
from experiment_management.config import registry
from experiment_management.config.blocks import (
    ComparisonReportType,
    ComparisonsSection,
    ExperimentReportType,
    FlipAugmentation,
    LogitsPerformanceConfig,
    NoHarmonizationConfig,
    NoneHarmonizationMethod,
    OverallSection,
    PassportSection,
    PngBinaryClassificationReportConfig,
    PngClassificationCohortDataConfig,
    PngPeanBinaryClassificationTrainingConfig,
    Rotate90Augmentation,
    SingleRunReportType,
    SubgroupsSection,
)
from experiment_management.config.registry import NameRegistry, UnknownNameError


def test_nine_independent_registries():
    assert len(registry.ALL_REGISTRIES) == 9
    assert len({id(r) for r in registry.ALL_REGISTRIES}) == 9
    assert set(registry.BLOCK_REGISTRIES) == {"data", "harmonization", "training", "performance", "report"}


@pytest.mark.parametrize(
    "reg, name, cls",
    [
        (registry.data_blocks, "png_classification_cohort", PngClassificationCohortDataConfig),
        (registry.harmonization_blocks, "no_harmonization", NoHarmonizationConfig),
        (registry.training_blocks, "png_pean_binary_classification", PngPeanBinaryClassificationTrainingConfig),
        (registry.performance_blocks, "logits", LogitsPerformanceConfig),
        (registry.report_blocks, "png_binary_classification", PngBinaryClassificationReportConfig),
        (registry.harmonization_methods, "none", NoneHarmonizationMethod),
        (registry.augmentations, "rotate90", Rotate90Augmentation),
        (registry.augmentations, "flip", FlipAugmentation),
        (registry.report_types, "single_run", SingleRunReportType),
        (registry.report_types, "experiment", ExperimentReportType),
        (registry.report_types, "comparison", ComparisonReportType),
        (registry.report_sections, "passport", PassportSection),
        (registry.report_sections, "overall", OverallSection),
        (registry.report_sections, "subgroups", SubgroupsSection),
        (registry.report_sections, "comparisons", ComparisonsSection),
    ],
)
def test_first_variants_registered(reg, name, cls):
    assert reg.get(name) is cls


def test_available_names_sorted():
    assert registry.report_sections.available_names() == ["comparisons", "overall", "passport", "subgroups"]


def test_unknown_name_lists_available():
    with pytest.raises(UnknownNameError) as info:
        registry.data_blocks.get("dicom_classification_cohort")
    assert str(info.value) == "блок data: имя dicom_classification_cohort не найдено, есть: png_classification_cohort"


def test_register_same_name_twice_fails():
    reg = NameRegistry("проба")

    @reg.register("a")
    class A:
        pass

    with pytest.raises(ValueError, match="уже зарегистрировано"):

        @reg.register("a")
        class B:
            pass

    assert reg.get("a") is A
