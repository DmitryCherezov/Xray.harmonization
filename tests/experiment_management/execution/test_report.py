"""Построение отчёта: experiment по запускам, single_run в запуске, по ссылке, вырожденные выходы."""

from __future__ import annotations

import pandas as pd
import pytest
import yaml

from experiment_management.execution import ExperimentManager, ExecutionError
from experiment_management.execution import registry
from experiment_management.execution.report import PngBinaryClassificationReportStep
from experiment_management.execution.report.compute import compute_run
from experiment_management.execution.report.data import ReportRun, read_demographics
from experiment_management.execution.report.kinds import ReportSettings, write_run_report, write_runs_report

from .conftest import deep
from .test_training import UNTRAINED

FAST_CI = {"n_resamples": 30, "level": 0.95}


@pytest.fixture
def images():
    """Побольше пациентов, чтобы в тесте были оба класса и обе подгруппы пола."""
    from ..fake_data import make_images

    return make_images(30, 2)


def _smoke(e1_dict: dict, name: str = "a1_e1_smoke_report") -> dict:
    config = deep(e1_dict)
    config["name"] = name
    config["training"] = deep(UNTRAINED)
    config["report"]["ci"] = dict(FAST_CI)
    for section in config["report"]["sections"]:
        if section["name"] == "subgroups":
            section["min_group_size"] = 1
    return config


def _single_run(e1_dict: dict) -> dict:
    config = _smoke(e1_dict, "a1_e1_single_run_report")
    config["data"]["datasets"]["Mcopy"] = dict(config["data"]["datasets"]["main"])
    config["seeds"]["dataset"]["Mcopy"] = list(config["seeds"]["dataset"]["main"])
    report = config["report"]
    report["type"] = "single_run"
    report["groups"]["copy_test"] = {"data": "Mcopy", "parts": ["test"], "where": {}}
    for section in report["sections"]:
        if section["name"] == "comparisons":
            section["effect_size"] = "none"
            section["correction"] = "holm"
            section["items"] = [
                {"a": "test", "b": "copy_test", "metric": "auc", "test": "delong_paired"},
                {"a": "test_female", "b": "test_male", "metric": "balanced_accuracy", "test": "bootstrap_unpaired"},
                {"a": "test", "b": "copy_test", "metric": "sensitivity", "test": "bootstrap_paired"},
                {"a": "test_female", "b": "test_male", "metric": "auc", "test": "delong_paired"},
            ]
    return config


def test_all_paired_registries_have_the_same_names():
    for params, implementations in registry.PAIRED_REGISTRIES:
        assert params.available_names() == implementations.available_names(), params.kind


def test_read_demographics(machine, images):
    table = read_demographics(machine.database_file, [images[0].subject_id, 999])
    assert list(table.columns) == ["patient_id", "sex", "age"]
    assert table.loc[table["patient_id"] == 999, "sex"].isna().all()  # нет в базе — пол не определён
    assert set(table["sex"].dropna()) <= {"F", "M"}


def test_experiment_report_with_untrained_model(e1_dict, parse_config, machine, resources):
    summary = ExperimentManager(parse_config(_smoke(e1_dict)), machine, resources).run()
    assert summary.failed == {}
    assert summary.report_built, summary.report_message
    folder = summary.report_paths.report_folder
    assert (folder / "report.pdf").stat().st_size > 1000
    assert sorted(p.name for p in (folder / "runs").glob("*.pdf")) == [
        "dataset_main-001_training_042.pdf",
        "dataset_main-002_training_042.pdf",
        "dataset_main-003_training_042.pdf",
    ]
    tables = {p.stem for p in (folder / "tables").glob("*.csv")}
    assert {"overall_runs", "overall_summary", "subgroups_runs", "subgroups_summary", "comparisons", "passport_runs"} <= tables
    overall = pd.read_csv(folder / "tables" / "overall_runs.csv")
    assert set(overall["run"]) == {f"dataset_main-00{i}_training_042" for i in (1, 2, 3)}
    assert set(overall["metric"]) == {"auc", "pr_auc", "sensitivity", "specificity", "balanced_accuracy", "f1", "mcc"}
    assert (overall["excluded_images"] == 0).all()  # тест: пациентов обучения нет
    passport = pd.read_csv(folder / "tables" / "passport_runs.csv")
    assert set(passport["модель обучалась"]) == {"нет"}
    assert passport["sha256 outputs.csv"].str.len().eq(64).all()
    comparisons = pd.read_csv(folder / "tables" / "comparisons.csv")
    assert list(comparisons["test"]) == ["wilcoxon"]
    row = comparisons.loc[0]
    # AUC женщин и мужчин определена не во всех запусках крошечной выборки: тогда сообщение, а не падение
    assert row["runs_a"] <= 3 and (row["p_value"] == row["p_value"] or isinstance(row["message"], str))


