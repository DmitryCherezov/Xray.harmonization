"""Папки PDF-отчётов по темам и создание этих папок функциями отчётов (todo 22)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from config.settings_project import ProjectPaths
from utils.database_reports import generate_aquisition_pdf_report, generate_disease_aquisition_pdf_report
from utils.report_paths import ReportTopic, report_path

CODE_ROOT = Path(__file__).resolve().parents[2]

FOLDERS = {
    ReportTopic.ACQUISITION_STATISTICS: "acquisition_statistics",
    ReportTopic.DIAGNOSTIC_STATISTICS: "diagnostic_statistics",
    ReportTopic.DEMOGRAPHICS: "demographics",
    ReportTopic.COHORTS: "cohorts",
}

ACQUISITION_TABLES = (
    "View counts",
    "Detector Types",
    "KVP by detector type - all views",
    "KVP by detector type - AP view",
    "KVP by detector type - PA view",
    "KVP by detector type - Lateral view",
    "KVP by detector type - LL view",
    "KVP by detector type - Missing view",
    "mAs Standard Deviation by Population",
)


def test_every_topic_has_a_folder():
    assert set(FOLDERS) == set(ReportTopic)
    assert ProjectPaths.build().reports == CODE_ROOT / "reports"


@pytest.mark.parametrize("topic", list(ReportTopic))
def test_path_of_topic(topic, tmp_path):
    assert report_path(topic, "x.pdf") == CODE_ROOT / "reports" / FOLDERS[topic] / "x.pdf"
    assert report_path(topic, "x.pdf", tmp_path) == tmp_path.resolve() / FOLDERS[topic] / "x.pdf"
    assert list(tmp_path.iterdir()) == []  # функция ничего не создаёт


def test_path_does_not_depend_on_current_folder(tmp_path, monkeypatch):
    before = report_path(ReportTopic.COHORTS, "x.pdf")
    monkeypatch.chdir(tmp_path)
    after = report_path(ReportTopic.COHORTS, "x.pdf")
    assert after == before and after.is_absolute()


def _write_acquisition(path: Path) -> None:
    table = pd.DataFrame({"name": ["a", "b"], "count": [1, 2]})
    generate_aquisition_pdf_report(path, {name: table for name in ACQUISITION_TABLES})


def _write_diagnostic(path: Path) -> None:
    populations = [
        "kvp=90, detector_type_code=direct, view_code=AP",
        "kvp=110, detector_type_code=direct, view_code=PA",
        "kvp=120, detector_type_code=scintillator, view_code=PA",
    ]
    summary = pd.DataFrame({"population": populations, "unique_patients": [1, 2, 3], "image_count": [4, 5, 6]})
    labels = pd.DataFrame([
        {"population": population, "disease": disease, "label_0_count": 1, "label_1_count": 2, "label_minus_1_count": 3}
        for population in populations for disease in ("atelectasis", "edema")
    ])
    generate_disease_aquisition_pdf_report(path, summary, labels)


@pytest.mark.parametrize("topic, write", [
    (ReportTopic.ACQUISITION_STATISTICS, _write_acquisition),
    (ReportTopic.DIAGNOSTIC_STATISTICS, _write_diagnostic),
])
def test_report_creates_its_folder_and_overwrites(topic, write, tmp_path):
    path = report_path(topic, "report.pdf", tmp_path / "reports")
    assert not path.parent.exists()
    write(path)
    assert path.read_bytes().startswith(b"%PDF")
    path.write_bytes(b"old")
    write(path)  # существующий файл, как и раньше, перезаписывается
    assert path.read_bytes().startswith(b"%PDF")
