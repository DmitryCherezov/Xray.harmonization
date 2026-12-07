"""Пакет конфига эксперимента: чтение и проверка без torch и без ``utils``.

Публичные имена: ``ConfigParser``, ``ConfigError``, ``ExperimentConfig``, ``RunConfig``.
"""

from .errors import ConfigError
from .experiment_config import ExperimentConfig, RunConfig
from .parser import ConfigParser

__all__ = ["ConfigError", "ConfigParser", "ExperimentConfig", "RunConfig"]