def test_experiment_report_rebuilt_and_per_run_pdfs_when_not_all_finished(e1_dict, parse_config, machine, resources):
    config = parse_config(_smoke(e1_dict))
    ExperimentManager(config, machine, resources).run(["training"])
    summary = ExperimentManager(config, machine, resources).run(["performance", "report"])
    assert summary.report_built
    # Повтор с report заново строит отчёт и заменяет файлы.
    before = (summary.report_paths.report_folder / "report.pdf").stat().st_mtime_ns
    again = ExperimentManager(config, machine, resources).run(["report"])
    assert again.report_built
    assert (summary.report_paths.report_folder / "report.pdf").stat().st_mtime_ns >= before


def test_single_run_report_is_a_run_step(e1_dict, parse_config, machine, resources):
    summary = ExperimentManager(parse_config(_single_run(e1_dict)), machine, resources).run()
    assert summary.failed == {}, summary.failed
    paths = summary.paths["dataset_Mcopy-001_main-001_training_042"]
    assert (paths.report_folder / "report.pdf").is_file()
    status = summary.runs["dataset_Mcopy-001_main-001_training_042"]
    assert status.state("report") == "done" and set(status.steps["report"].file_hashes) == {"report"}
    comparisons = pd.read_csv(paths.report_folder / "tables" / "dataset_Mcopy-001_main-001_training_042_comparisons.csv")
    assert list(comparisons["test"]) == ["delong_paired", "bootstrap_unpaired", "bootstrap_paired", "delong_paired"]
    assert "снимки в группах разные" in comparisons.loc[3, "message"]  # парный тест на разных снимках
    assert comparisons.loc[0, "difference"] == 0  # копия без гармонизации: те же logit
    assert comparisons["correction"].eq("holm").all()


def _degenerate_run(e1_dict, parse_config, tmp_path, logit: float) -> ReportRun:
    config = parse_config(_smoke(e1_dict)).expand_runs()[0]
    rows = []
    for i in range(40):
        part = ("training", "validation", "test")[i % 3]
        rows.append({"patient_id": 100 + i, "study_id": i, "image_id": f"i{i}", "file": f"f{i}.png",
                     "dataset": "main", "part": part, "label": i % 2, "logit": logit,
                     "patient_seen": {"training": "training", "validation": "validation"}.get(part, "unseen"),
                     "sex": "F" if i % 4 < 2 else "M", "age": 30 + i})
    return ReportRun("dataset_main-001_training_042", tmp_path, config, pd.DataFrame(rows), "0" * 64, {}, {}, {})


