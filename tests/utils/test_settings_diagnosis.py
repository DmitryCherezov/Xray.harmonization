"""Пути диагностических выборок в профиле default: папка задачи сразу под COHORTS_ROOT."""

from __future__ import annotations

from pathlib import Path

from config.settings_data import DataSetsSettings

TASKS = {
    f"{domain}_{disease}_diagnosing_dataset": f"{disease.replace('_', '-')}-{domain}"
    for domain in ("d90", "d110", "s120")
    for disease in ("atelectasis", "pleural_effusion", "cardiomegaly")
}


def test_diagnosis_paths_version_and_seeds(tmp_path: Path):
    roots = {"datasets": tmp_path / "d", "database": tmp_path / "b", "cohorts": tmp_path / "c"}
    settings = DataSetsSettings.build("default", roots=roots)
    cohorts_root = tmp_path / "c" / "Xray-Harmonization"
    for field, task in TASKS.items():
        assert getattr(settings, field) == cohorts_root / task, field
    assert settings.diagnosis_version == "v1.0.0"
    assert settings.diagnosis_seed == tuple(range(1, 11)) == settings.domain_detection_seed
    assert settings.domain_detection_config == cohorts_root / "domain-detection"
