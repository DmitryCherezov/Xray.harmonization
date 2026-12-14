"""Пакет конфига эксперимента: чтение и проверка без torch и без ``utils``.

Публичные имена: ``ConfigParser``, ``ConfigError``, ``ExperimentConfig``, ``RunConfig``,
``MachineFolders``, ``ResolvedPaths``, ``ReportPaths``, ``MachineCheckError``.
"""

from .errors import ConfigError
from .experiment_config import ExperimentConfig, RunConfig
from .machine import MachineFolders, ReportPaths, ResolvedPaths
from .machine_checks import MachineCheckError
from .parser import ConfigParser

__all__ = [
    "ConfigError",
    "ConfigParser",
    "ExperimentConfig",
    "MachineCheckError",
    "MachineFolders",
    "ReportPaths",
    "ResolvedPaths",
    "RunConfig",
]
