"""Блок отчёта: вариант ``png_binary_classification``, виды отчёта и разделы."""

from __future__ import annotations

from abc import ABC
from dataclasses import dataclass
from typing import Any, ClassVar

from ..allowed_values import (
    CORRECTIONS,
    INTERVAL_SECTIONS,
    METRICS,
    OVERALL_PLOTS,
    SUBGROUP_FEATURES,
    SUBGROUP_PLOTS,
    THRESHOLD_RULES,
    WHERE_VALUES,
)
from ..checks import (
    INVALID,
    S3,
    Reader,
    describe,
    fmt_choices,
    index,
    is_null,
    join,
    p_choice,
    p_experiment_name,
    p_float,
    p_int,
    p_list,
    p_mapping,
    p_short_name_mapping,
    p_str,
    p_str_list,
)
from ..errors import Collector, structural
from ..registry import UnknownNameError, report_blocks, report_sections, report_types
from .base import BlockContext, ReportConfig, build
from .data import p_parts
from .refs import GroupRef, TagRef

S5 = structural(5)
S6 = structural(6)
S7 = structural(7)
S8 = structural(8)

BY_REFERENCE_RULE = "в отчёте по ссылке (в конфиге нет блока data)"


# ---------------------------------------------------------------------------
# Виды отчёта


class ReportType:
    """Вид отчёта: допустимые тесты и размеры эффекта (структурная проверка 6).

    ``SCOPE`` — где строится отчёт (правило 11): ``run`` — шагом отчёта в каждом запуске,
    ``experiment`` — менеджером после запусков; по ссылке — всегда менеджером.
    """

    SCOPE: ClassVar[str] = ""
    TESTS: ClassVar[tuple[str, ...]] = ()
    AUC_ONLY_TESTS: ClassVar[tuple[str, ...]] = ()
    EFFECT_SIZES: ClassVar[tuple[str, ...]] = ()


@report_types.register("single_run")
class SingleRunReportType(ReportType):
    """Один запуск; тесты перевыборкой пациентов, для AUC ещё кластерный DeLong."""

    SCOPE = "run"
    TESTS = ("bootstrap_unpaired", "bootstrap_paired", "delong_unpaired", "delong_paired")
    AUC_ONLY_TESTS = ("delong_unpaired", "delong_paired")
    EFFECT_SIZES = ("none",)


@report_types.register("experiment")
class ExperimentReportType(ReportType):
    """Эксперимент целиком; сравнения парные по запускам."""

    SCOPE = "experiment"
    TESTS = ("wilcoxon", "paired_t")
    EFFECT_SIZES = ("none", "rank_biserial_paired")


@report_types.register("comparison")
class ComparisonReportType(ReportType):
    """Сравнение экспериментов (только по ссылке); сравнения непарные по запускам."""

    SCOPE = "experiment"
    TESTS = ("mann_whitney", "welch_t")
    EFFECT_SIZES = ("none", "cliffs_delta")


def _all_tests() -> tuple[str, ...]:
    names: list[str] = []
    for name in report_types.available_names():
        names += [test for test in report_types.get(name).TESTS if test not in names]
    return tuple(names)


def _all_effect_sizes() -> tuple[str, ...]:
    names: list[str] = []
    for name in report_types.available_names():
        names += [size for size in report_types.get(name).EFFECT_SIZES if size not in names]
    return tuple(names)


@dataclass(frozen=True)
class SectionContext:
    type_name: str | None
    report_type: type[ReportType] | None


# ---------------------------------------------------------------------------
# Группы, порог, интервалы


def _where(ck: Collector, value: Any, place: str) -> Any:
    if is_null(ck, value, place):
        return INVALID
    if not isinstance(value, dict):
        ck.add(place, f"ожидался словарь «признак → значение», получено: {describe(value)}", S3)
        return INVALID
    ok = True
    for key, item in value.items():
        key_place = join(place, key)
        if key == "age_group":
            ck.add(key_place, "age_group в where не допускается: возрастные группы задаются только в разделе subgroups", S3)
            ok = False
        elif key not in WHERE_VALUES:
            ck.add(key_place, f"недопустимый признак {key!r}, допустимы: {fmt_choices(WHERE_VALUES)}", S3)
            ok = False
        elif p_choice(WHERE_VALUES[key])(ck, item, key_place) is INVALID:
            ok = False
    return dict(value) if ok else INVALID


