"""Блок report: структурные проверки 2–8."""

import pytest

from experiment_management.config.blocks import SubgroupsSection

from .conftest import S, load, section

R = "блок report"


# --- структурная проверка 2 -------------------------------------------------


@pytest.mark.parametrize("key", ["type", "groups", "threshold", "sections"])
def test_structural_2_report_missing_parameter(e1, expect_error, key):
    del e1["report"][key]
    expect_error(e1, f"{R}, {key}: пропущен параметр", S(2))


def test_structural_2_report_extra_key(e1, expect_error):
    e1["report"]["title"] = "x"
    expect_error(e1, f"{R}, title: лишний ключ", S(2))


def test_structural_2_group_missing_where(e1, expect_error):
    del e1["report"]["groups"]["test"]["where"]
    expect_error(e1, f"{R}, groups.test.where: пропущен параметр", S(2))


def test_structural_2_section_extra_key(e1, expect_error):
    section(e1, "overall")["title"] = "Итог"
    expect_error(e1, f"{R}, sections[1].title: лишний ключ", S(2))


def test_structural_2_passport_has_no_parameters(e1, expect_error):
    section(e1, "passport")["groups"] = ["test"]
    expect_error(e1, f"{R}, sections[0].groups: лишний ключ", S(2))


def test_structural_2_ci_missing_level(e1, expect_error):
    del e1["report"]["ci"]["level"]
    expect_error(e1, f"{R}, ci.level: пропущен параметр", S(2))


# --- структурная проверка 3 -------------------------------------------------


def test_structural_3_unknown_report_type(e1, expect_error):
    e1["report"]["type"] = "run"
    expect_error(e1, f"{R}, type", "вид отчёта: имя run не найдено, есть: comparison, experiment, single_run", S(3))


def test_structural_3_unknown_section(e1, expect_error):
    e1["report"]["sections"].append({"name": "summary"})
    expect_error(e1, f"{R}, sections[4].name", "раздел отчёта: имя summary не найдено", S(3))


def test_structural_3_unknown_metric(e1, expect_error):
    section(e1, "overall")["metrics"] = ["auc", "precision"]
    expect_error(e1, f"{R}, sections[1].metrics[1]", S(3))


def test_structural_3_metrics_no_repeats(e1, expect_error):
    section(e1, "overall")["metrics"] = ["auc", "auc"]
    expect_error(e1, f"{R}, sections[1].metrics", "повторяются", S(3))


def test_structural_3_unknown_plot(e1, expect_error):
    section(e1, "overall")["plots"] = ["calibration"]
    expect_error(e1, f"{R}, sections[1].plots[0]", S(3))


def test_structural_3_subgroups_plot_only_forest(e1, expect_error):
    section(e1, "subgroups")["plots"] = ["roc"]
    expect_error(e1, f"{R}, sections[2].plots[0]", "допустимы: forest", S(3))


def test_structural_3_group_part_all_not_allowed(e1, expect_error):
    e1["report"]["groups"]["test"]["parts"] = ["all"]
    expect_error(e1, f"{R}, groups.test.parts[0]", "допустимы: training, validation, test", S(3))


def test_structural_3_race_allowed_in_by_and_where(rich, parse):
    report = parse(rich).report
    assert ["race"] in report.sections[2].by
    assert report.groups["b_all_white"].where == {"race": "White"}


@pytest.mark.parametrize("race", ["White", "Black", "Asian", "any"])
def test_structural_3_race_categories(rich, parse, race):
    rich["report"]["groups"]["b_all_white"]["where"] = {"race": race}
    assert parse(rich).report.groups["b_all_white"].where["race"] == race


@pytest.mark.parametrize("race", ["white", "WHITE", "Native", "Hispanic", "Other", "Unknown", "ANY"])
def test_structural_3_race_value_exact(rich, expect_error, race):
    rich["report"]["groups"]["b_all_white"]["where"] = {"race": race}
    expect_error(rich, f"{R}, groups.b_all_white.where.race", "допустимы: White, Black, Asian, any", S(3))


@pytest.mark.parametrize("sex", ["female", "f", "X"])
def test_structural_3_sex_value(e1, expect_error, sex):
    e1["report"]["groups"]["test_female"]["where"] = {"sex": sex}
    expect_error(e1, f"{R}, groups.test_female.where.sex", "допустимы: F, M", S(3))


