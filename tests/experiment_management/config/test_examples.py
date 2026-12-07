"""Полные примеры и фикстуры: чтение, повторный разбор ``to_dict()``, файлы с нарушениями."""

import pytest
import yaml

from experiment_management.config import ConfigError, ConfigParser, ExperimentConfig
from experiment_management.config.blocks import (
    ComparisonsSection,
    PassportSection,
    PngBinaryClassificationReportConfig,
    PngPeanBinaryClassificationTrainingConfig,
    SubgroupsSection,
)

from .conftest import INVALID, VALID, S

VALID_FILES = sorted(VALID.glob("*.yaml"))
INVALID_FILES = sorted(INVALID.glob("*.yaml"))
# Пустая параметризация пропустила бы тесты молча, поэтому файлы обязаны быть.
assert VALID_FILES, f"нет файлов *.yaml в {VALID}"
assert INVALID_FILES, f"нет файлов *.yaml в {INVALID}"


@pytest.mark.parametrize("path", VALID_FILES, ids=lambda p: p.stem)
def test_valid_fixture_reads(path):
    config = ConfigParser().parse(path)
    assert isinstance(config, ExperimentConfig)


@pytest.mark.parametrize("path", VALID_FILES, ids=lambda p: p.stem)
def test_to_dict_round_trip(path, tmp_path):
    config = ConfigParser().parse(path)
    saved = tmp_path / "saved.yaml"
    saved.write_text(yaml.safe_dump(config.to_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
    again = ConfigParser().parse(saved)
    assert again == config
    assert again.to_dict() == config.to_dict()


def test_both_design_examples_present():
    names = {p.stem for p in VALID_FILES}
    assert {"a1_e1_pean_tiny", "a1_e2_effusion_compare_a_b"} <= names


def test_example_experiment_1_values():
    config = ConfigParser().parse(VALID / "a1_e1_pean_tiny.yaml")
    assert config.name == "a1_e1_pean_tiny"
    assert config.description.startswith("Статья 1, эксперимент 1.")
    assert config.seeds.dataset == {"main": list(range(1, 11))} and config.seeds.training == [42]
    training = config.training
    assert isinstance(training, PngPeanBinaryClassificationTrainingConfig)
    assert training.model.top_k is None and training.optimizer.momentum is None
    assert training.scheduler.min_lr == pytest.approx(1e-6) and isinstance(training.scheduler.min_lr, float)
    assert training.stopping.patience == 25
    report = config.report
    assert isinstance(report, PngBinaryClassificationReportConfig)
    assert report.experiments is None and report.groups["test"].experiment is None
    assert isinstance(report.sections[0], PassportSection)
    assert isinstance(report.sections[2], SubgroupsSection)
    assert report.sections[2].age_groups == [(18, 39), (40, 59), (60, 79), (80, 91)]
    assert isinstance(report.sections[3], ComparisonsSection)


def test_example_comparison_values():
    config = ConfigParser().parse(VALID / "a1_e2_effusion_compare_a_b.yaml")
    assert config.seeds is None and config.data is None
    assert config.report.experiments == {"x": "a1_e2_effusion_a", "y": "a1_e2_effusion_b"}
    assert config.report.threshold.chosen_on == {"x": "x_val", "y": "y_val"}
    assert config.report.groups["y_test"].experiment == "y"


def _expectations(path):
    expects, count = [], 1
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# expect: "):
            expects.append(line[len("# expect: "):])
        elif line.startswith("# violations: "):
            count = int(line[len("# violations: "):])
    return expects, count


@pytest.mark.parametrize("path", INVALID_FILES, ids=lambda p: p.stem)
def test_invalid_fixture_rejected(path):
    expects, count = _expectations(path)
    assert expects, f"в {path.name} нет строк # expect:"
    with pytest.raises(ConfigError) as info:
        ConfigParser().parse(path)
    text = str(info.value)
    for fragment in expects:
        assert fragment in text, text
    assert len(info.value.violations) == count, text


def test_all_violations_collected_in_one_error():
    with pytest.raises(ConfigError) as info:
        ConfigParser().parse(INVALID / "three_violations.yaml")
    violations = info.value.violations
    assert len(violations) == 3
    assert [v.check for v in violations] == [S(3), S(3), S(8)]
    assert [v.place.split(".")[0] for v in violations] == ["data", "training", "report"]
    text = str(info.value)
    assert text.startswith("конфиг ") and "нарушений: 3" in text


def test_yaml_and_structural_violations_collected_together(tmp_path):
    text = (VALID / "a1_e1_pean_tiny.yaml").read_text(encoding="utf-8")
    text = text.replace("  batch_size: 4\n", "  batch_size:\n").replace("  image_format: png\n", "  image_format: jpg\n")
    path = tmp_path / "c.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError) as info:
        ConfigParser().parse(path)
    assert len(info.value.violations) == 2  # пустое значение сообщается один раз


def test_missing_file():
    with pytest.raises(ConfigError, match="файл конфига не прочитан"):
        ConfigParser().parse(VALID / "no_such_file.yaml")


def test_yaml_syntax_error(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("name: [a\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="ошибка синтаксиса YAML"):
        ConfigParser().parse(path)