@dataclass(frozen=True)
class GroupConfig:
    """Группа выходов: выборка, части и условие по признакам; в отчёте по ссылке ещё эксперимент."""

    experiment: str | None
    data: str
    parts: list[str]
    where: dict[str, str]

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str, by_reference: bool) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        fields = build(
            {
                "experiment": reader.cond("experiment", p_str(), by_reference, BY_REFERENCE_RULE, S5),
                "data": reader.req("data", p_str()),
                "parts": reader.req("parts", p_parts),
                "where": reader.req("where", _where),
            }
        )
        reader.finish()
        return INVALID if fields is INVALID else cls(**fields)

    def to_dict(self) -> dict:
        result: dict[str, Any] = {}
        if self.experiment is not None:
            result["experiment"] = self.experiment
        result.update({"data": self.data, "parts": list(self.parts), "where": dict(self.where)})
        return result


@dataclass(frozen=True)
class ThresholdConfig:
    rule: str
    value: float | None
    chosen_on: str | dict[str, str] | None

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str, by_reference: bool) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        rule = reader.req("rule", p_choice(THRESHOLD_RULES))
        fixed = None if rule is INVALID else rule == "fixed"
        youden = None if rule is INVALID else rule == "youden"

        def chosen_on(c: Collector, item: Any, item_place: str) -> Any:
            if by_reference:
                if not isinstance(item, dict):
                    c.add(
                        item_place,
                        "в отчёте по ссылке chosen_on задаётся словарём "
                        f"«короткое имя эксперимента → тег группы validation», получено: {describe(item)}",
                        S5,
                    )
                    return INVALID
                return p_mapping(p_str(), nonempty=True, empty_check=S3)(c, item, item_place)
            if not isinstance(item, str):
                c.add(item_place, f"в отчёте по своим запускам chosen_on — один тег группы, получено: {describe(item)}", S5)
                return INVALID
            return p_str()(c, item, item_place)

        fields = build(
            {
                "rule": rule,
                "value": reader.cond("value", p_float(ge=0, le=1), fixed, "при threshold.rule: fixed"),
                "chosen_on": reader.cond("chosen_on", chosen_on, youden, "при threshold.rule: youden"),
            }
        )
        reader.finish()
        return INVALID if fields is INVALID else cls(**fields)

    def to_dict(self) -> dict:
        result: dict[str, Any] = {"rule": self.rule}
        if self.value is not None:
            result["value"] = self.value
        if self.chosen_on is not None:
            result["chosen_on"] = dict(self.chosen_on) if isinstance(self.chosen_on, dict) else self.chosen_on
        return result


@dataclass(frozen=True)
class CIConfig:
    n_resamples: int
    level: float

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        fields = build(
            {
                "n_resamples": reader.req("n_resamples", p_int(minimum=1)),
                "level": reader.req("level", p_float(gt=0, lt=1)),
            }
        )
        reader.finish()
        return INVALID if fields is INVALID else cls(**fields)

    def to_dict(self) -> dict:
        return {"n_resamples": self.n_resamples, "level": self.level}


# ---------------------------------------------------------------------------
# Разделы


@dataclass(frozen=True)
class Section(ABC):
    """Общий предок разделов; раздел выбирается по ``name`` в реестре разделов."""

    name: str

    @classmethod
    def _read_params(cls, ck: Collector, reader: Reader, context: SectionContext) -> Any:
        return {}

    def _params_to_dict(self) -> dict:
        return {}

    def to_dict(self) -> dict:
        return {"name": self.name, **self._params_to_dict()}

    def group_tag_refs(self, place: str) -> list[TagRef]:
        """Ссылки раздела на теги групп; ``place`` — путь к разделу."""
        return []


def _groups_tag_refs(groups: list[str], place: str) -> list[TagRef]:
    return [TagRef(f"{place}.groups[{j}]", tag) for j, tag in enumerate(groups)]