def test_structural_3_age_group_not_in_where(e1, expect_error):
    e1["report"]["groups"]["test_female"]["where"] = {"age_group": "40-59"}
    expect_error(e1, "where.age_group", "только в разделе subgroups", S(3))


def test_structural_3_unknown_where_key(e1, expect_error):
    e1["report"]["groups"]["test_female"]["where"] = {"diagnosis": "effusion"}
    expect_error(e1, "where.diagnosis", "допустимы: sex, race", S(3))


@pytest.mark.parametrize("by", [[["diagnosis"]], [[]], [], [["sex", "sex"]], [["sex"], ["sex"]]])
def test_structural_3_subgroups_by(e1, expect_error, by):
    section(e1, "subgroups")["by"] = by
    section(e1, "subgroups").pop("age_groups")
    expect_error(e1, f"{R}, sections[2].by", S(3))


@pytest.mark.parametrize(
    "pairs, fragment",
    [
        ([[59, 40]], "0 ≤ a ≤ b"),
        ([[-1, 10]], "0 ≤ a ≤ b"),
        ([[18, 39, 50]], "пар"),
        ([[18.5, 39]], "целых"),
        ([[18, True]], "целых"),
        ([[18, 39], [18, 39]], "повторяются"),
        ([], "не может быть пустым"),
    ],
)
def test_structural_3_age_groups_pairs(e1, expect_error, pairs, fragment):
    section(e1, "subgroups")["age_groups"] = pairs
    expect_error(e1, f"{R}, sections[2].age_groups", fragment, S(3))


def test_structural_3_age_groups_order_and_overlap_not_checked(e1, parse):
    section(e1, "subgroups")["age_groups"] = [[60, 79], [18, 65], [40, 40]]
    sub = parse(e1).report.sections[2]
    assert isinstance(sub, SubgroupsSection)
    assert sub.age_groups == [(60, 79), (18, 65), (40, 40)]


@pytest.mark.parametrize("value", [1.5, -0.1, "0.5"])
def test_structural_3_threshold_value(ext, expect_error, value):
    ext["report"]["threshold"]["value"] = value
    expect_error(ext, f"{R}, threshold.value", S(3))


@pytest.mark.parametrize("key, value", [("level", 1.0), ("level", 0), ("n_resamples", 0), ("n_resamples", 2000.0)])
def test_structural_3_ci_values(e1, expect_error, key, value):
    e1["report"]["ci"][key] = value
    expect_error(e1, f"{R}, ci.{key}", S(3))


@pytest.mark.parametrize("name", ["A1_e2_effusion_a", "a1-e2-effusion-a", "a" * 65])
def test_structural_3_report_experiments_name_rule(cmp, expect_error, name):
    cmp["report"]["experiments"]["x"] = name
    expect_error(cmp, f"{R}, experiments.x", "имя эксперимента", S(3))


def test_structural_3_report_experiments_short_name(cmp, expect_error):
    cmp["report"]["experiments"]["x_1"] = cmp["report"]["experiments"].pop("x")
    expect_error(cmp, f"{R}, experiments.x_1", "[A-Za-z0-9]+", S(3))


def test_structural_3_correction(cmp, expect_error):
    section(cmp, "comparisons")["correction"] = "fdr"
    expect_error(cmp, f"{R}, sections[1].correction", "none, holm, bonferroni", S(3))


def test_structural_3_comparison_item_same_group(cmp, expect_error):
    section(cmp, "comparisons")["items"][0]["b"] = "x_test"
    expect_error(cmp, f"{R}, sections[1].items[0]", "сама с собой", S(3))


def test_structural_3_section_groups_not_empty(e1, expect_error):
    section(e1, "overall")["groups"] = []
    expect_error(e1, f"{R}, sections[1].groups", "не может быть пустым", S(3))


def test_structural_3_min_group_size(e1, expect_error):
    section(e1, "subgroups")["min_group_size"] = 0
    expect_error(e1, f"{R}, sections[2].min_group_size", S(3))


# --- структурная проверка 4 -------------------------------------------------


