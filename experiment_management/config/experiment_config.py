"""Конфиг эксперимента, конфиг запуска и межблочные проверки 1–12."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .blocks.base import (
    DataConfig,
    HarmonizationConfig,
    PerformanceConfig,
    ReportConfig,
    TrainingConfig,
)
from .blocks.data import PngClassificationCohortDataConfig, selection_parts
from .blocks.performance import LogitsPerformanceConfig
from .blocks.report import (
    ComparisonsSection,
    OverallSection,
    PngBinaryClassificationReportConfig,
    SubgroupsSection,
)
from .blocks.training import PngPeanBinaryClassificationTrainingConfig
from .errors import BLOCK_ORDER, ConfigError, Violation, cross_block, structural
from .model_weights import ARCHITECTURE_WEIGHTS
from .seeds import SeedsConfig

_RUN_ID_MIN_DIGITS = 3


def _seed_text(seed: int) -> str:
    return str(seed).zfill(_RUN_ID_MIN_DIGITS)


def _blocks_to_dict(config: Any) -> dict:
    result: dict[str, Any] = {}
    for name in BLOCK_ORDER:
        block = getattr(config, name)
        if block is not None:
            result[name] = block.to_dict()
    return result


@dataclass(frozen=True)
class RunConfig:
    """Конфиг одного запуска (один набор сидов); сохраняется в папку запуска."""

    experiment_name: str
    description: str
    dataset_seeds: dict[str, int]
    training_seed: int
    data: DataConfig | None
    harmonization: HarmonizationConfig | None
    training: TrainingConfig | None
    performance: PerformanceConfig | None
    report: ReportConfig | None

    def run_id(self) -> str:
        """Имя папки запуска: ``dataset_<имя>-<сид>_…_training_<сид>``."""
        datasets = "_".join(f"{name}-{_seed_text(self.dataset_seeds[name])}" for name in sorted(self.dataset_seeds))
        return f"dataset_{datasets}_training_{_seed_text(self.training_seed)}"

    def to_dict(self) -> dict:
        """Сохраняемый конфиг запуска: только имена, один набор сидов.

        Это обычный конфиг эксперимента с одним запуском: ``ConfigParser`` читает его
        обратно, и ``expand_runs()`` даёт ровно этот запуск.
        """
        return {
            "name": self.experiment_name,
            "description": self.description,
            # Списки из одного сида: тот же формат, что у ``seeds`` конфига эксперимента,
            # чтобы сохранённый конфиг запуска читался ``ConfigParser`` обратно.
            "seeds": {
                "dataset": {name: [seed] for name, seed in self.dataset_seeds.items()},
                "training": [self.training_seed],
            },
            **_blocks_to_dict(self),
        }


@dataclass(frozen=True)
class ExperimentConfig:
    """Весь конфиг эксперимента."""

    name: str
    description: str
    seeds: SeedsConfig | None
    data: DataConfig | None
    harmonization: HarmonizationConfig | None
    training: TrainingConfig | None
    performance: PerformanceConfig | None
    report: ReportConfig | None

    def check_consistency(self) -> None:
        """Межблочные проверки; при нарушениях ``ConfigError`` со всеми ними."""
        violations = cross_block_violations(self)
        if violations:
            raise ConfigError(violations)

    def expand_runs(self) -> list[RunConfig]:
        """Запуски: номер в списках сидов разбиения × сид обучения (попарно по индексу).

        У отчёта по ссылке (``seeds`` нет) список пуст.
        """
        if self.seeds is None:
            return []
        names = sorted(self.seeds.dataset)
        lengths = {len(self.seeds.dataset[name]) for name in names}
        if len(lengths) != 1:
            raise ConfigError(
                [Violation("seeds.dataset", "списки сидов разной длины", structural(1))]
            )
        seen: dict[tuple[int, ...], int] = {}
        runs: list[RunConfig] = []
        for i in range(lengths.pop()):
            combo = tuple(self.seeds.dataset[name][i] for name in names)
            if combo in seen:
                raise ConfigError(
                    [
                        Violation(
                            "seeds.dataset",
                            f"номера {seen[combo]} и {i} (с нуля) дают одинаковый набор сидов: "
                            "два запуска с одинаковым набором сидов недопустимы",
                            structural(1),
                        )
                    ]
                )
            seen[combo] = i
            for training_seed in self.seeds.training:
                runs.append(
                    RunConfig(
                        experiment_name=self.name,
                        description=self.description,
                        dataset_seeds={name: self.seeds.dataset[name][i] for name in self.seeds.dataset},
                        training_seed=training_seed,
                        data=self.data,
                        harmonization=self.harmonization,
                        training=self.training,
                        performance=self.performance,
                        report=self.report,
                    )
                )
        return runs

    def to_dict(self) -> dict:
        result: dict[str, Any] = {"name": self.name, "description": self.description}
        if self.seeds is not None:
            result["seeds"] = self.seeds.to_dict()
        result.update(_blocks_to_dict(self))
        return result


# ---------------------------------------------------------------------------
# Межблочные проверки


class _Checks:
    def __init__(self, config: ExperimentConfig) -> None:
        self.c = config
        self.out: list[Violation] = []
        self.data = config.data if isinstance(config.data, PngClassificationCohortDataConfig) else None
        self.training = (
            config.training if isinstance(config.training, PngPeanBinaryClassificationTrainingConfig) else None
        )
        self.performance = (
            config.performance if isinstance(config.performance, LogitsPerformanceConfig) else None
        )
        self.report = (
            config.report if isinstance(config.report, PngBinaryClassificationReportConfig) else None
        )

    def add(self, number: int, place: str, message: str) -> None:
        self.out.append(Violation(place, message, cross_block(number)))

    def run(self) -> list[Violation]:
        for number in range(1, 13):
            getattr(self, f"check_{number}")()
        return self.out

    # 1
    def check_1(self) -> None:
        c = self.c
        if c.data is None:
            for name in ("harmonization", "training", "performance"):
                if getattr(c, name) is not None:
                    self.add(1, name, f"блок {name} требует блока data")
            if c.report is None:
                self.add(
                    1,
                    "",
                    "конфиг без блока data является отчётом по ссылке и должен содержать блок report",
                )
            return
        if c.report is not None and c.performance is None:
            self.add(1, "report", "отчёт по своим запускам требует блоков data и performance; блока performance нет")
        if self.report is not None and self.report.type == "comparison":
            self.add(1, "report.type", "вид comparison бывает только в отчёте по ссылке (без блока data)")

    # 2
    def check_2(self) -> None:
        if self.c.performance is None or self.performance is None:
            return
        has_training = self.c.training is not None
        has_model = self.performance.model is not None
        if has_training and has_model:
            self.add(
                2,
                "performance.model",
                "модель задана дважды: есть блок training и performance.model; оставьте один способ",
            )
        elif not has_training and not has_model:
            self.add(
                2,
                "performance",
                "модель не задана: нет блока training и нет performance.model",
            )

    # 3
    def check_3(self) -> None:
        if self.data is None:
            return
        known = set(self.data.datasets)
        available = ", ".join(sorted(known))

        def check(place: str, name: str) -> None:
            if name not in known:
                self.add(3, place, f"выборки {name} нет в data.datasets, есть: {available}")

        if self.training is not None:
            for key in ("train_on", "validate_on"):
                for i, selection in enumerate(getattr(self.training, key)):
                    check(f"training.{key}[{i}].data", selection.data)
        if self.report is not None and not self.report.by_reference:
            for tag, group in self.report.groups.items():
                check(f"report.groups.{tag}.data", group.data)
        # fit_on / apply_to: у варианта no_harmonization их нет (вариант с методами не реализован).

    # 4
    def check_4(self) -> None:
        t = self.training
        if t is None:
            return
        train = selection_parts(t.train_on)
        for i, selection in enumerate(t.validate_on):
            place = f"training.validate_on[{i}]"
            if selection.data not in train:
                self.add(
                    4,
                    f"{place}.data",
                    f"выборки {selection.data} нет в train_on: останавливать по выборке, "
                    "на которой модель не учится, нельзя",
                )
                continue
            overlap = sorted(set(selection.parts) & train[selection.data])
            if overlap:
                self.add(
                    4,
                    f"{place}.parts",
                    f"части {', '.join(overlap)} выборки {selection.data} есть и в train_on, и в validate_on",
                )
        if not t.validate_on and t.stopping.monitor != "none":
            self.add(
                4,
                "training.stopping.monitor",
                f"validate_on: [] (проверочных данных нет), поэтому stopping.monitor должен быть none, "
                f"указано {t.stopping.monitor}",
            )

    # 5
    def check_5(self) -> None:
        t = self.training
        if t is None:
            return
        allowed = ARCHITECTURE_WEIGHTS.get(t.model.name)
        if allowed is not None and t.model.weights not in allowed:
            self.add(
                5,
                "training.model.weights",
                f"для архитектуры {t.model.name} нет весов {t.model.weights}, есть: {', '.join(sorted(allowed))}",
            )

    # 6
    def check_6(self) -> None:
        r = self.report
        if r is None:
            return
        groups = r.groups

        def check_tag(place: str, tag: str) -> bool:
            if tag not in groups:
                self.add(6, place, f"группы {tag} нет в report.groups, есть: {', '.join(groups) or 'нет групп'}")
                return False
            return True

        for i, section in enumerate(r.sections):
            place = f"report.sections[{i}]"
            if isinstance(section, (OverallSection, SubgroupsSection)):
                for j, tag in enumerate(section.groups):
                    check_tag(f"{place}.groups[{j}]", tag)
            if isinstance(section, ComparisonsSection):
                for j, item in enumerate(section.items):
                    check_tag(f"{place}.items[{j}].a", item.a)
                    check_tag(f"{place}.items[{j}].b", item.b)

        chosen = r.threshold.chosen_on
        if isinstance(chosen, str):
            chosen_tags = {"": chosen}
        elif isinstance(chosen, dict):
            chosen_tags = chosen
        else:
            chosen_tags = {}
        for key, tag in chosen_tags.items():
            place = "report.threshold.chosen_on" + (f".{key}" if key else "")
            if check_tag(place, tag) and groups[tag].parts != ["validation"]:
                self.add(
                    6,
                    place,
                    f"группа {tag} для выбора порога должна содержать только часть validation, "
                    f"указано: {', '.join(groups[tag].parts)}",
                )

        if r.by_reference:
            experiments = r.experiments or {}
            for tag, group in groups.items():
                if group.experiment not in experiments:
                    self.add(
                        6,
                        f"report.groups.{tag}.experiment",
                        f"эксперимента {group.experiment} нет в report.experiments, есть: "
                        f"{', '.join(experiments) or 'нет'}",
                    )
            if isinstance(chosen, dict):
                missing = sorted(set(experiments) - set(chosen))
                extra = sorted(set(chosen) - set(experiments))
                if missing or extra:
                    parts = []
                    if missing:
                        parts.append(f"нет тега для {', '.join(missing)}")
                    if extra:
                        parts.append(f"лишние ключи {', '.join(extra)}")
                    self.add(
                        6,
                        "report.threshold.chosen_on",
                        "в chosen_on должен быть ровно один тег на каждый эксперимент из experiments: "
                        + "; ".join(parts),
                    )
                for key, tag in chosen.items():
                    group = groups.get(tag)
                    if group is not None and group.experiment != key:
                        self.add(
                            6,
                            f"report.threshold.chosen_on.{key}",
                            f"группа {tag} относится к эксперименту {group.experiment}, а не к {key}",
                        )

    # 7
    def check_7(self) -> None:
        r = self.report
        if r is None or not r.by_reference:
            return
        experiments = r.experiments or {}
        count = len(experiments)
        if r.type in ("single_run", "experiment") and count != 1:
            self.add(
                7,
                "report.experiments",
                f"в отчёте по ссылке вида {r.type} должен быть ровно один эксперимент, указано: {count}",
            )
        if r.type == "comparison" and count < 2:
            self.add(
                7,
                "report.experiments",
                f"в отчёте comparison должно быть два эксперимента или больше, указано: {count}",
            )
        by_name: dict[str, list[str]] = {}
        for key, name in experiments.items():
            by_name.setdefault(name, []).append(key)
        for name, keys in by_name.items():
            if len(keys) > 1:
                self.add(
                    7,
                    "report.experiments",
                    f"эксперимент {name} указан несколько раз ({', '.join(keys)}): "
                    "эксперименты в experiments должны быть разными",
                )
        for key, name in experiments.items():
            if name == self.c.name:
                self.add(
                    7,
                    f"report.experiments.{key}",
                    f"имя конфига {name} совпадает с экспериментом из experiments: "
                    "отчёт по ссылке не пишет в папку чужого эксперимента",
                )

    # 8
    def check_8(self) -> None:
        if self.data is None or self.c.seeds is None:
            return
        datasets = set(self.data.datasets)
        seeds = set(self.c.seeds.dataset)
        for name in sorted(datasets - seeds):
            self.add(8, "seeds.dataset", f"у выборки {name} из data.datasets нет списка сидов")
        for name in sorted(seeds - datasets):
            self.add(8, f"seeds.dataset.{name}", f"выборки {name} нет в data.datasets: лишний ключ")

    # 9
    def check_9(self) -> None:
        if self.data is None or self.c.seeds is None:
            return
        by_source: dict[tuple[str, str, str], list[str]] = {}
        for name, ref in self.data.datasets.items():
            by_source.setdefault((ref.dataset, ref.task, ref.dataset_version), []).append(name)
        for names in by_source.values():
            if len(names) < 2:
                continue
            with_seeds = [name for name in names if name in self.c.seeds.dataset]
            if len({tuple(self.c.seeds.dataset[name]) for name in with_seeds}) > 1:
                self.add(
                    9,
                    "seeds.dataset",
                    f"выборки {', '.join(with_seeds)} — копии одной выборки, их списки сидов должны "
                    "совпадать поэлементно",
                )

    # 10
    def check_10(self) -> None:
        # Гармонизация без цепочек (apply_to / fit_on): у варианта no_harmonization
        # этих полей нет; проверка появится вместе с вариантом с настоящими методами.
        return

    # 11
    def check_11(self) -> None:
        t, r = self.training, self.report
        if t is None or r is None or r.threshold.rule != "youden":
            return
        tag = r.threshold.chosen_on
        if not isinstance(tag, str) or tag not in r.groups:
            return
        group = r.groups[tag]
        train = selection_parts(t.train_on)
        place = "report.threshold.chosen_on"
        if group.data not in train:
            self.add(
                11,
                place,
                f"порог выбирается на выборке {group.data}, которой нет в train_on: "
                "порог выбирается на домене, на котором модель училась",
            )
            return
        overlap = sorted(set(group.parts) & train[group.data])
        if overlap:
            self.add(
                11,
                place,
                f"часть {', '.join(overlap)} выборки {group.data} входит в train_on: порог выбирался бы на данных обучения",
            )

    # 12
    def check_12(self) -> None:
        p, r = self.performance, self.report
        if p is None or r is None or p.model is None:
            return
        if p.model.kind == "external" and r.threshold.rule != "fixed":
            self.add(
                12,
                "report.threshold.rule",
                "модель внешняя (performance.model.kind: external): допустим только threshold.rule: fixed",
            )


def cross_block_violations(config: ExperimentConfig) -> list[Violation]:
    return _Checks(config).run()
