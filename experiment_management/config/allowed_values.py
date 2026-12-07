"""Допустимые значения параметров конфига (таблицы параметров из ``config_summary.md``).

Решения после дизайна:
- части выборки только ``training``, ``validation``, ``test`` (части ``all`` нет);
- раса разрешена в ``subgroups.by`` и в ``where``; категории ``White``, ``Black``, ``Asian``;
  в ``where`` ещё ``any`` (раса не проверяется); ``age_group`` в ``where`` не допускается.
"""

from __future__ import annotations

import re

EXPERIMENT_NAME_PATTERN = re.compile(r"[a-z0-9_]+")
EXPERIMENT_NAME_MAX_LENGTH = 64
SHORT_NAME_PATTERN = re.compile(r"[A-Za-z0-9]+")
# Имена, под которыми на Windows нельзя создать файл или папку (и с любым расширением).
WINDOWS_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)
# Имя внешней модели становится именем файла внутри папки весов: без разделителей
# путей, без ``..``, без точки в начале и в конце.
EXTERNAL_MODEL_NAME_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9_-])?")
EXTERNAL_MODEL_NAME_MAX_LENGTH = 64

# Блок данных
PNG_IMAGE_FORMATS = ("png",)
PARTS = ("training", "validation", "test")

# Блок обучения
WEIGHTS = ("scratch", "imagenet")
IN_CHANNELS = (1, 3)
AGGREGATIONS = ("gap", "topk")
NORMALIZATION_NAMES = ("none", "imagenet")
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)
OPTIMIZERS = ("adam", "sgd")
SCHEDULERS = ("reduce_on_plateau", "none")
MONITORS = ("val_loss", "val_auc", "none")
ROTATE90_ANGLES = (0, 90, 180, 270)
FLIP_DIRECTIONS = ("horizontal", "vertical")

# Блок производительности
MODEL_SOURCE_KINDS = ("experiment", "external")

# Блок отчёта
THRESHOLD_RULES = ("youden", "fixed")
METRICS = (
    "auc",
    "pr_auc",
    "sensitivity",
    "specificity",
    "balanced_accuracy",
    "accuracy",
    "ppv",
    "npv",
    "f1",
    "mcc",
    "youden_j",
)
OVERALL_PLOTS = ("roc", "pr_curve", "confusion_matrix", "logit_histogram")
SUBGROUP_PLOTS = ("forest",)
SUBGROUP_FEATURES = ("sex", "age_group", "race")
SEX_VALUES = ("F", "M")
# Категории расы (решено 2026-12-07). Сопоставление подробных значений из базы с этими
# категориями делает код чтения расы. Пациенты вне трёх категорий в подгруппы по расе
# и в условие с конкретной расой не попадают.
RACE_CATEGORIES = ("White", "Black", "Asian")
# ``any`` в ``where``: раса не проверяется, берутся все пациенты.
RACE_ANY = "any"
WHERE_VALUES: dict[str, tuple[str, ...]] = {"sex": SEX_VALUES, "race": RACE_CATEGORIES + (RACE_ANY,)}
CORRECTIONS = ("none", "holm", "bonferroni")
INTERVAL_SECTIONS = ("overall", "subgroups", "comparisons")