def test_structural_4_threshold_value_required_with_fixed(ext, expect_error):
    del ext["report"]["threshold"]["value"]
    expect_error(ext, f"{R}, threshold.value: пропущен параметр", "rule: fixed", S(4))


def test_structural_4_threshold_value_forbidden_with_youden(e1, expect_error):
    e1["report"]["threshold"]["value"] = 0.5
    expect_error(e1, f"{R}, threshold.value: параметр писать нельзя", "rule: fixed", S(4))


def test_structural_4_chosen_on_required_with_youden(e1, expect_error):
    del e1["report"]["threshold"]["chosen_on"]
    expect_error(e1, f"{R}, threshold.chosen_on: пропущен параметр", "rule: youden", S(4))


def test_structural_4_chosen_on_forbidden_with_fixed(ext, expect_error):
    ext["report"]["threshold"]["chosen_on"] = "test"
    expect_error(ext, f"{R}, threshold.chosen_on: параметр писать нельзя", "rule: youden", S(4))


def test_structural_4_threshold_always_required(expect_error):
    config = load("min_model_by_reference_passport")
    del config["report"]["threshold"]
    expect_error(config, f"{R}, threshold: пропущен параметр", S(2))


def test_structural_4_ci_required_with_interval_sections(e1, expect_error):
    del e1["report"]["ci"]
    expect_error(e1, f"{R}, ci: пропущен параметр", "overall, subgroups или comparisons", S(4))


def test_structural_4_ci_forbidden_with_passport_only(expect_error):
    config = load("min_model_by_reference_passport")
    config["report"]["ci"] = {"n_resamples": 2000, "level": 0.95}
    expect_error(config, f"{R}, ci: параметр писать нельзя", S(4))


@pytest.mark.parametrize("name", ["overall", "subgroups", "comparisons"])
def test_structural_4_each_interval_section_needs_ci(e1, expect_error, name):
    e1["report"]["sections"] = [section(e1, "passport"), section(e1, name)]
    del e1["report"]["ci"]
    expect_error(e1, f"{R}, ci: пропущен параметр", S(4))


def test_structural_4_age_groups_required_with_age_group(e1, expect_error):
    del section(e1, "subgroups")["age_groups"]
    expect_error(e1, f"{R}, sections[2].age_groups: пропущен параметр", "age_group", S(4))


def test_structural_4_age_groups_forbidden_without_age_group(rich, expect_error):
    section(rich, "subgroups")["age_groups"] = [[18, 39]]
    expect_error(rich, f"{R}, sections[2].age_groups: параметр писать нельзя", S(4))


# --- структурная проверка 5 -------------------------------------------------


def test_structural_5_experiments_required_without_data(cmp, expect_error):
    del cmp["report"]["experiments"]
    expect_error(cmp, f"{R}, experiments: пропущен параметр", "по ссылке", S(5))


def test_structural_5_group_experiment_required_without_data(cmp, expect_error):
    del cmp["report"]["groups"]["x_test"]["experiment"]
    expect_error(cmp, f"{R}, groups.x_test.experiment: пропущен параметр", S(5))


def test_structural_5_chosen_on_dict_without_data(cmp, expect_error):
    cmp["report"]["threshold"]["chosen_on"] = "x_val"
    expect_error(cmp, f"{R}, threshold.chosen_on", "словарём", S(5))


def test_structural_5_experiments_forbidden_with_data(e1, expect_error):
    e1["report"]["experiments"] = {"x": "a1_e1_pean_tiny_old"}
    expect_error(e1, f"{R}, experiments: параметр писать нельзя", S(5))


def test_structural_5_group_experiment_forbidden_with_data(e1, expect_error):
    e1["report"]["groups"]["test"]["experiment"] = "x"
    expect_error(e1, f"{R}, groups.test.experiment: параметр писать нельзя", S(5))


def test_structural_5_chosen_on_single_tag_with_data(e1, expect_error):
    e1["report"]["threshold"]["chosen_on"] = {"x": "validation"}
    expect_error(e1, f"{R}, threshold.chosen_on", "один тег группы", S(5))


# --- структурная проверка 6 -------------------------------------------------


