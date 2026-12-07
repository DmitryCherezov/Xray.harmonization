"""Межблочные проверки 1–12 (проверка 10 к варианту no_harmonization не применима)."""

import pytest

from .conftest import X, load, section

MAIN_COPY = {"dataset": "s120", "task": "domain-detection", "dataset_version": "v1.0.0"}


def _add_dataset(config: dict, name: str, ref: dict | None = None) -> None:
    config["data"]["datasets"][name] = dict(ref or MAIN_COPY)
    length = len(next(iter(config["seeds"]["dataset"].values())))
    config["seeds"]["dataset"][name] = list(range(100, 100 + length))


# --- 1. сочетание блоков ----------------------------------------------------


@pytest.mark.parametrize("block", ["harmonization", "training", "performance"])
def test_cross_block_1_block_requires_data(cmp, e1, expect_error, block):
    cmp[block] = e1[block]
    if block == "performance":
        cmp[block] = {"block_name": "logits", "model": {"kind": "experiment", "name": "a1_e2_effusion_a"}}
    expect_error(cmp, f"блок {block}: блок {block} требует блока data", X(1))


def test_cross_block_1_config_without_data_needs_report(expect_error):
    expect_error({"name": "empty", "description": "Пустой конфиг."}, "должен содержать блок report", X(1))


def test_cross_block_1_own_report_requires_performance(e1, expect_error):
    del e1["performance"]
    expect_error(e1, "блок report", "требует блоков data и performance", X(1))


def test_cross_block_1_comparison_only_by_reference(e1, expect_error):
    e1["report"]["type"] = "comparison"
    comparisons = section(e1, "comparisons")
    comparisons["effect_size"] = "none"
    comparisons["items"][0]["test"] = "mann_whitney"
    expect_error(e1, "блок report, type", "только в отчёте по ссылке", X(1))


def test_cross_block_1_data_only_is_valid(parse):
    config = parse(load("min_data_only"))
    assert config.training is None and config.report is None


# --- 2. модель задана ровно одним способом ----------------------------------


def test_cross_block_2_model_not_defined(e1, expect_error):
    del e1["training"]
    expect_error(e1, "блок performance", "модель не задана", X(2))


def test_cross_block_2_model_defined_twice(e1, expect_error):
    e1["performance"]["model"] = {"kind": "experiment", "name": "a1_e1_pean_tiny_old"}
    expect_error(e1, "блок performance, model", "модель задана дважды", X(2))


# --- 3. имена выборок есть в data.datasets ----------------------------------


def test_cross_block_3_train_on_unknown_dataset(rich, expect_error):
    rich["training"]["train_on"].append({"data": "C", "parts": ["training"]})
    expect_error(rich, "блок training, train_on[1].data", "выборки C нет в data.datasets, есть: A, B, Bqm", X(3))


def test_cross_block_3_validate_on_unknown_dataset(e1, expect_error):
    e1["training"]["train_on"].append({"data": "C", "parts": ["training"]})
    e1["training"]["validate_on"].append({"data": "C", "parts": ["validation"]})
    error = expect_error(e1, "блок training, validate_on[1].data", "выборки C нет", X(3), count=2)
    assert all(v.check == X(3) for v in error.violations)


def test_cross_block_3_report_group_unknown_dataset(e1, expect_error):
    e1["report"]["groups"]["other"] = {"data": "C", "parts": ["test"], "where": {}}
    expect_error(e1, "блок report, groups.other.data", "выборки C нет", X(3))


def test_cross_block_3_not_applied_to_groups_by_reference(cmp, parse):
    assert parse(cmp).report.groups["x_test"].data == "A"


# --- 4. validate_on и train_on ----------------------------------------------


def test_cross_block_4_validate_on_dataset_in_train_on(e1, expect_error):
    _add_dataset(e1, "B")
    e1["training"]["validate_on"] = [{"data": "B", "parts": ["validation"]}]
    expect_error(e1, "блок training, validate_on[0].data", "выборки B нет в train_on", X(4))


def test_cross_block_4_parts_not_shared(e1, expect_error):
    e1["training"]["validate_on"][0]["parts"] = ["validation", "training"]
    expect_error(e1, "validate_on[0].parts", "части training выборки main есть и в train_on, и в validate_on", X(4))


def test_cross_block_4_no_validation_needs_monitor_none(e1, expect_error):
    e1["training"]["validate_on"] = []
    expect_error(e1, "блок training, stopping.monitor", "validate_on: []", X(4))


def test_cross_block_4_joint_training_with_stopping_on_one(e1, parse):
    _add_dataset(e1, "B")
    e1["training"]["train_on"].append({"data": "B", "parts": ["training", "validation", "test"]})
    config = parse(e1)
    assert [s.data for s in config.training.train_on] == ["main", "B"]


