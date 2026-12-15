"""Локальные папки, склейка путей и проверки на машине 1–5 (дефект 2.12, todo 19).

Всё на временной папке: поддельные выборки с сертификатами, база, сохранённые
запуски других экспериментов. Настоящие диски не читаются.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from experiment_management.config import (
    ConfigParser,
    MachineCheckError,
    MachineFolders,
    ReportPaths,
    ResolvedPaths,
)

from ..fake_data import make_database, make_dataset, make_images
from .conftest import deep, load

E1_DATASET = "d110_s120_PA_acquisition_parameters_detection"


def M(number: int) -> str:
    return f"проверка на машине {number}"


@pytest.fixture
def machine(tmp_path: Path) -> MachineFolders:
    return MachineFolders(
        datasets_root=tmp_path / "cohorts" / "Xray-Harmonization",
        database_file=tmp_path / "database" / "mimic.db",
        pretrained_root=tmp_path / "pretrained",
        results_root=tmp_path / "results",
    )


@pytest.fixture
def parse_dict(tmp_path: Path):
    def _parse(config: dict):
        path = tmp_path / f"{config['name']}.yaml"
        path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return ConfigParser().parse(path)

    return _parse


@pytest.fixture
def ready(machine: MachineFolders) -> MachineFolders:
    """Выборка эксперимента 1 с сидами 1–10 и база данных на месте."""
    images = make_images(10, 1)
    make_dataset(machine.datasets_root, dataset=E1_DATASET, seeds=tuple(range(1, 11)), images=images, image_size=8)
    make_database(machine.database_file, images)
    return machine


def violations_of(error: MachineCheckError) -> str:
    return str(error)


def expect_machine_error(call, *fragments: str, count: int | None = 1) -> MachineCheckError:
    with pytest.raises(MachineCheckError) as info:
        call()
    text = str(info.value)
    for fragment in fragments:
        assert fragment in text, f"нет фрагмента {fragment!r} в:\n{text}"
    if count is not None:
        assert len(info.value.violations) == count, text
    return info.value


# --- MachineFolders.build ----------------------------------------------------


def test_machine_folders_build_from_roots(tmp_path: Path):
    roots = {
        "cohorts": tmp_path / "c",
        "database": tmp_path / "d",
        "results": tmp_path / "r",
        "pretrained": tmp_path / "p",
    }
    folders = MachineFolders.build("default", roots=roots)
    assert folders.datasets_root == tmp_path / "c" / "Xray-Harmonization"
    assert folders.database_file == tmp_path / "d" / "001.Xray-Harmonization" / "mimic-iv-v3.1.db"
    assert folders.results_root == tmp_path / "r"
    assert folders.pretrained_root == tmp_path / "p"


def test_machine_folders_pretrained_is_optional(tmp_path: Path):
    roots = {"cohorts": tmp_path / "c", "database": tmp_path / "d", "results": tmp_path / "r"}
    assert MachineFolders.build("default", roots=roots).pretrained_root is None


def test_machine_folders_results_root_required(tmp_path: Path):
    with pytest.raises(ValueError, match="results"):
        MachineFolders.build("default", roots={"cohorts": tmp_path / "c", "database": tmp_path / "d"})


def test_machine_folders_root_must_be_absolute(tmp_path: Path):
    with pytest.raises(ValueError, match="absolute"):
        MachineFolders.build("default", roots={"cohorts": "relative", "database": tmp_path, "results": tmp_path})


# --- склейка путей -----------------------------------------------------------


def test_resolve_paths_experiment_1(e1, parse_dict, machine):
    run = parse_dict(e1).expand_runs()[2]
    paths = run.resolve_paths(machine)
    run_folder = machine.results_root / "a1_e1_pean_tiny" / "dataset_main-003_training_042"
    assert paths == ResolvedPaths(
        run_folder=run_folder,
        dataset_folders={"main": machine.datasets_root / "domain-detection" / "v1.0.0" / "seed_3"},
        database_file=machine.database_file,
        weights_file=None,
        trained_model_file=run_folder / "model" / "model.ckpt",
        model_file=None,
        patients_file=run_folder / "model" / "patients.csv",
        outputs_file=run_folder / "outputs" / "outputs.csv",
        logs_folder=run_folder / "logs",
        report_folder=None,  # отчёт experiment строится вне запуска (G-7)
    )
    assert paths.to_dict()["dataset_folders"] == {"main": str(paths.dataset_folders["main"])}
    assert paths.evaluated_model_file() == paths.trained_model_file


def test_resolve_paths_single_run_report_folder_and_copies(rich, parse_dict, machine):
    run = parse_dict(rich).expand_runs()[0]
    paths = run.resolve_paths(machine)
    assert paths.report_folder == paths.run_folder / "report"
    assert paths.dataset_folders["B"] == paths.dataset_folders["Bqm"]
    assert paths.dataset_folders["A"].name == "seed_3"


def test_resolve_paths_external_model(ext, parse_dict, machine):
    paths = parse_dict(ext).expand_runs()[0].resolve_paths(machine)
    assert paths.model_file == machine.pretrained_root / "chexpert_densenet"
    assert paths.trained_model_file is None and paths.patients_file is None and paths.logs_folder is None


def test_resolve_report_paths(e1, rich, ref_exp, parse_dict, machine):
    own = parse_dict(e1).resolve_report_paths(machine)
    assert own == ReportPaths(
        report_folder=machine.results_root / "a1_e1_pean_tiny" / "report",
        datasets_root=machine.datasets_root,
        database_file=machine.database_file,
        experiment_folders={"a1_e1_pean_tiny": machine.results_root / "a1_e1_pean_tiny"},
    )
    assert parse_dict(rich).resolve_report_paths(machine) is None
    by_reference = parse_dict(ref_exp).resolve_report_paths(machine)
    assert by_reference.report_folder == machine.results_root / "a1_e1_pean_tiny_report_v2" / "report"
    assert by_reference.experiment_folders == {"x": machine.results_root / "a1_e1_pean_tiny"}
    assert by_reference.datasets_root == machine.datasets_root
    assert set(by_reference.to_dict()) == {"report_folder", "datasets_root", "database_file", "experiment_folders"}
    assert by_reference.to_dict()["datasets_root"] == str(machine.datasets_root)


# --- проверки на машине 1, 2, 4 --------------------------------------------


def test_check_on_machine_passes(e1, parse_dict, ready):
    for run in parse_dict(e1).expand_runs():
        run.check_on_machine(run.resolve_paths(ready))


def test_check_1_missing_version_folder(e1, parse_dict, ready):
    e1["data"]["datasets"]["main"]["dataset_version"] = "v9.9.9"
    run = parse_dict(e1).expand_runs()[0]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(ready)), "папки версии выборки нет", M(1))


def test_check_1_missing_seed(e1, parse_dict, ready):
    shutil.rmtree(ready.datasets_root / "domain-detection" / "v1.0.0" / "seed_4")
    run = parse_dict(e1).expand_runs()[3]
    expect_machine_error(
        lambda: run.check_on_machine(run.resolve_paths(ready)), "сид 4", "сиды: 1, 2, 3, 5", M(1), "блок data"
    )


def test_check_1_wrong_dataset_name(e1, parse_dict, ready):
    e1["data"]["datasets"]["main"]["dataset"] = "other_dataset"
    run = parse_dict(e1).expand_runs()[0]
    expect_machine_error(
        lambda: run.check_on_machine(run.resolve_paths(ready)), "нет выборки other_dataset", E1_DATASET, M(1)
    )


def test_check_1_broken_certificate(e1, parse_dict, ready):
    certificate = ready.datasets_root / "domain-detection" / "v1.0.0" / "seed_1" / "config" / "certificate.yaml"
    data = yaml.safe_load(certificate.read_text(encoding="utf-8"))
    del data["splits"]["test"]
    certificate.write_text(yaml.safe_dump(data), encoding="utf-8")
    run = parse_dict(e1).expand_runs()[0]
    expect_machine_error(
        lambda: run.check_on_machine(run.resolve_paths(ready)), "не прочитан", "splits.test", M(1)
    )


def test_check_1_certificate_version_differs(e1, parse_dict, ready):
    certificate = ready.datasets_root / "domain-detection" / "v1.0.0" / "seed_2" / "config" / "certificate.yaml"
    data = yaml.safe_load(certificate.read_text(encoding="utf-8"))
    data["dataset"]["version"] = "v2.0.0"
    certificate.write_text(yaml.safe_dump(data), encoding="utf-8")
    run = parse_dict(e1).expand_runs()[1]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(ready)), "version", M(1))


def test_check_2_imagenet_weights_not_supported_yet(rich, parse_dict, machine):
    run = parse_dict(rich).expand_runs()[0]
    with pytest.raises(MachineCheckError) as info:
        run.check_on_machine(run.resolve_paths(machine))
    assert any(v.check == M(2) and "todo 6" in v.message for v in info.value.violations)


# --- проверка на машине 4: файл демографии выборки (todo 21) ----------------

E1_VERSION = ("domain-detection", "v1.0.0")


def _version_folder(machine: MachineFolders) -> Path:
    return machine.datasets_root.joinpath(*E1_VERSION)


def _edit_certificate(machine: MachineFolders, seed: int, edit) -> None:
    path = _version_folder(machine) / f"seed_{seed}" / "config" / "certificate.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    edit(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_check_4_database_not_required(e1, parse_dict, ready):
    ready.database_file.unlink()
    for run in parse_dict(e1).expand_runs():
        run.check_on_machine(run.resolve_paths(ready))


def test_check_4_no_reference_in_certificate(e1, parse_dict, ready):
    _edit_certificate(ready, 1, lambda data: data["storage"].pop("demographics"))
    run = parse_dict(e1).expand_runs()[0]
    expect_machine_error(
        lambda: run.check_on_machine(run.resolve_paths(ready)), "storage.demographics", "main", "сид 1", "seed_1", M(4)
    )


def test_check_4_reference_to_missing_file(e1, parse_dict, ready):
    _edit_certificate(ready, 1, lambda data: data["storage"].update(demographics="../../missing.csv"))
    run = parse_dict(e1).expand_runs()[0]
    expect_machine_error(
        lambda: run.check_on_machine(run.resolve_paths(ready)), "файла демографии нет", "missing.csv", "сид 1", M(4)
    )


def test_check_4_info_missing(e1, parse_dict, ready):
    (_version_folder(ready) / "demographics.yaml").unlink()
    run = parse_dict(e1).expand_runs()[0]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(ready)), "demographics.yaml", "main", M(4))


def test_check_4_hash_differs(e1, parse_dict, ready):
    csv_path = _version_folder(ready) / "demographics.csv"
    csv_path.write_text(csv_path.read_text(encoding="utf-8") + "1,F,50,2150,,0\n", encoding="utf-8")
    run = parse_dict(e1).expand_runs()[0]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(ready)), "sha256", "сид 1", M(4))


def test_check_4_not_required_without_report(e1, parse_dict, ready):
    del e1["report"]
    (_version_folder(ready) / "demographics.csv").unlink()
    for run in parse_dict(e1).expand_runs():
        run.check_on_machine(run.resolve_paths(ready))


def test_check_4_copy_is_checked_once(rich, parse_dict, machine):
    for dataset, seeds in (("d110_pleural_effusion", (3,)), ("s120_pleural_effusion", (7,))):
        make_dataset(
            machine.datasets_root, dataset=dataset, task="pleural-effusion", seeds=seeds,
            images=make_images(10, 1), image_size=8, demographics=False,
        )
    run = parse_dict(rich).expand_runs()[0]
    with pytest.raises(MachineCheckError) as info:
        run.check_on_machine(run.resolve_paths(machine))
    fourth = [v for v in info.value.violations if v.check == M(4)]
    assert len(fourth) == 2, fourth
    assert sum("seed_7" in v.message for v in fourth) == 1


def test_check_4_own_experiment_report(e1, parse_dict, ready):
    _edit_certificate(ready, 5, lambda data: data["storage"].pop("demographics"))
    config = parse_dict(e1)
    expect_machine_error(
        lambda: config.check_report_on_machine(config.resolve_report_paths(ready)), "сид 5", "storage.demographics", M(4)
    )


# --- проверка на машине 3: модель по ссылке ---------------------------------


def _save_run(machine: MachineFolders, config, index: int, *, model_files: bool = True, done: bool = True) -> Path:
    run = config.expand_runs()[index]
    paths = run.resolve_paths(machine)
    paths.run_folder.mkdir(parents=True, exist_ok=True)
    (paths.run_folder / "config.yaml").write_text(
        yaml.safe_dump(run.to_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    if model_files and paths.trained_model_file is not None:
        paths.trained_model_file.parent.mkdir(parents=True, exist_ok=True)
        paths.trained_model_file.write_bytes(b"model")
        paths.patients_file.write_text("patient_id,role\n", encoding="utf-8")
    steps = {name: {"state": "done" if done else "failed"} for name in ("data", "training", "performance")}
    (paths.run_folder / "status.yaml").write_text(yaml.safe_dump({"steps": steps}), encoding="utf-8")
    if paths.outputs_file is not None and done:
        paths.outputs_file.parent.mkdir(parents=True, exist_ok=True)
        paths.outputs_file.write_text("x\n", encoding="utf-8")
    return paths.run_folder


@pytest.fixture
def source(e1, parse_dict, ready):
    """Эксперимент-источник a1_e1_pean_tiny с готовыми запусками 1 и 2."""
    config = parse_dict(e1)
    for index in (0, 1):
        _save_run(ready, config, index)
    return config


def _by_reference(e1: dict, *, source: str = "a1_e1_pean_tiny") -> dict:
    config = deep(e1)
    config["name"] = "a1_e3_uses_model"
    del config["training"]
    config["performance"]["model"] = {"kind": "experiment", "name": source}
    config["seeds"]["dataset"]["main"] = [1, 2]
    return config


def test_check_3_model_by_reference_passes(e1, parse_dict, ready, source):
    run = parse_dict(_by_reference(e1)).expand_runs()[1]
    paths = run.resolve_paths(ready)
    assert paths.model_file == ready.results_root / "a1_e1_pean_tiny" / "dataset_main-002_training_042" / "model" / "model.ckpt"
    assert paths.patients_file == paths.model_file.parent / "patients.csv"
    run.check_on_machine(paths)


def test_check_3_extra_dataset_in_current_is_allowed(e1, parse_dict, ready, source):
    config = _by_reference(e1)
    config["data"]["datasets"]["Mcopy"] = dict(config["data"]["datasets"]["main"])
    config["seeds"]["dataset"]["Mcopy"] = [1, 2]
    run = parse_dict(config).expand_runs()[0]
    paths = run.resolve_paths(ready)
    assert paths.model_file.parents[1].name == "dataset_main-001_training_042"
    run.check_on_machine(paths)


def test_check_3_source_missing(e1, parse_dict, ready):
    run = parse_dict(_by_reference(e1, source="no_such_experiment")).expand_runs()[0]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(ready)), "no_such_experiment", M(3))


def test_check_3_no_run_with_these_seeds(e1, parse_dict, ready, source):
    config = _by_reference(e1)
    config["seeds"]["dataset"]["main"] = [5]
    run = parse_dict(config).expand_runs()[0]
    expect_machine_error(
        lambda: run.check_on_machine(run.resolve_paths(ready)), "нет запуска с сидами", "dataset_main-005_training_042", M(3)
    )


def test_check_3_source_dataset_differs(e1, parse_dict, ready, source):
    config = _by_reference(e1)
    config["data"]["datasets"]["main"]["dataset_version"] = "v1.0.1"
    make_dataset(ready.datasets_root, dataset=E1_DATASET, version="v1.0.1", seeds=(1, 2), images=make_images(10, 1), image_size=8)
    run = parse_dict(config).expand_runs()[0]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(ready)), "версия v1.0.1", M(3))


def test_check_3_source_model_file_missing(e1, parse_dict, ready, source):
    (ready.results_root / "a1_e1_pean_tiny" / "dataset_main-001_training_042" / "model" / "model.ckpt").unlink()
    run = parse_dict(_by_reference(e1)).expand_runs()[0]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(ready)), "нет файла модели", M(3))


def test_check_3_threshold_part_in_source_train_on(e1, parse_dict, ready, source):
    config = _by_reference(e1)
    config["report"]["groups"]["training_part"] = {"data": "main", "parts": ["validation"], "where": {}}
    source_config = deep(e1)
    source_config["name"] = "src_validation_in_train"
    source_config["training"]["train_on"] = [{"data": "main", "parts": ["training", "validation"]}]
    source_config["training"]["validate_on"] = []
    source_config["training"]["stopping"] = {"monitor": "none"}
    source_config["training"]["scheduler"] = {"name": "none"}
    source_config["report"]["threshold"] = {"rule": "fixed", "value": 0.5}
    _save_run(ready, parse_dict(source_config), 0)
    config["performance"]["model"]["name"] = "src_validation_in_train"
    config["seeds"]["dataset"]["main"] = [1]
    run = parse_dict(config).expand_runs()[0]
    expect_machine_error(
        lambda: run.check_on_machine(run.resolve_paths(ready)), "порог выбирался бы на данных обучения", M(3)
    )


def test_check_3_chain_to_external_requires_fixed(e1, parse_dict, ready):
    middle = deep(e1)
    middle["name"] = "middle_external"
    del middle["training"]
    middle["performance"]["model"] = {"kind": "external", "name": "chexpert"}
    middle["report"]["threshold"] = {"rule": "fixed", "value": 0.5}
    middle["seeds"]["dataset"]["main"] = [1]
    _save_run(ready, parse_dict(middle), 0, model_files=False)
    folder = ready.results_root / "middle_external" / "dataset_main-001_training_042" / "model"
    folder.mkdir(parents=True)
    (folder / "model.ckpt").write_bytes(b"m")
    (folder / "patients.csv").write_text("patient_id,role\n", encoding="utf-8")
    config = _by_reference(e1, source="middle_external")
    config["seeds"]["dataset"]["main"] = [1]
    run = parse_dict(config).expand_runs()[0]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(ready)), "допустим только threshold.rule: fixed", M(3))


def test_check_3_external_model_file_missing(ext, parse_dict, machine):
    config = parse_dict(ext)
    machine.database_file.parent.mkdir(parents=True)
    machine.database_file.write_bytes(b"")
    make_dataset(machine.datasets_root, dataset="d110_pleural_effusion", task="pleural-effusion", seeds=(1,), images=make_images(10, 1), image_size=8)
    run = config.expand_runs()[0]
    expect_machine_error(lambda: run.check_on_machine(run.resolve_paths(machine)), "файла внешней модели нет", M(3))


def test_check_3_external_model_without_pretrained_root(ext, parse_dict, machine):
    no_root = MachineFolders(machine.datasets_root, machine.database_file, None, machine.results_root)
    run = parse_dict(ext).expand_runs()[0]
    with pytest.raises(MachineCheckError) as info:
        run.check_on_machine(run.resolve_paths(no_root))
    assert any(v.check == M(3) and "корень pretrained не задан" in v.message for v in info.value.violations)


# --- проверка на машине 5: отчёт по ссылке ---------------------------------


def test_check_5_report_by_reference_passes(ref_exp, parse_dict, ready, source):
    config = parse_dict(ref_exp)
    config.check_report_on_machine(config.resolve_report_paths(ready))


def test_check_5_experiment_missing(ref_exp, parse_dict, ready):
    config = parse_dict(ref_exp)
    expect_machine_error(
        lambda: config.check_report_on_machine(config.resolve_report_paths(ready)), "a1_e1_pean_tiny", M(5)
    )


def test_check_5_unfinished_run(ref_exp, e1, parse_dict, ready, source):
    _save_run(ready, source, 2, done=False)
    config = parse_dict(ref_exp)
    expect_machine_error(
        lambda: config.check_report_on_machine(config.resolve_report_paths(ready)),
        "dataset_main-003_training_042",
        "не завершён",
        M(5),
    )


def test_check_5_group_dataset_not_in_source(ref_exp, parse_dict, ready, source):
    ref_exp["report"]["groups"]["x_test"]["data"] = "other"
    config = parse_dict(ref_exp)
    expect_machine_error(
        lambda: config.check_report_on_machine(config.resolve_report_paths(ready)), "выборки other нет", M(5)
    )


def test_check_4_report_database_not_required(ref_exp, parse_dict, ready, source):
    ready.database_file.unlink()
    config = parse_dict(ref_exp)
    config.check_report_on_machine(config.resolve_report_paths(ready))


def test_check_4_report_by_reference_source_dataset(ref_exp, parse_dict, ready, source):
    # Запуски эксперимента-источника — сиды 1 и 2; у сида 2 нет ссылки, у сида 3 (не запуск источника) тоже.
    _edit_certificate(ready, 2, lambda data: data["storage"].pop("demographics"))
    _edit_certificate(ready, 3, lambda data: data["storage"].pop("demographics"))
    config = parse_dict(ref_exp)
    error = expect_machine_error(
        lambda: config.check_report_on_machine(config.resolve_report_paths(ready)),
        "сид 2", "storage.demographics", "a1_e1_pean_tiny", M(4),
    )
    assert "сид 3" not in str(error)


def test_check_4_report_by_reference_hash_differs(ref_exp, parse_dict, ready, source):
    csv_path = _version_folder(ready) / "demographics.csv"
    csv_path.write_bytes(csv_path.read_bytes() + b"1,,,,,0\n")
    config = parse_dict(ref_exp)
    # Одна версия выборки на два запуска источника — одно нарушение на папку сида.
    error = expect_machine_error(
        lambda: config.check_report_on_machine(config.resolve_report_paths(ready)), "sha256", M(4), count=2
    )
    assert "сид 1" in str(error) and "сид 2" in str(error)