def _group_tags(ck: Collector, value: Any, place: str) -> Any:
    return p_str_list(nonempty=True, empty_check=S3)(ck, value, place)


_metrics = p_str_list(METRICS, nonempty=True)


@report_sections.register("passport")
@dataclass(frozen=True)
class PassportSection(Section):
    """Паспорт: параметров нет."""


@report_sections.register("overall")
@dataclass(frozen=True)
class OverallSection(Section):
    groups: list[str]
    metrics: list[str]
    plots: list[str]

    @classmethod
    def _read_params(cls, ck: Collector, reader: Reader, context: SectionContext) -> Any:
        return build(
            {
                "groups": reader.req("groups", _group_tags),
                "metrics": reader.req("metrics", _metrics),
                "plots": reader.req("plots", p_str_list(OVERALL_PLOTS, nonempty=False)),
            }
        )

    def _params_to_dict(self) -> dict:
        return {"groups": list(self.groups), "metrics": list(self.metrics), "plots": list(self.plots)}

    def group_tag_refs(self, place: str) -> list[TagRef]:
        return _groups_tag_refs(self.groups, place)


def _by(ck: Collector, value: Any, place: str) -> Any:
    grouping = p_list(p_choice(SUBGROUP_FEATURES), nonempty=True, empty_check=S3, unique=True)
    return p_list(grouping, nonempty=True, empty_check=S3, unique=True)(ck, value, place)


def _age_pair(ck: Collector, value: Any, place: str) -> Any:
    if is_null(ck, value, place):
        return INVALID
    if (
        not isinstance(value, list)
        or len(value) != 2
        or any(isinstance(item, bool) or not isinstance(item, int) for item in value)
    ):
        ck.add(place, f"возрастная группа должна быть парой из двух целых чисел [a, b], получено: {value!r}", S3)
        return INVALID
    low, high = value
    if not 0 <= low <= high:
        ck.add(place, f"в паре [{low}, {high}] должно быть 0 ≤ a ≤ b", S3)
        return INVALID
    return (low, high)


def _age_groups(ck: Collector, value: Any, place: str) -> Any:
    return p_list(_age_pair, nonempty=True, empty_check=S3, unique=True)(ck, value, place)


@report_sections.register("subgroups")
@dataclass(frozen=True)
class SubgroupsSection(Section):
    groups: list[str]
    by: list[list[str]]
    age_groups: list[tuple[int, int]] | None
    min_group_size: int
    metrics: list[str]
    plots: list[str]

    @classmethod
    def _read_params(cls, ck: Collector, reader: Reader, context: SectionContext) -> Any:
        by = reader.req("by", _by)
        needed = None if by is INVALID else any("age_group" in grouping for grouping in by)
        return build(
            {
                "groups": reader.req("groups", _group_tags),
                "by": by,
                "age_groups": reader.cond("age_groups", _age_groups, needed, "когда в by есть age_group"),
                "min_group_size": reader.req("min_group_size", p_int(minimum=1)),
                "metrics": reader.req("metrics", _metrics),
                "plots": reader.req("plots", p_str_list(SUBGROUP_PLOTS, nonempty=False)),
            }
        )

    def _params_to_dict(self) -> dict:
        result: dict[str, Any] = {"groups": list(self.groups), "by": [list(g) for g in self.by]}
        if self.age_groups is not None:
            result["age_groups"] = [list(pair) for pair in self.age_groups]
        result.update(
            {"min_group_size": self.min_group_size, "metrics": list(self.metrics), "plots": list(self.plots)}
        )
        return result

    def group_tag_refs(self, place: str) -> list[TagRef]:
        return _groups_tag_refs(self.groups, place)


@dataclass(frozen=True)
class ComparisonItem:
    a: str
    b: str
    metric: str
    test: str

    @classmethod
    def read(cls, ck: Collector, value: Any, place: str, context: SectionContext) -> Any:
        reader = Reader.open(ck, value, place)
        if reader is None:
            return INVALID
        a = reader.req("a", p_str())
        b = reader.req("b", p_str())
        metric = reader.req("metric", p_choice(METRICS))
        test = reader.req("test", p_str())
        reader.finish()
        if test is not INVALID:
            test = _check_test(ck, reader.at("test"), test, metric, context)
        if a is not INVALID and a == b:
            ck.add(place, f"группа {a} сравнивается сама с собой", S3)
            return INVALID
        fields = build({"a": a, "b": b, "metric": metric, "test": test})
        return INVALID if fields is INVALID else cls(**fields)

    def to_dict(self) -> dict:
        return {"a": self.a, "b": self.b, "metric": self.metric, "test": self.test}


