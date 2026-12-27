"""Построение отчёта: experiment по запускам, single_run в запуске, по ссылке, вырожденные выходы."""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

from experiment_management.execution import ExperimentManager, ExecutionError
from experiment_management.execution import registry
from experiment_management.execution.report import PngBinaryClassificationReportStep
from experiment_management.execution.report.compute import compute_run
from experiment_management.execution.report.data import ReportRun, attach_demographics, read_demographics
from experiment_management.execution.report.kinds import ReportSettings, _datasets_table, write_run_report, write_runs_report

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


# --- демография из файла выборки (todo 21, правило 24) -----------------------


def _demographics_run(e1_dict, parse_config, tmp_path, *, stub: bool = True, names=("main",)):
    """Запуск с выходами по пациентам поддельной выборки и хешем файла демографии в provenance."""
    from utils.dataset_demographics import file_sha256

    from ..fake_data import fake_age, fake_sex, make_dataset, make_images

    images = make_images(10, 1)
    stubs = frozenset({images[0].subject_id}) if stub else frozenset()
    version = make_dataset(tmp_path / "cohorts", seeds=(1,), images=images, image_size=4, stub_subjects=stubs)
    folder = version / "seed_1"
    rows = [
        {"patient_id": image.subject_id, "study_id": image.study_id, "image_id": image.image_id, "file": image.filename,
         "dataset": name, "part": "test", "label": image.label, "logit": 0.0, "patient_seen": "unseen"}
        for name in names for image in images
    ]
    provenance = {"inputs": {"demographics": {name: file_sha256(version / "demographics.csv") for name in names}}}
    run = ReportRun("dataset_main-001_training_042", tmp_path, parse_config(_smoke(e1_dict)).expand_runs()[0],
                    pd.DataFrame(rows), "0" * 64, provenance, {}, {})
    return run, {name: folder for name in names}, images, (fake_sex, fake_age)


def test_read_demographics_from_file(e1_dict, parse_config, tmp_path):
    run, folders, images, (fake_sex, fake_age) = _demographics_run(e1_dict, parse_config, tmp_path)
    table = read_demographics(run, folders)
    assert list(table.columns) == ["dataset", "patient_id", "sex", "age", "race_values"]
    by_patient = table.set_index("patient_id")
    stub = images[0].subject_id
    assert pd.isna(by_patient.loc[stub, "sex"]) and pd.isna(by_patient.loc[stub, "age"])  # заглушка
    other = images[3].subject_id
    assert by_patient.loc[other, "sex"] == fake_sex(other) and by_patient.loc[other, "age"] == fake_age(other)
    attach_demographics([run], lambda _: folders)
    assert {"sex", "age", "race_values"} <= set(run.outputs.columns) and len(run.outputs) == len(images)


def test_read_demographics_patient_without_row(e1_dict, parse_config, tmp_path):
    run, folders, _, _ = _demographics_run(e1_dict, parse_config, tmp_path)
    extra = run.outputs.iloc[[0]].assign(patient_id=99999999)
    run.outputs = pd.concat([run.outputs, extra], ignore_index=True)
    with pytest.raises(ValueError, match="99999999"):
        read_demographics(run, folders)


def test_read_demographics_file_changed_after_run(e1_dict, parse_config, tmp_path):
    run, folders, _, _ = _demographics_run(e1_dict, parse_config, tmp_path)
    run.provenance["inputs"]["demographics"]["main"] = "f" * 64
    with pytest.raises(ValueError, match="изменился после запуска"):
        read_demographics(run, folders)


def test_read_demographics_hash_not_recorded(e1_dict, parse_config, tmp_path):
    run, folders, _, _ = _demographics_run(e1_dict, parse_config, tmp_path)
    run.provenance["inputs"]["demographics"]["main"] = None
    with pytest.raises(ValueError, match="не записан хеш"):
        read_demographics(run, folders)
    run.provenance = {}
    with pytest.raises(ValueError, match="не записан хеш"):
        read_demographics(run, folders)


def test_read_demographics_copy_uses_same_file(e1_dict, parse_config, tmp_path):
    run, folders, images, _ = _demographics_run(e1_dict, parse_config, tmp_path, names=("main", "Mcopy"))
    table = read_demographics(run, folders)
    assert len(table) == 2 * len(images)
    assert run.demographics["main"]["path"] == run.demographics["Mcopy"]["path"]
    main = table[table["dataset"] == "main"].set_index("patient_id")[["sex", "age"]]
    copy = table[table["dataset"] == "Mcopy"].set_index("patient_id")[["sex", "age"]]
    assert main.equals(copy)


# --- паспорт и популяция выборки в паспорте отчёта (todo 22) ------------------


