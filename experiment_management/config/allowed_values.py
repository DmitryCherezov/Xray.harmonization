"""Допустимые значения параметров конфига (таблицы параметров из ``config_summary.md``).

Решения после дизайна:
- части выборки только ``training``, ``validation``, ``test`` (части ``all`` нет);
- раса разрешена в ``subgroups.by`` и в ``where``; ``age_group`` в ``where`` не допускается.
"""

from __future__ import annotations

import re

EXPERIMENT_NAME_PATTERN = re.compile(r"[a-z0-9_]+")
EXPERIMENT_NAME_MAX_LENGTH = 64
SHORT_NAME_PATTERN = re.compile(r"[A-Za-z0-9]+")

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
# Категории расы после укрупнения; сверяются с таблицей укрупнения в коде отчёта.
RACE_CATEGORIES = ("White", "Black", "Asian", "Hispanic", "Other", "Unknown")
WHERE_VALUES: dict[str, tuple[str, ...]] = {"sex": SEX_VALUES, "race": RACE_CATEGORIES}
CORRECTIONS = ("none", "holm", "bonferroni")
INTERVAL_SECTIONS = ("overall", "subgroups", "comparisons")