def _check_test(ck: Collector, place: str, test: str, metric: Any, context: SectionContext) -> Any:
    report_type = context.report_type
    if report_type is None:
        if test not in _all_tests():
            ck.add(place, f"неизвестный тест {test}, есть: {fmt_choices(_all_tests())}", S3)
            return INVALID
        return test
    if test not in report_type.TESTS:
        ck.add(
            place,
            f"тест {test} недопустим в отчёте вида {context.type_name}, допустимы: {fmt_choices(report_type.TESTS)}",
            S6,
        )
        return INVALID
    if test in report_type.AUC_ONLY_TESTS and metric is not INVALID and metric != "auc":
        ck.add(place, f"тест {test} допустим только при metric: auc, указано {metric}", S6)
        return INVALID
    return test


@report_sections.register("comparisons")
@dataclass(frozen=True)
class ComparisonsSection(Section):
    correction: str
    effect_size: str
    items: list[ComparisonItem]

    @classmethod
    def _read_params(cls, ck: Collector, reader: Reader, context: SectionContext) -> Any:
        def effect_size(c: Collector, value: Any, place: str) -> Any:
            if context.report_type is None:
                return p_choice(_all_effect_sizes())(c, value, place)
            allowed = context.report_type.EFFECT_SIZES
            if not isinstance(value, str) or value not in allowed:
                c.add(
                    place,
                    f"размер эффекта {describe(value)} недопустим в отчёте вида {context.type_name}, "
                    f"допустимы: {fmt_choices(allowed)}",
                    S6,
                )
                return INVALID
            return value

        def item(c: Collector, value: Any, place: str) -> Any:
            return ComparisonItem.read(c, value, place, context)

        return build(
            {
                "correction": reader.req("correction", p_choice(CORRECTIONS)),
                "effect_size": reader.req("effect_size", effect_size),
                "items": reader.req("items", p_list(item, nonempty=True)),
            }
        )

    def _params_to_dict(self) -> dict:
        return {
            "correction": self.correction,
            "effect_size": self.effect_size,
            "items": [item.to_dict() for item in self.items],
        }

    def group_tag_refs(self, place: str) -> list[TagRef]:
        refs = []
        for j, item in enumerate(self.items):
            refs.append(TagRef(f"{place}.items[{j}].a", item.a))
            refs.append(TagRef(f"{place}.items[{j}].b", item.b))
        return refs


def read_section(ck: Collector, value: Any, place: str, context: SectionContext) -> Any:
    reader = Reader.open(ck, value, place)
    if reader is None:
        return INVALID
    name = reader.req("name", p_str())
    if name is INVALID:
        return INVALID
    try:
        cls = report_sections.get(name)
    except UnknownNameError as error:
        ck.add(reader.at("name"), str(error), S3)
        return INVALID
    params = cls._read_params(ck, reader, context)
    reader.finish()
    return INVALID if params is INVALID else cls(name=name, **params)