def test_cross_block_4_copy_is_a_different_dataset(rich, expect_error):
    rich["training"]["train_on"] = [{"data": "B", "parts": ["training"]}]
    rich["training"]["validate_on"] = [{"data": "Bqm", "parts": ["validation"]}]
    rich["training"]["stopping"] = {"monitor": "val_loss", "patience": 10}
    rich["report"]["groups"]["a_val"]["data"] = "B"
    expect_error(rich, "validate_on[0].data", "выборки Bqm нет в train_on", X(4))


# --- 5. архитектура и веса --------------------------------------------------


def test_cross_block_5_weights_not_available_for_architecture(e1, expect_error):
    e1["training"]["model"]["weights"] = "imagenet"
    expect_error(e1, "блок training, model.weights", "для архитектуры pean_tiny нет весов imagenet, есть: scratch", X(5))


@pytest.mark.parametrize("name", ["pean_resnet18", "pean_resnext50_32x4d", "pean_wide_resnet50_2"])
def test_cross_block_5_imagenet_for_resnet_family(e1, parse, name):
    e1["training"]["model"].update({"name": name, "weights": "imagenet"})
    assert parse(e1).training.model.weights == "imagenet"


# --- 6. ссылки внутри отчёта ------------------------------------------------


def test_cross_block_6_section_tag_unknown(e1, expect_error):
    section(e1, "overall")["groups"] = ["test_all"]
    expect_error(e1, "блок report, sections[1].groups[0]", "группы test_all нет в report.groups", X(6))


def test_cross_block_6_comparison_tag_unknown(e1, expect_error):
    section(e1, "comparisons")["items"][0]["b"] = "test_men"
    expect_error(e1, "sections[3].items[0].b", "группы test_men нет", X(6))


def test_cross_block_6_chosen_on_tag_unknown(e1, expect_error):
    e1["report"]["threshold"]["chosen_on"] = "val"
    expect_error(e1, "блок report, threshold.chosen_on", "группы val нет", X(6))


def test_cross_block_6_chosen_on_group_only_validation(e1, expect_error):
    e1["report"]["groups"]["validation"]["parts"] = ["validation", "test"]
    expect_error(e1, "threshold.chosen_on", "только часть validation", X(6))


def test_cross_block_6_group_experiment_in_experiments(cmp, expect_error):
    cmp["report"]["groups"]["x_test"]["experiment"] = "z"
    expect_error(cmp, "groups.x_test.experiment", "эксперимента z нет в report.experiments", X(6))


def test_cross_block_6_chosen_on_one_tag_per_experiment(cmp, expect_error):
    cmp["report"]["threshold"]["chosen_on"] = {"x": "x_val"}
    expect_error(cmp, "threshold.chosen_on", "нет тега для y", X(6))


def test_cross_block_6_chosen_on_extra_key(cmp, expect_error):
    cmp["report"]["threshold"]["chosen_on"]["z"] = "x_val"
    expect_error(cmp, "threshold.chosen_on", "лишние ключи z", count=None)


def test_cross_block_6_chosen_on_group_of_its_experiment(cmp, expect_error):
    cmp["report"]["threshold"]["chosen_on"] = {"x": "y_val", "y": "x_val"}
    error = expect_error(cmp, "группа y_val относится к эксперименту y, а не к x", X(6), count=2)
    assert {v.place for v in error.violations} == {
        "report.threshold.chosen_on.x",
        "report.threshold.chosen_on.y",
    }


# --- 7. отчёт по ссылке: число экспериментов и имя --------------------------


def test_cross_block_7_single_experiment_for_experiment_report(ref_exp, expect_error):
    ref_exp["report"]["experiments"]["y"] = "a1_e1_pean_small"
    ref_exp["report"]["groups"]["y_val"] = {"experiment": "y", "data": "main", "parts": ["validation"], "where": {}}
    ref_exp["report"]["threshold"]["chosen_on"]["y"] = "y_val"
    expect_error(ref_exp, "блок report, experiments", "ровно один эксперимент, указано: 2", X(7))


def test_cross_block_7_single_experiment_for_single_run_report(ref_exp, expect_error):
    ref_exp["report"]["type"] = "single_run"
    ref_exp["report"]["experiments"] = {"x": "a1_e1_pean_tiny", "y": "a1_e1_pean_small"}
    ref_exp["report"]["groups"]["y_val"] = {"experiment": "y", "data": "main", "parts": ["validation"], "where": {}}
    ref_exp["report"]["threshold"]["chosen_on"]["y"] = "y_val"
    expect_error(ref_exp, "single_run", "ровно один эксперимент", X(7))


def test_cross_block_7_comparison_needs_two(cmp, expect_error):
    report = cmp["report"]
    report["experiments"] = {"x": "a1_e2_effusion_a"}
    report["groups"] = {k: v for k, v in report["groups"].items() if v["experiment"] == "x"}
    report["threshold"]["chosen_on"] = {"x": "x_val"}
    section(cmp, "comparisons")["items"] = [{"a": "x_test", "b": "x_val", "metric": "auc", "test": "mann_whitney"}]
    expect_error(cmp, "блок report, experiments", "два эксперимента или больше, указано: 1", X(7))


