"""Пакет выполнения эксперимента: шаги, менеджер, папка запуска (``experiment_implementation.md``).

Импорт модулей шагов регистрирует реализации в реестрах шагов (правило 2).
"""

from . import data as _data  # noqa: F401  регистрирует шаг данных
from . import harmonization as _harmonization  # noqa: F401  регистрирует шаг гармонизации
from . import performance as _performance  # noqa: F401  регистрирует шаг производительности
from . import report as _report  # noqa: F401  регистрирует шаг и виды отчёта
from . import training as _training  # noqa: F401  регистрирует шаги обучения
from .base import MachineResources, RunContext
from .manager import ExecutionError, ExperimentManager, ExperimentSummary
from .run_folder import CorruptedRunError

__all__ = [
    "CorruptedRunError",
    "ExecutionError",
    "ExperimentManager",
    "ExperimentSummary",
    "MachineResources",
    "RunContext",
]