def _raw_section_names(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    return [item["name"] for item in value if isinstance(item, dict) and isinstance(item.get("name"), str)]


def _known_section_names(value: Any) -> list[str] | None:
    """Имена разделов, если каждый элемент — словарь с известным именем раздела; иначе ``None``.

    По этим именам решается, нужен ли ``ci``. При сломанном списке разделов
    нарушение уже записано в ``sections``, и ``ci`` не требуется и не запрещается.
    """
    if not isinstance(value, list):
        return None
    names = []
    for item in value:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or name not in report_sections:
            return None
        names.append(name)
    return names


def _sections(context: SectionContext):
    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if not isinstance(value, list):
            ck.add(place, f"ожидался список разделов, получено: {describe(value)}", S3)
            return INVALID
        if not value:
            ck.add(place, "список разделов не может быть пустым", S7)
            return INVALID
        result = [read_section(ck, item, index(place, i), context) for i, item in enumerate(value)]
        passports = (_raw_section_names(value) or []).count("passport")
        if passports != 1:
            ck.add(place, f"раздел passport должен быть ровно один раз, найдено: {passports}", S8)
            return INVALID
        return INVALID if any(item is INVALID for item in result) else result

    return parse


# ---------------------------------------------------------------------------
# Вариант блока

NAME = "png_binary_classification"


def _report_type(ck: Collector, value: Any, place: str) -> Any:
    name = p_str()(ck, value, place)
    if name is INVALID:
        return INVALID
    try:
        report_types.get(name)
    except UnknownNameError as error:
        ck.add(place, str(error), S3)
        return INVALID
    return name


@report_blocks.register(NAME)
@dataclass(frozen=True)
class PngBinaryClassificationReportConfig(ReportConfig):
    type: str
    experiments: dict[str, str] | None
    groups: dict[str, GroupConfig]
    threshold: ThresholdConfig
    ci: CIConfig | None
    sections: list[Section]

    NAME: ClassVar[str] = NAME

    @property
    def by_reference(self) -> bool:
        return self.experiments is not None

    @property
    def report_type(self) -> type[ReportType]:
        return report_types.get(self.type)

    @classmethod
    def _read_fields(cls, ck: Collector, reader: Reader, context: BlockContext) -> Any:
        by_reference = context.by_reference if context.by_reference is not None else reader.has("experiments")
        type_name = reader.req("type", _report_type)
        section_context = SectionContext(
            type_name=None if type_name is INVALID else type_name,
            report_type=None if type_name is INVALID else report_types.get(type_name),
        )

        def group(c: Collector, value: Any, place: str) -> Any:
            return GroupConfig.read(c, value, place, by_reference)

        def threshold(c: Collector, value: Any, place: str) -> Any:
            return ThresholdConfig.read(c, value, place, by_reference)

        experiments = p_short_name_mapping(p_experiment_name(), nonempty=False)
        names = _known_section_names(reader.raw("sections"))
        ci_needed = None if names is None else any(name in INTERVAL_SECTIONS for name in names)
        return build(
            {
                "type": type_name,
                "experiments": reader.cond("experiments", experiments, by_reference, BY_REFERENCE_RULE, S5),
                "groups": reader.req("groups", p_mapping(group, nonempty=False)),
                "threshold": reader.req("threshold", threshold),
                "ci": reader.cond(
                    "ci",
                    CIConfig.read,
                    ci_needed,
                    "когда в отчёте есть раздел overall, subgroups или comparisons",
                ),
                "sections": reader.req("sections", _sections(section_context)),
            }
        )

    # Методы для межблочных проверок

    def report_type_name(self) -> str:
        return self.type

    def report_scope(self) -> str:
        return self.report_type.SCOPE

    def referenced_experiments(self) -> dict[str, str] | None:
        return None if self.experiments is None else dict(self.experiments)

    def group_refs(self) -> dict[str, GroupRef]:
        return {
            tag: GroupRef(experiment=group.experiment, data=group.data, parts=tuple(group.parts))
            for tag, group in self.groups.items()
        }

    def group_tag_refs(self) -> list[TagRef]:
        refs: list[TagRef] = []
        for i, section in enumerate(self.sections):
            refs.extend(section.group_tag_refs(f"{self.BLOCK}.sections[{i}]"))
        return refs

    def threshold_rule(self) -> str:
        return self.threshold.rule

    def threshold_chosen_on(self) -> str | dict[str, str] | None:
        chosen = self.threshold.chosen_on
        return dict(chosen) if isinstance(chosen, dict) else chosen

    def _fields_to_dict(self) -> dict:
        result: dict[str, Any] = {"type": self.type}
        if self.experiments is not None:
            result["experiments"] = dict(self.experiments)
        result["groups"] = {tag: group.to_dict() for tag, group in self.groups.items()}
        result["threshold"] = self.threshold.to_dict()
        if self.ci is not None:
            result["ci"] = self.ci.to_dict()
        result["sections"] = [section.to_dict() for section in self.sections]
        return result