def test_degenerate_identical_logits_do_not_crash(e1_dict, parse_config, tmp_path):
    run = _degenerate_run(e1_dict, parse_config, tmp_path, -13.815510557964274)
    report = run.run.report
    result = compute_run(run, report, single_run_tests=False)
    assert "одинаковы" in result.threshold.message
    overall = result.tables["overall"]
    assert overall.loc[overall["metric"] == "auc", "value"].iloc[0] == 0.5
    settings = ReportSettings(report, "experiment", "x", "описание", "сейчас", tmp_path / "db")
    write_run_report(result, settings, tmp_path / "out" / "run.pdf", None)
    write_runs_report([result, result], settings, tmp_path / "out")
    comparisons = pd.read_csv(tmp_path / "out" / "tables" / "comparisons.csv")
    assert comparisons.loc[0, "p_value"] != comparisons.loc[0, "p_value"]  # nan: тест не определён
    assert "совпадения" in comparisons.loc[0, "message"]
    assert (tmp_path / "out" / "report.pdf").is_file()


def test_degenerate_one_class_empty_subgroup_and_single_run(e1_dict, parse_config, tmp_path):
    run = _degenerate_run(e1_dict, parse_config, tmp_path, 0.0)
    run.outputs["label"] = 1  # один класс везде
    run.outputs.loc[run.outputs["sex"] == "F", "sex"] = "M"  # подгруппа F пуста
    report = run.run.report
    result = compute_run(run, report, single_run_tests=False)
    assert result.threshold.logit is None and "один класс" in result.threshold.message
    overall = result.tables["overall"]
    assert overall.loc[overall["metric"] != "pr_auc", "value"].isna().all()  # pr_auc при одних положительных = 1
    settings = ReportSettings(report, "experiment", "x", "описание", "сейчас", tmp_path / "db")
    write_runs_report([result], settings, tmp_path / "one")  # n < 2 для теста по запускам
    comparisons = pd.read_csv(tmp_path / "one" / "tables" / "comparisons.csv")
    assert "≥ 2" in comparisons.loc[0, "message"] or "запусков" in comparisons.loc[0, "message"]


def test_report_by_reference_experiment(e1_dict, parse_config, machine, resources):
    ExperimentManager(parse_config(_smoke(e1_dict, "a1_e1_source")), machine, resources).run()
    reference = {
        "name": "a1_e1_source_report_v2",
        "description": "Пересчёт отчёта по ссылке.",
        "report": {
            "block_name": "png_binary_classification",
            "type": "experiment",
            "experiments": {"x": "a1_e1_source"},
            "groups": {
                "x_val": {"experiment": "x", "data": "main", "parts": ["validation"], "where": {}},
                "x_test": {"experiment": "x", "data": "main", "parts": ["test"], "where": {}},
            },
            "threshold": {"rule": "youden", "chosen_on": {"x": "x_val"}},
            "ci": dict(FAST_CI),
            "sections": [
                {"name": "passport"},
                {"name": "overall", "groups": ["x_test"], "metrics": ["auc", "sensitivity"], "plots": ["roc"]},
            ],
        },
    }
    summary = ExperimentManager(parse_config(reference), machine, resources).run()
    assert summary.report_built and summary.runs == {}
    assert (machine.results_root / "a1_e1_source_report_v2" / "report" / "report.pdf").is_file()
    assert not (machine.results_root / "a1_e1_source" / "report" / "tables" / "x_test.csv").exists()


def test_race_in_report_is_not_supported_yet(e1_dict, parse_config, machine, resources):
    config = _smoke(e1_dict)
    config["report"]["groups"]["test_white"] = {"data": "main", "parts": ["test"], "where": {"race": "White"}}
    config["report"]["sections"][1]["groups"] = ["test", "test_white"]
    summary = ExperimentManager(parse_config(config), machine, resources).run(["training", "performance"])
    assert summary.failed == {}
    with pytest.raises(NotImplementedError, match="todo 9, 10"):
        ExperimentManager(parse_config(config), machine, resources).run(["report"])


def test_report_step_output_file(e1_dict, parse_config, machine):
    config = parse_config(_single_run(e1_dict))
    run = config.expand_runs()[0]
    paths = run.resolve_paths(machine)
    assert PngBinaryClassificationReportStep(run.report).output_files(paths) == {"report": paths.report_folder / "report.pdf"}
