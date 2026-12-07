"""``ExperimentConfig.expand_runs``, ``RunConfig.run_id`` и ``RunConfig.to_dict``."""

import dataclasses

import pytest

from experiment_management.config import ConfigError, RunConfig
from experiment_management.config.seeds import SeedsConfig

from .conftest import S


def _two_datasets(rich: dict, a: list[int], b: list[int], training: list[int]) -> dict:
    del rich["data"]["datasets"]["Bqm"]
    rich["seeds"] = {"dataset": {"B": b, "A": a}, "training": training}
    rich["report"]["groups"] = {
        k: v for k, v in rich["report"]["groups"].items() if v["data"] != "Bqm"
    }
    overall = rich["report"]["sections"][1]
    overall["groups"] = ["a_test", "b_all"]
    rich["report"]["sections"][3]["items"] = rich["report"]["sections"][3]["items"][1:]
    return rich


def test_number_of_runs_is_length_times_training_seeds(rich, parse):
    runs = parse(rich).expand_runs()
    assert len(runs) == 3 * 2
    assert all(isinstance(run, RunConfig) for run in runs)


def test_dataset_seeds_paired_by_index(rich, parse):
    runs = parse(rich).expand_runs()
    combos = [(r.dataset_seeds["A"], r.dataset_seeds["B"], r.dataset_seeds["Bqm"], r.training_seed) for r in runs]
    assert combos == [
        (3, 7, 7, 42),
        (3, 7, 7, 7),
        (5, 7, 7, 42),
        (5, 7, 7, 7),
        (1234, 7, 7, 42),
        (1234, 7, 7, 7),
    ]


def test_run_id_example_from_design(rich, parse):
    runs = parse(_two_datasets(rich, a=[3], b=[7], training=[42])).expand_runs()
    assert [r.run_id() for r in runs] == ["dataset_A-003_B-007_training_042"]


def test_run_id_copy_in_folder_name_and_no_truncation(rich, parse):
    ids = [r.run_id() for r in parse(rich).expand_runs()]
    assert ids[0] == "dataset_A-003_B-007_Bqm-007_training_042"
    assert ids[1] == "dataset_A-003_B-007_Bqm-007_training_007"
    assert ids[4] == "dataset_A-1234_B-007_Bqm-007_training_042"
    assert len(set(ids)) == len(ids)


def test_run_id_single_dataset(e1, parse):
    runs = parse(e1).expand_runs()
    assert len(runs) == 10
    assert runs[2].run_id() == "dataset_main-003_training_042"
    assert runs[9].run_id() == "dataset_main-010_training_042"


def test_run_id_names_sorted():
    run = RunConfig("x", "d", {"b": 1, "B": 2, "A": 3}, 5, None, None, None, None, None)
    assert run.run_id() == "dataset_A-003_B-002_b-001_training_005"


def test_two_indices_with_same_seed_set_rejected_at_parse(rich, expect_error):
    rich["seeds"]["dataset"]["A"] = [3, 5, 3]
    expect_error(rich, "одинаковый набор сидов", S(1))


def test_two_indices_with_same_seed_set_rejected_by_expand_runs(rich, parse):
    config = parse(rich)
    broken = dataclasses.replace(
        config, seeds=SeedsConfig(dataset={"A": [3, 3], "B": [7, 7], "Bqm": [7, 7]}, training=[42])
    )
    with pytest.raises(ConfigError, match="одинаковый набор сидов"):
        broken.expand_runs()


def test_report_by_reference_has_no_runs(cmp, parse):
    assert parse(cmp).expand_runs() == []


def test_run_config_carries_blocks_and_description(rich, parse):
    config = parse(rich)
    run = config.expand_runs()[0]
    assert run.experiment_name == config.name
    assert run.description == config.description
    assert (run.data, run.harmonization, run.training, run.performance, run.report) == (
        config.data,
        config.harmonization,
        config.training,
        config.performance,
        config.report,
    )


def test_run_config_to_dict_one_seed_set(rich, parse):
    config = parse(rich)
    saved = config.expand_runs()[4].to_dict()
    assert list(saved) == ["name", "description", "seeds", "data", "harmonization", "training", "performance", "report"]
    assert saved["name"] == "rich_copies_single_run"
    assert saved["seeds"] == {"dataset": {"A": [1234], "B": [7], "Bqm": [7]}, "training": [42]}
    experiment = config.to_dict()
    for block in ("data", "harmonization", "training", "performance", "report"):
        assert saved[block] == experiment[block]


def test_run_config_to_dict_has_only_names(rich, parse):
    import yaml

    text = yaml.safe_dump(parse(rich).expand_runs()[0].to_dict(), allow_unicode=True)
    assert "/" not in text and "\\" not in text


@pytest.mark.parametrize("fixture", ["e1", "rich", "ext"])
def test_run_config_to_dict_parse_equal(request, parse, fixture):
    """Сохранённый конфиг запуска читается парсером обратно и даёт тот же запуск."""
    config = parse(request.getfixturevalue(fixture))
    for run in config.expand_runs():
        again = parse(run.to_dict())
        assert again.to_dict() == run.to_dict()
        assert again.expand_runs() == [run]
