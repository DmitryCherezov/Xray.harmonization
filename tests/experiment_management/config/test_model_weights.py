"""Таблица «архитектура → веса» (межблочная проверка 5) и её сверка с ``ModelCatalog``."""

import pytest

from experiment_management.config.model_weights import ARCHITECTURE_WEIGHTS


def test_pean_only_scratch():
    pean = [name for name in ARCHITECTURE_WEIGHTS if not name.startswith("pean_res") and not name.startswith("pean_wide")]
    assert pean
    assert all(ARCHITECTURE_WEIGHTS[name] == {"scratch"} for name in pean)


@pytest.mark.parametrize("prefix", ["pean_resnet", "pean_resnext", "pean_wide_resnet"])
def test_resnet_family_scratch_and_imagenet(prefix):
    names = [name for name in ARCHITECTURE_WEIGHTS if name.startswith(prefix)]
    assert names
    assert all(ARCHITECTURE_WEIGHTS[name] == {"scratch", "imagenet"} for name in names)


def test_architectures_match_model_catalog():
    pytest.importorskip("torch")
    from utils.models.model_catalog import ModelCatalog

    assert set(ARCHITECTURE_WEIGHTS) == set(ModelCatalog().available_models())