def _datasets_table_of_seeds(e1_dict, parse_config, tmp_path, pdf_seeds: tuple[int, ...]) -> pd.DataFrame:
    """Таблица выборок двух запусков (сиды 1 и 2); PDF лежат в ``seed_<N>/config`` сидов ``pdf_seeds``."""
    from ..fake_data import make_dataset, make_images

    version = make_dataset(tmp_path / "cohorts", seeds=(1, 2), images=make_images(10, 1), image_size=4)
    for seed in pdf_seeds:
        for name in ("passport.pdf", "population.pdf"):
            (version / f"seed_{seed}" / "config" / name).write_bytes(b"%PDF-1.4")
    results = []
    for run in parse_config(_smoke(e1_dict)).expand_runs()[:2]:
        folder = version / f"seed_{run.dataset_seeds['main']}"
        paths = {"dataset_folders": {"main": str(folder)}}
        results.append(SimpleNamespace(run=ReportRun(run.run_id(), tmp_path, run, pd.DataFrame(), "0" * 64, {}, paths, {})))
    return _datasets_table(results).set_index("сид")


def test_datasets_table_names_passport_and_population(e1_dict, parse_config, tmp_path):
    table = _datasets_table_of_seeds(e1_dict, parse_config, tmp_path, (1, 2))
    assert list(table["паспорт и популяция"]) == ["passport.pdf, population.pdf"] * 2


def test_datasets_table_without_pdf(e1_dict, parse_config, tmp_path):
    table = _datasets_table_of_seeds(e1_dict, parse_config, tmp_path, ())
    assert list(table["паспорт и популяция"]) == ["не найдены"] * 2


def test_datasets_table_pdf_of_one_seed_only(e1_dict, parse_config, tmp_path):
    table = _datasets_table_of_seeds(e1_dict, parse_config, tmp_path, (2,))
    assert table.loc[1, "паспорт и популяция"] == "не найдены"
    assert table.loc[2, "паспорт и популяция"] == "passport.pdf, population.pdf"


def test_report_without_database_file(e1_dict, parse_config, machine, resources):
    machine.database_file.unlink()
    summary = ExperimentManager(parse_config(_smoke(e1_dict)), machine, resources).run()
    assert summary.failed == {} and summary.report_built, summary.report_message
    demographics = pd.read_csv(summary.report_paths.report_folder / "tables" / "passport_demographics.csv")
    assert list(demographics["выборка"]) == ["main"]
    assert demographics["sha256 в provenance.yaml"].iloc[0] == demographics["sha256 фактический"].iloc[0]
    assert demographics["sha256 базы (справочно)"].iloc[0] == "нет"


def test_subgroups_show_patients_without_sex_and_age(e1_dict, parse_config, tmp_path):
    run = _degenerate_run(e1_dict, parse_config, tmp_path, 0.0)
    run.outputs["logit"] = run.outputs.index.to_numpy(dtype=float)
    test = run.outputs["part"] == "test"
    first = run.outputs.index[test][:2]
    run.outputs.loc[first, "sex"] = None
    run.outputs.loc[first[:1], "age"] = float("nan")
    result = compute_run(run, run.run.report, single_run_tests=False)
    missing = result.tables["subgroups_missing"]
    by_feature = missing.set_index(["group", "feature"])
    assert by_feature.loc[("test", "sex"), "patients"] == 2 and by_feature.loc[("test", "sex"), "images"] == 2
    assert by_feature.loc[("test", "age"), "patients"] == 1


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
    # Файлы демографии ищутся через datasets_root машины отчёта, а не через paths.yaml запусков.
    for paths_file in (machine.results_root / "a1_e1_source").glob("*/paths.yaml"):
        recorded = yaml.safe_load(paths_file.read_text(encoding="utf-8"))
        recorded["dataset_folders"] = {name: "/elsewhere/seed" for name in recorded["dataset_folders"]}
        paths_file.write_text(yaml.safe_dump(recorded), encoding="utf-8")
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
    with pytest.raises(NotImplementedError, match=r"сопоставление расы с категориями не задано \(todo 9, 10\)"):
        ExperimentManager(parse_config(config), machine, resources).run(["report"])


def test_race_in_subgroups_is_not_supported_yet(e1_dict, parse_config, tmp_path):
    run = _degenerate_run(e1_dict, parse_config, tmp_path, 0.0)
    report = run.run.report
    section = next(s for s in report.sections if s.name == "subgroups")
    object.__setattr__(section, "by", [["race"]])
    with pytest.raises(NotImplementedError, match=r"сопоставление расы с категориями не задано \(todo 9, 10\)"):
        compute_run(run, report, single_run_tests=False)


def test_race_any_works(e1_dict, parse_config, tmp_path):
    from experiment_management.execution.report.data import group_filter

    run = _degenerate_run(e1_dict, parse_config, tmp_path, 0.0)
    group = run.run.report.groups["test"]
    from dataclasses import replace

    any_race = replace(group, where={"race": "any"})
    assert len(group_filter(run.outputs, any_race)) == len(group_filter(run.outputs, group))


def test_report_step_output_file(e1_dict, parse_config, machine):
    config = parse_config(_single_run(e1_dict))
    run = config.expand_runs()[0]
    paths = run.resolve_paths(machine)
    assert PngBinaryClassificationReportStep(run.report).output_files(paths) == {"report": paths.report_folder / "report.pdf"}
