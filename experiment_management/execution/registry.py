"""Реестры реализаций: второй реестр каждой пары с общим ключом (правило 2).

Реестр параметров лежит в пакете конфига, реестр реализаций — здесь, под теми
же именами. ``PAIRED_REGISTRIES`` перечисляет пары; тест сверяет, что наборы
имён в каждой паре одинаковы.
"""

from __future__ import annotations

from experiment_management.config import registry as config_registry
from experiment_management.config.registry import NameRegistry

# Шаги, по одному реестру на блок.
data_steps = NameRegistry("шаг data")
harmonization_steps = NameRegistry("шаг harmonization")
training_steps = NameRegistry("шаг training")
performance_steps = NameRegistry("шаг performance")
report_steps = NameRegistry("шаг report")

STEP_REGISTRIES: dict[str, NameRegistry] = {
    "data": data_steps,
    "harmonization": harmonization_steps,
    "training": training_steps,
    "performance": performance_steps,
    "report": report_steps,
}

# Выборы внутри блоков.
harmonizers = NameRegistry("гармонизатор")
augmentation_transforms = NameRegistry("преобразование аугментации")
report_kinds = NameRegistry("построитель вида отчёта")
section_builders = NameRegistry("построитель раздела отчёта")

PAIRED_REGISTRIES: tuple[tuple[NameRegistry, NameRegistry], ...] = (
    (config_registry.data_blocks, data_steps),
    (config_registry.harmonization_blocks, harmonization_steps),
    (config_registry.training_blocks, training_steps),
    (config_registry.performance_blocks, performance_steps),
    (config_registry.report_blocks, report_steps),
    (config_registry.harmonization_methods, harmonizers),
    (config_registry.augmentations, augmentation_transforms),
    (config_registry.report_types, report_kinds),
    (config_registry.report_sections, section_builders),
)