@pytest.mark.parametrize("test", ["wilcoxon", "mann_whitney", "t_test"])
def test_structural_6_single_run_tests(rich, expect_error, test):
    section(rich, "comparisons")["items"][1]["test"] = test
    expect_error(rich, f"{R}, sections[3].items[1].test", "single_run", S(6))


@pytest.mark.parametrize("test", ["bootstrap_paired", "delong_paired", "welch_t"])
def test_structural_6_experiment_tests(e1, expect_error, test):
    section(e1, "comparisons")["items"][0]["test"] = test
    expect_error(e1, f"{R}, sections[3].items[0].test", "experiment", S(6))


@pytest.mark.parametrize("test", ["wilcoxon", "bootstrap_unpaired"])
def test_structural_6_comparison_tests(cmp, expect_error, test):
    section(cmp, "comparisons")["items"][0]["test"] = test
    expect_error(cmp, f"{R}, sections[1].items[0].test", "comparison", S(6))


@pytest.mark.parametrize("test", ["delong_paired", "delong_unpaired"])
def test_structural_6_delong_only_with_auc(rich, expect_error, test):
    section(rich, "comparisons")["items"][1]["test"] = test
    expect_error(rich, f"{R}, sections[3].items[1].test", "только при metric: auc", S(6))


@pytest.mark.parametrize(
    "fixture, index, effect_size",
    [
        ("rich", 3, "rank_biserial_paired"),
        ("rich", 3, "cliffs_delta"),
        ("e1", 3, "cliffs_delta"),
        ("cmp", 1, "rank_biserial_paired"),
    ],
)
def test_structural_6_effect_size_by_report_type(request, expect_error, fixture, index, effect_size):
    config = request.getfixturevalue(fixture)
    config["report"]["sections"][index]["effect_size"] = effect_size
    expect_error(config, f"{R}, sections[{index}].effect_size", "недопустим в отчёте вида", S(6))


# --- структурная проверка 7 -------------------------------------------------


def test_structural_7_metrics_not_empty(e1, expect_error):
    section(e1, "overall")["metrics"] = []
    expect_error(e1, f"{R}, sections[1].metrics", "не может быть пустым", S(7))


def test_structural_7_sections_not_empty(e1, expect_error):
    e1["report"]["sections"] = []
    del e1["report"]["ci"]
    expect_error(e1, f"{R}, sections", "не может быть пустым", S(7))


def test_structural_7_items_not_empty(e1, expect_error):
    section(e1, "comparisons")["items"] = []
    expect_error(e1, f"{R}, sections[3].items", "не может быть пустым", S(7))


def test_structural_7_plots_and_where_may_be_empty(e1, parse):
    section(e1, "overall")["plots"] = []
    report = parse(e1).report
    assert report.sections[1].plots == []
    assert report.groups["test"].where == {}


# --- структурная проверка 8 -------------------------------------------------


def test_structural_8_passport_required(e1, expect_error):
    e1["report"]["sections"] = e1["report"]["sections"][1:]
    expect_error(e1, f"{R}, sections", "passport должен быть ровно один раз, найдено: 0", S(8))


def test_structural_8_passport_exactly_once(e1, expect_error):
    e1["report"]["sections"].append({"name": "passport"})
    expect_error(e1, f"{R}, sections", "найдено: 2", S(8))


# --- ревью 2026-12-07 ---------------------------------------------------------


@pytest.mark.parametrize("bad", [5, "overall", {"title": "x"}, {"name": 7}])
def test_broken_sections_give_no_false_ci_error(e1, expect_error, bad):
    e1["report"]["sections"] = [section(e1, "passport"), bad]
    error = expect_error(e1, f"{R}, sections[1]")
    assert "ci" not in {v.place.rsplit(".", 1)[-1] for v in error.violations}


def test_unknown_section_name_gives_no_false_ci_error(e1, expect_error):
    e1["report"]["sections"] = [section(e1, "passport"), {"name": "overal"}]
    expect_error(e1, f"{R}, sections[1].name", S(3))


def test_structural_3_report_experiments_keys_differ_only_by_case(cmp, expect_error):
    cmp["report"]["experiments"]["X"] = "a1_e2_effusion_c"
    expect_error(cmp, f"{R}, experiments", "отличаются только регистром: x, X", S(3))