def test_cross_block_7_name_differs_from_referenced(cmp, expect_error):
    cmp["name"] = "a1_e2_effusion_a"
    expect_error(cmp, "experiments.x", "не пишет в папку чужого эксперимента", X(7))


# --- 8. ключи seeds.dataset = data.datasets ---------------------------------


def test_cross_block_8_seeds_key_not_in_data(e1, expect_error):
    e1["seeds"]["dataset"]["B"] = list(range(11, 21))
    expect_error(e1, "верхний уровень, seeds.dataset.B", "выборки B нет в data.datasets", X(8))


def test_cross_block_8_dataset_without_seeds(rich, expect_error):
    del rich["seeds"]["dataset"]["Bqm"]
    expect_error(rich, "seeds.dataset", "у выборки Bqm из data.datasets нет списка сидов", X(8))


# --- 9. копии выборки -------------------------------------------------------


def test_cross_block_9_copies_have_same_seeds(rich, expect_error):
    rich["seeds"]["dataset"]["Bqm"] = [7, 8, 7]
    expect_error(rich, "seeds.dataset", "B, Bqm — копии одной выборки", X(9))


def test_cross_block_9_copy_with_same_seeds_is_valid(rich, parse):
    config = parse(rich)
    assert config.data.datasets["B"] == config.data.datasets["Bqm"]


def test_cross_block_9_other_version_is_not_a_copy(rich, parse):
    rich["data"]["datasets"]["Bqm"]["dataset_version"] = "v2.0.0"
    rich["seeds"]["dataset"]["Bqm"] = [7, 8, 7]
    parse(rich)


# --- 11. где выбирается порог -----------------------------------------------


def test_cross_block_11_threshold_dataset_in_train_on(rich, expect_error):
    rich["report"]["groups"]["a_val"]["data"] = "B"
    expect_error(rich, "блок report, threshold.chosen_on", "выборке B, которой нет в train_on", X(11))


def test_cross_block_11_threshold_part_in_train_on(e1, expect_error):
    training = e1["training"]
    training["train_on"] = [{"data": "main", "parts": ["training", "validation"]}]
    training["validate_on"] = []
    training["scheduler"] = {"name": "none"}
    training["stopping"] = {"monitor": "none"}
    expect_error(e1, "threshold.chosen_on", "часть validation выборки main входит в train_on", X(11))


def test_cross_block_11_threshold_on_training_domain_validation(e1, parse):
    assert parse(e1).report.threshold.chosen_on == "validation"


def test_cross_block_11_not_checked_for_model_by_reference(parse):
    config = load("min_model_by_reference_passport")
    config["report"]["groups"] = {"val": {"data": "A", "parts": ["validation"], "where": {}}}
    config["report"]["threshold"] = {"rule": "youden", "chosen_on": "val"}
    parse(config)  # проверяется на машине (проверка на машине 3)


# --- 12. внешняя модель -----------------------------------------------------


def test_cross_block_12_external_model_needs_fixed_threshold(ext, expect_error):
    ext["report"]["groups"]["val"] = {"data": "A", "parts": ["validation"], "where": {}}
    ext["report"]["threshold"] = {"rule": "youden", "chosen_on": "val"}
    expect_error(ext, "блок report, threshold.rule", "допустим только threshold.rule: fixed", X(12))


def test_cross_block_12_external_model_with_fixed_threshold(ext, parse):
    assert parse(ext).report.threshold.rule == "fixed"


# --- сбор ошибок -------------------------------------------------------------


def test_cross_block_violations_collected_together(e1, expect_error):
    e1["training"]["model"]["weights"] = "imagenet"  # 5
    e1["seeds"]["dataset"]["B"] = list(range(11, 21))  # 8
    e1["performance"]["model"] = {"kind": "experiment", "name": "a1_old"}  # 2
    error = expect_error(e1, X(2), X(5), X(8), count=3)
    assert [v.check for v in error.violations] == [X(2), X(5), X(8)]


def test_cross_block_checks_skipped_when_structural_errors(e1, expect_error):
    e1["training"]["model"]["weights"] = "imagenet"  # межблочная 5
    e1["data"]["image_format"] = "dicom"  # структурная 3
    error = expect_error(e1, "структурная проверка 3")
    assert all("межблочная" not in str(v) for v in error.violations)


def test_cross_block_7_comparison_experiments_differ(cmp, expect_error):
    cmp["report"]["experiments"]["y"] = cmp["report"]["experiments"]["x"]
    expect_error(cmp, "блок report, experiments", "a1_e2_effusion_a", "x, y", X(7))
