"""Каркас выполнения на поддельных шагах: new / skip / resume, ошибки до начала, выбор шагов.

Настоящие шаги подменяются в реестрах шагов поддельными: они пишут маленькие
файлы и считают вызовы. Данные и база — поддельные на временной папке.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
import yaml

from experiment_management.config.registry import NameRegistry
from experiment_management.execution import (
    CorruptedRunError,
    ExecutionError,
    ExperimentManager,
    MachineResources,
)
from experiment_management.execution import manager as manager_module
from experiment_management.execution import registry
from experiment_management.execution.base import DataStep, HarmonizationStep, PerformanceStep, ReportStep, TrainingStep
from experiment_management.execution.provenance import CodeState
from experiment_management.execution.run_folder import RunFolder

from .conftest import deep

CALLS: Counter = Counter()
FAIL_TRAINING: set[str] = set()


class FakeData(DataStep):
    def run(self, ctx):
        CALLS["data"] += 1
        ctx.data = {"run": ctx.run.run_id()}


class FakeHarmonization(HarmonizationStep):
    def run(self, ctx):
        CALLS["harmonization"] += 1
        assert ctx.data is not None


class FakeTraining(TrainingStep):
    def run(self, ctx):
        CALLS["training"] += 1
        CALLS[f"training:{ctx.run.run_id()}"] += 1
        if ctx.run.run_id() in FAIL_TRAINING:
            raise RuntimeError("обучение упало")
        ctx.paths.trained_model_file.parent.mkdir(parents=True, exist_ok=True)
        ctx.paths.trained_model_file.write_text(f"model {ctx.run.training_seed}", encoding="utf-8")
        ctx.paths.patients_file.write_text("patient_id,role\n", encoding="utf-8")
        return {"best_epoch": 0, "monitor": None}

    def output_files(self, paths):
        return {"model": paths.trained_model_file, "patients": paths.patients_file}

    def determinism(self):
        return True


class FakePerformance(PerformanceStep):
    def run(self, ctx):
        CALLS["performance"] += 1
        model = ctx.paths.evaluated_model_file().read_text(encoding="utf-8")
        ctx.paths.outputs_file.parent.mkdir(parents=True, exist_ok=True)
        ctx.paths.outputs_file.write_text(f"outputs of {model}\n", encoding="utf-8")

    def output_files(self, paths):
        return {"outputs": paths.outputs_file}


class FakeReport(ReportStep):
    def run(self, ctx):
        CALLS["report"] += 1
        ctx.paths.report_folder.mkdir(parents=True, exist_ok=True)
        (ctx.paths.report_folder / "report.txt").write_text("report", encoding="utf-8")

    def output_files(self, paths):
        return {"report": paths.report_folder / "report.txt"}


class FakeKind:
    def __init__(self, config):
        self.config = config

    def build_outside_run(self, *, config, report_paths, finished, all_finished):
        CALLS["experiment_report"] += 1
        CALLS["experiment_report_runs"] = len(finished)
        if not all_finished:
            return "готовы не все запуски"
        report_paths.report_folder.mkdir(parents=True, exist_ok=True)
        (report_paths.report_folder / "summary.txt").write_text("ok", encoding="utf-8")
        return None


@pytest.fixture(autouse=True)
def fake_registries(monkeypatch):
    CALLS.clear()
    FAIL_TRAINING.clear()
    fakes = {
        "data": ("png_classification_cohort", FakeData),
        "harmonization": ("no_harmonization", FakeHarmonization),
        "training": ("png_pean_binary_classification", FakeTraining),
        "performance": ("logits", FakePerformance),
        "report": ("png_binary_classification", FakeReport),
    }
    for block, (name, cls) in fakes.items():
        fake = NameRegistry(f"поддельный шаг {block}")
        fake.register(name)(cls)
        monkeypatch.setitem(registry.STEP_REGISTRIES, block, fake)
    kinds = NameRegistry("поддельный вид отчёта")
    for name in ("single_run", "experiment", "comparison"):
        kinds.register(name)(FakeKind)
    monkeypatch.setattr(registry, "report_kinds", kinds)


@pytest.fixture
def e1(e1_dict, parse_config):
    return parse_config(e1_dict)


def single_run_dict(e1_dict: dict) -> dict:
    config = deep(e1_dict)
    config["name"] = "a1_e1_single_run"
    config["report"]["type"] = "single_run"
    config["report"]["sections"] = [s for s in config["report"]["sections"] if s["name"] != "comparisons"]
    return config


# --- new / skip / resume ---------------------------------------------------


def test_new_runs_write_folder_files_and_status(e1, machine, resources):
    summary = ExperimentManager(e1, machine, resources).run()
    assert set(summary.decisions.values()) == {"new"}
    assert summary.failed == {}
    assert len(summary.finished_runs()) == 3
    assert CALLS["training"] == 3 and CALLS["performance"] == 3
    folder = summary.paths["dataset_main-001_training_042"].run_folder
    for name in ("config.yaml", "paths.yaml", "provenance.yaml", "status.yaml"):
        assert (folder / name).is_file(), name
    status = yaml.safe_load((folder / "status.yaml").read_text(encoding="utf-8"))
    assert list(status["steps"]) == ["data", "harmonization", "training", "performance"]  # отчёт experiment вне запуска
    assert status["steps"]["training"]["details"] == {"best_epoch": 0, "monitor": None}
    assert set(status["steps"]["training"]["file_hashes"]) == {"model", "patients"}
    provenance = yaml.safe_load((folder / "provenance.yaml").read_text(encoding="utf-8"))
    assert set(provenance) >= {"started", "machine", "code", "environment", "resources", "determinism", "inputs"}
    assert provenance["resources"]["devices"] == 1
    assert provenance["inputs"]["database_file"] is not None
    assert set(provenance["inputs"]["certificates"]) == {"main"}
    assert summary.report_built
    assert (summary.report_paths.report_folder / "summary.txt").is_file()


def test_provenance_records_demographics_hash(e1, machine, resources):
    from utils.dataset_demographics import file_sha256 as sha256

    summary = ExperimentManager(e1, machine, resources).run()
    folder = summary.paths["dataset_main-002_training_042"].run_folder
    provenance = yaml.safe_load((folder / "provenance.yaml").read_text(encoding="utf-8"))
    csv_path = machine.datasets_root / "domain-detection" / "v1.0.0" / "demographics.csv"
    assert provenance["inputs"]["demographics"] == {"main": sha256(csv_path)}


def test_database_file_is_optional(e1, machine, resources):
    machine.database_file.unlink()
    summary = ExperimentManager(e1, machine, resources).run()
    assert summary.failed == {} and len(summary.finished_runs()) == 3
    folder = summary.paths["dataset_main-001_training_042"].run_folder
    provenance = yaml.safe_load((folder / "provenance.yaml").read_text(encoding="utf-8"))
    assert provenance["inputs"]["database_file"] is None


def test_database_hash_is_computed_once(e1, machine, resources, monkeypatch):
    hashed = []
    original = manager_module.file_sha256

    def counting(path):
        if path == machine.database_file:
            hashed.append(path)
        return original(path)

    monkeypatch.setattr(manager_module, "file_sha256", counting)
    ExperimentManager(e1, machine, resources).run()
    assert len(hashed) == 1


def test_second_run_skips_finished_runs(e1, machine, resources):
    ExperimentManager(e1, machine, resources).run()
    CALLS.clear()
    summary = ExperimentManager(e1, machine, resources).run()
    assert set(summary.decisions.values()) == {"skip"}
    assert CALLS["training"] == 0 and CALLS["data"] == 0
    assert CALLS["experiment_report"] == 1  # отчёт experiment строится заново (правило 21)


def test_failed_run_does_not_stop_others_and_resumes(e1, machine, resources, capsys):
    FAIL_TRAINING.add("dataset_main-002_training_042")
    summary = ExperimentManager(e1, machine, resources).run()
    assert list(summary.failed) == ["dataset_main-002_training_042"]
    assert "обучение упало" in summary.failed["dataset_main-002_training_042"]
    assert "Упавшие запуски" in capsys.readouterr().out
    assert len(summary.finished_runs()) == 2
    assert not summary.report_built  # сводный отчёт не строится, пока готовы не все (правило 16)
    status = summary.runs["dataset_main-002_training_042"]
    assert status.state("training") == "failed"
    assert "обучение упало" in status.steps["training"].error

    FAIL_TRAINING.clear()
    CALLS.clear()
    summary = ExperimentManager(e1, machine, resources).run()
    assert summary.decisions == {
        "dataset_main-001_training_042": "skip",
        "dataset_main-002_training_042": "resume",
        "dataset_main-003_training_042": "skip",
    }
    assert CALLS["training:dataset_main-002_training_042"] == 1
    assert CALLS["data"] == 1  # данные считаются заново только в продолжаемом запуске
    assert summary.report_built


def test_different_run_config_is_an_error(e1_dict, parse_config, machine, resources):
    ExperimentManager(parse_config(e1_dict), machine, resources).run()
    changed = deep(e1_dict)
    changed["description"] = "другое описание"
    with pytest.raises(ExecutionError, match="конфиг запуска отличается"):
        ExperimentManager(parse_config(changed), machine, resources).run()


def test_changed_code_is_an_error_on_resume(e1, machine, resources, monkeypatch):
    FAIL_TRAINING.add("dataset_main-001_training_042")
    ExperimentManager(e1, machine, resources).run()
    FAIL_TRAINING.clear()
    original = CodeState.collect

    def changed(code_root):
        state = original(code_root)
        return CodeState(state.commit, state.branch, state.diff + "\n+changed", state.untracked, state.untracked_sha256, state.error)

    monkeypatch.setattr(CodeState, "collect", staticmethod(changed))
    with pytest.raises(ExecutionError, match="код изменился"):
        ExperimentManager(e1, machine, resources).run()


def test_finished_run_is_skipped_even_if_code_changed(e1, machine, resources, monkeypatch):
    ExperimentManager(e1, machine, resources).run()
    original = CodeState.collect
    monkeypatch.setattr(
        CodeState,
        "collect",
        staticmethod(lambda root: CodeState("other", None, "x", (), "", None)),
    )
    summary = ExperimentManager(e1, machine, resources).run()
    assert set(summary.decisions.values()) == {"skip"}
    monkeypatch.setattr(CodeState, "collect", original)


def test_changed_output_file_is_corrupted_state(e1, machine, resources):
    summary = ExperimentManager(e1, machine, resources).run()
    model = summary.paths["dataset_main-003_training_042"].trained_model_file
    model.write_text("подменённая модель", encoding="utf-8")
    with pytest.raises(ExecutionError) as info:
        ExperimentManager(e1, machine, resources).run()
    assert "dataset_main-003_training_042" in str(info.value)
    assert "хеш файла model не совпадает" in str(info.value)
    assert model.read_text(encoding="utf-8") == "подменённая модель"  # ничего не удалено и не перезаписано


def test_unreadable_status_is_corrupted_state(e1, machine, resources):
    summary = ExperimentManager(e1, machine, resources).run()
    (summary.paths["dataset_main-001_training_042"].run_folder / "status.yaml").write_text("steps: [", encoding="utf-8")
    with pytest.raises(ExecutionError, match="повреждённое состояние"):
        ExperimentManager(e1, machine, resources).run()


def test_machine_check_errors_before_first_run(e1, machine, resources):
    # Проверка 4 (todo 21): нет файла демографии выборки; база больше не обязательна.
    (machine.datasets_root / "domain-detection" / "v1.0.0" / "demographics.csv").unlink()
    with pytest.raises(ExecutionError, match="проверка на машине 4"):
        ExperimentManager(e1, machine, resources).run()
    assert not (machine.results_root / "a1_e1_pean_tiny").exists()


# --- выбор шагов (правило 12) -----------------------------------------------


def test_needed_unrequested_step_not_ready_is_an_error_before_start(e1, machine, resources):
    with pytest.raises(ExecutionError) as info:
        ExperimentManager(e1, machine, resources).run(["performance"])
    assert "training не запрошены, но нужны" in str(info.value)
    assert str(info.value).count("dataset_main-") == 3
    assert CALLS["data"] == 0
    assert not (machine.results_root / "a1_e1_pean_tiny").exists()


def test_training_then_performance_separately(e1, machine, resources):
    summary = ExperimentManager(e1, machine, resources).run(["training"])
    assert CALLS["training"] == 3 and CALLS["performance"] == 0
    assert summary.finished_runs() == []
    assert not summary.report_built
    CALLS.clear()
    summary = ExperimentManager(e1, machine, resources).run(["performance"])
    assert CALLS["training"] == 0 and CALLS["performance"] == 3 and CALLS["data"] == 3
    assert set(summary.decisions.values()) == {"resume"}
    assert len(summary.finished_runs()) == 3
    assert not summary.report_built  # report не запрошен
    assert CALLS["experiment_report"] == 0


def test_report_only_builds_experiment_report(e1, machine, resources):
    ExperimentManager(e1, machine, resources).run()
    CALLS.clear()
    summary = ExperimentManager(e1, machine, resources).run(["report"])
    assert set(summary.decisions.values()) == {"skip"}
    assert CALLS["experiment_report"] == 1 and CALLS["experiment_report_runs"] == 3


def test_unknown_step_name(e1, machine, resources):
    with pytest.raises(ExecutionError, match="шагов evaluation нет в конфиге"):
        ExperimentManager(e1, machine, resources).run(["evaluation"])


def test_rerun_of_step_resets_following_steps(e1, machine, resources):
    summary = ExperimentManager(e1, machine, resources).run()
    folder = RunFolder(summary.paths["dataset_main-001_training_042"].run_folder)
    folder.mark_failed("training", "прерванное обучение")  # performance остаётся done от прежней модели
    CALLS.clear()
    summary = ExperimentManager(e1, machine, resources).run(["training"])
    status = summary.runs["dataset_main-001_training_042"]
    assert status.state("training") == "done"
    assert status.state("performance") is None  # сброшено: выходы получены от прежней модели
    assert CALLS["performance"] == 0


def test_rerun_requested_chain_runs_following_requested_steps(e1, machine, resources):
    summary = ExperimentManager(e1, machine, resources).run()
    folder = RunFolder(summary.paths["dataset_main-002_training_042"].run_folder)
    folder.mark_failed("training", "прерванное обучение")
    CALLS.clear()
    summary = ExperimentManager(e1, machine, resources).run(["training", "performance"])
    assert CALLS["training"] == 1 and CALLS["performance"] == 1
    assert summary.runs["dataset_main-002_training_042"].state("performance") == "done"


def test_single_run_report_is_a_run_step(e1_dict, parse_config, machine, resources):
    config = parse_config(single_run_dict(e1_dict))
    summary = ExperimentManager(config, machine, resources).run()
    status = summary.runs["dataset_main-001_training_042"]
    assert status.state("report") == "done"
    assert summary.report_paths is None and not summary.report_built
    assert CALLS["report"] == 3


# --- реестры и ресурсы ------------------------------------------------------


def test_missing_step_implementation_is_an_error(e1, machine, resources, monkeypatch):
    monkeypatch.setitem(registry.STEP_REGISTRIES, "training", NameRegistry("пустой"))
    with pytest.raises(ExecutionError, match="нет шага в реестре шагов"):
        ExperimentManager(e1, machine, resources)


@pytest.mark.parametrize(
    "field, value",
    [("devices", 2), ("accelerator", "tpu"), ("num_workers", -1), ("eval_batch_size", 0), ("log_every_n_steps", 0)],
)
def test_machine_resources_rejects(field, value):
    values = dict(accelerator="cpu", devices=1, num_workers=0, eval_batch_size=8, log_every_n_steps=1)
    values[field] = value
    with pytest.raises(ValueError, match=field):
        MachineResources(**values)


def test_iter_data_yields_loaded_data_per_run(e1, machine, resources):
    items = list(ExperimentManager(e1, machine, resources).iter_data())
    assert [run_id for run_id, _ in items] == [
        "dataset_main-001_training_042",
        "dataset_main-002_training_042",
        "dataset_main-003_training_042",
    ]
    assert items[0][1] == {"run": "dataset_main-001_training_042"}
    assert not (machine.results_root / "a1_e1_pean_tiny").exists()


def test_provenance_code_identity_recorded(e1, machine, resources):
    summary = ExperimentManager(e1, machine, resources).run()
    folder = RunFolder(summary.paths["dataset_main-001_training_042"].run_folder)
    identity = folder.recorded_code()
    assert set(identity) == {"commit", "diff_sha256", "untracked_sha256", "git_error"}
    diff_file = folder.path / "code.diff"
    provenance = yaml.safe_load((folder.path / "provenance.yaml").read_text(encoding="utf-8"))
    assert provenance["code"]["uncommitted_changes"] == diff_file.exists()
