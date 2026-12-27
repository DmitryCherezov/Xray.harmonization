"""Paths of the project PDF reports: Code/reports/<topic>/<file name>.

Only reports made while the database is processed and the datasets are
prepared are stored here. Reports of experiments stay next to the
experiments in <results_root>/<experiment>/.
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path

from config.settings_project import ProjectPaths


class ReportTopic(Enum):
    """Topic of a report; the value is the folder name in Code/reports."""

    ACQUISITION_STATISTICS = "acquisition_statistics"  # acquisition parameters in the database
    DIAGNOSTIC_STATISTICS = "diagnostic_statistics"  # diagnoses in the database
    DEMOGRAPHICS = "demographics"  # sex and age of the dataset patients
    COHORTS = "cohorts"  # training / validation / test splits of the datasets


def report_path(
    topic: ReportTopic,
    file_name: str,
    reports_root: str | Path | None = None,
) -> Path:
    """
    Return the absolute path of a report; nothing is created on disk.

    reports_root is the folder with the topic folders. By default it is
    ProjectPaths.reports, so the path does not depend on the current
    working directory.
    """
    root = ProjectPaths.build().reports if reports_root is None else Path(reports_root)
    return root.resolve() / topic.value / file_name
