"""Помощники структурных проверок: обязательные и лишние ключи, типы, условные параметры.

Все функции не бросают исключений, а пишут нарушения в ``Collector`` и
возвращают ``INVALID``, если значение прочитать нельзя. Так конфиг читается
целиком, и пользователь получает все нарушения сразу.

Функция разбора значения имеет вид ``parse(ck, value, place) -> значение | INVALID``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from .allowed_values import (
    EXPERIMENT_NAME_MAX_LENGTH,
    EXPERIMENT_NAME_PATTERN,
    EXTERNAL_MODEL_NAME_MAX_LENGTH,
    EXTERNAL_MODEL_NAME_PATTERN,
    SHORT_NAME_PATTERN,
    WINDOWS_RESERVED_NAMES,
)
from .errors import Collector, structural

Parse = Callable[[Collector, Any, str], Any]

S2 = structural(2)
S3 = structural(3)
S4 = structural(4)
S7 = structural(7)


class _Marker:
    def __init__(self, text: str) -> None:
        self._text = text

    def __repr__(self) -> str:
        return self._text


INVALID: Any = _Marker("<invalid>")
"""Значение не прочитано; нарушение уже записано."""

YAML_NULL: Any = _Marker("null")
"""Пустое значение YAML; нарушение уже записал загрузчик YAML."""

MISSING_MESSAGE = "пропущен параметр"


def join(place: str, key: object) -> str:
    return f"{place}.{key}" if place else str(key)


def index(place: str, i: int) -> str:
    return f"{place}[{i}]"


def describe(value: Any) -> str:
    """Короткое описание значения для сообщения об ошибке."""
    if value is YAML_NULL or value is None:
        return "пустое значение"
    if isinstance(value, bool):
        return f"логическое значение {str(value).lower()}"
    if isinstance(value, int):
        return f"целое число {value}"
    if isinstance(value, float):
        return f"число {value}"
    if isinstance(value, str):
        return f"строка '{value}'"
    if isinstance(value, list):
        return "список"
    if isinstance(value, dict):
        return "словарь"
    return type(value).__name__


def is_null(ck: Collector, value: Any, place: str, check: str = S2) -> bool:
    """Пустое значение: из YAML (уже записано) или ``None`` из словаря Python."""
    if value is YAML_NULL:
        return True
    if value is None:
        ck.add(place, f"{MISSING_MESSAGE}: пустое значение (null)", check)
        return True
    return False


def any_invalid(*values: Any) -> bool:
    return any(value is INVALID for value in values)


def fmt_choices(choices: Iterable[object]) -> str:
    return ", ".join(str(choice) for choice in choices)


# ---------------------------------------------------------------------------
# Разбор отдельных значений


def p_str(check: str = S3) -> Parse:
    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if not isinstance(value, str):
            ck.add(place, f"ожидалась строка, получено: {describe(value)}", check)
            return INVALID
        if not value.strip():
            ck.add(place, "строка не может быть пустой", check)
            return INVALID
        return value

    return parse


def p_choice(choices: Sequence[str], check: str = S3) -> Parse:
    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if not isinstance(value, str) or value not in choices:
            ck.add(
                place,
                f"недопустимое значение ({describe(value)}), допустимы: {fmt_choices(choices)}",
                check,
            )
            return INVALID
        return value

    return parse


def p_bool(check: str = S3) -> Parse:
    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if not isinstance(value, bool):
            ck.add(place, f"ожидалось true или false, получено: {describe(value)}", check)
            return INVALID
        return value

    return parse


def p_int(
    *,
    minimum: int | None = None,
    choices: Sequence[int] | None = None,
    check: str = S3,
) -> Parse:
    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if isinstance(value, bool) or not isinstance(value, int):
            ck.add(place, f"ожидалось целое число, получено: {describe(value)}", check)
            return INVALID
        if choices is not None and value not in choices:
            ck.add(place, f"недопустимое значение {value}, допустимы: {fmt_choices(choices)}", check)
            return INVALID
        if minimum is not None and value < minimum:
            ck.add(place, f"значение {value} должно быть не меньше {minimum}", check)
            return INVALID
        return value

    return parse


def p_float(
    *,
    gt: float | None = None,
    ge: float | None = None,
    lt: float | None = None,
    le: float | None = None,
    check: str = S3,
) -> Parse:
    """Число; целое тоже принимается и приводится к ``float``."""

    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            ck.add(place, f"ожидалось число, получено: {describe(value)}", check)
            return INVALID
        number = float(value)
        if not math.isfinite(number):
            ck.add(place, f"значение {value} недопустимо: должно быть конечным числом", check)
            return INVALID
        bounds = []
        if gt is not None and not number > gt:
            bounds.append(f"больше {gt}")
        if ge is not None and not number >= ge:
            bounds.append(f"не меньше {ge}")
        if lt is not None and not number < lt:
            bounds.append(f"меньше {lt}")
        if le is not None and not number <= le:
            bounds.append(f"не больше {le}")
        if bounds:
            ck.add(place, f"значение {value} вне допустимого диапазона: должно быть {', '.join(bounds)}", check)
            return INVALID
        return number

    return parse


def p_experiment_name(check: str = S3) -> Parse:
    """Правило имени эксперимента: ``[a-z0-9_]+``, не длиннее 64 символов,
    не зарезервированное имя Windows (имя становится папкой ``results/<name>/``)."""

    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if not isinstance(value, str):
            ck.add(place, f"имя эксперимента должно быть строкой, получено: {describe(value)}", check)
            return INVALID
        problems = []
        if not EXPERIMENT_NAME_PATTERN.fullmatch(value):
            problems.append("допустимы только строчные латинские буквы, цифры и _ ([a-z0-9_]+)")
        if len(value) > EXPERIMENT_NAME_MAX_LENGTH:
            problems.append(f"длина {len(value)} больше {EXPERIMENT_NAME_MAX_LENGTH} символов")
        if value in WINDOWS_RESERVED_NAMES:
            problems.append("имя зарезервировано Windows, папку с таким именем создать нельзя")
        if problems:
            ck.add(place, f"имя эксперимента '{value}' не проходит правило: {'; '.join(problems)}", check)
            return INVALID
        return value

    return parse


def p_external_model_name(check: str = S3) -> Parse:
    """Имя внешней модели — имя файла внутри папки весов, а не путь.

    Латинские буквы, цифры, ``_``, ``-``, ``.``; первый символ — буква или цифра,
    последний — не точка; не длиннее 64 символов; не зарезервированное имя Windows.
    """

    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if not isinstance(value, str):
            ck.add(place, f"имя внешней модели должно быть строкой, получено: {describe(value)}", check)
            return INVALID
        problems = []
        if not EXTERNAL_MODEL_NAME_PATTERN.fullmatch(value):
            problems.append(
                "допустимы латинские буквы, цифры, _, - и точка, первый символ — буква или цифра, "
                "последний — не точка; разделители путей и .. недопустимы"
            )
        if len(value) > EXTERNAL_MODEL_NAME_MAX_LENGTH:
            problems.append(f"длина {len(value)} больше {EXTERNAL_MODEL_NAME_MAX_LENGTH} символов")
        if value.split(".", 1)[0].lower() in WINDOWS_RESERVED_NAMES:
            problems.append("имя зарезервировано Windows, файл с таким именем создать нельзя")
        if problems:
            ck.add(place, f"имя внешней модели '{value}' не проходит правило: {'; '.join(problems)}", check)
            return INVALID
        return value

    return parse


def p_short_name_mapping(
    value_parse: Parse,
    *,
    nonempty: bool,
    empty_check: str = S7,
    check: str = S3,
) -> Parse:
    """Словарь «короткое имя → значение»: шаблон ``[A-Za-z0-9]+`` и ключи, различные без учёта регистра."""
    mapping = p_mapping(
        value_parse,
        nonempty=nonempty,
        key_check=lambda ck, key, place: check_short_name(ck, key, place, check),
        empty_check=empty_check,
        check=check,
    )

    def parse(ck: Collector, value: Any, place: str) -> Any:
        result = mapping(ck, value, place)
        if isinstance(value, dict) and not check_case_collisions(ck, value.keys(), place, check):
            return INVALID
        return result

    return parse


def check_short_name(ck: Collector, key: Any, place: str, check: str = S3) -> bool:
    """Короткое имя выборки или эксперимента: ``[A-Za-z0-9]+``."""
    if not isinstance(key, str) or not SHORT_NAME_PATTERN.fullmatch(key):
        ck.add(
            place,
            f"короткое имя {key!r} недопустимо: только латинские буквы и цифры ([A-Za-z0-9]+)",
            check,
        )
        return False
    return True


def check_case_collisions(ck: Collector, keys: Iterable[str], place: str, check: str = S3) -> bool:
    """Два коротких имени не могут отличаться только регистром."""
    by_lower: dict[str, list[str]] = {}
    for key in keys:
        if isinstance(key, str):
            by_lower.setdefault(key.lower(), []).append(key)
    ok = True
    for names in by_lower.values():
        if len(names) > 1:
            ck.add(place, f"короткие имена отличаются только регистром: {', '.join(names)}", check)
            ok = False
    return ok


def p_list(
    item: Parse,
    *,
    nonempty: bool = False,
    empty_check: str = S7,
    unique: bool = False,
    check: str = S3,
) -> Parse:
    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if not isinstance(value, list):
            ck.add(place, f"ожидался список, получено: {describe(value)}", check)
            return INVALID
        if nonempty and not value:
            ck.add(place, "список не может быть пустым", empty_check)
            return INVALID
        result = [item(ck, element, index(place, i)) for i, element in enumerate(value)]
        if any_invalid(*result):
            return INVALID
        if unique:
            seen: list[Any] = []
            repeated: list[Any] = []
            for element in result:
                if element in seen and element not in repeated:
                    repeated.append(element)
                seen.append(element)
            if repeated:
                ck.add(place, f"значения повторяются: {fmt_choices(repeated)}", check)
                return INVALID
        return result

    return parse


def p_str_list(choices: Sequence[str] | None = None, *, nonempty: bool, empty_check: str = S7) -> Parse:
    item = p_choice(choices) if choices is not None else p_str()
    return p_list(item, nonempty=nonempty, empty_check=empty_check, unique=True)


# ---------------------------------------------------------------------------
# Чтение секции-словаря


class Reader:
    """Читает словарь: обязательные, условные и лишние ключи."""

    def __init__(self, ck: Collector, data: dict, place: str) -> None:
        self.ck = ck
        self.data = data
        self.place = place
        self._known: set[str] = set()

    @classmethod
    def open(cls, ck: Collector, value: Any, place: str, check: str = S2) -> Reader | None:
        if is_null(ck, value, place, check):
            return None
        if not isinstance(value, dict):
            ck.add(place, f"ожидался словарь, получено: {describe(value)}", check)
            return None
        for key in value:
            if not isinstance(key, str):
                ck.add(join(place, key), f"ключ должен быть строкой, получено: {describe(key)}", check)
        return cls(ck, value, place)

    def at(self, key: str) -> str:
        return join(self.place, key)

    def has(self, key: str) -> bool:
        return key in self.data

    def raw(self, key: str) -> Any:
        return self.data.get(key)

    def mark(self, *keys: str) -> None:
        self._known.update(keys)

    def req(self, key: str, parse: Parse, check: str = S2) -> Any:
        """Обязательный параметр."""
        self._known.add(key)
        place = self.at(key)
        if key not in self.data:
            self.ck.add(place, MISSING_MESSAGE, check)
            return INVALID
        value = self.data[key]
        if is_null(self.ck, value, place, check):
            return INVALID
        return parse(self.ck, value, place)

    def cond(self, key: str, parse: Parse, needed: bool | None, rule: str, check: str = S4) -> Any:
        """Условный параметр: обязателен, когда ``needed``, и запрещён иначе.

        ``needed is None`` означает, что управляющий параметр сам не прочитан:
        требования не проверяются, значение не берётся.
        """
        self._known.add(key)
        place = self.at(key)
        present = key in self.data
        if needed is None:
            if present and not is_null(self.ck, self.data[key], place, check):
                parse(self.ck, self.data[key], place)
            return INVALID
        if needed and not present:
            self.ck.add(place, f"{MISSING_MESSAGE}: он обязателен {rule}", check)
            return INVALID
        if not needed and present:
            self.ck.add(place, f"параметр писать нельзя: он пишется только {rule}", check)
            return INVALID
        if not needed:
            return None
        value = self.data[key]
        if is_null(self.ck, value, place, check):
            return INVALID
        return parse(self.ck, value, place)

    def opt(self, key: str, parse: Parse) -> Any:
        """Необязательный параметр, наличие которого проверяет межблочная проверка."""
        self._known.add(key)
        if key not in self.data:
            return None
        value = self.data[key]
        if is_null(self.ck, value, self.at(key)):
            return INVALID
        return parse(self.ck, value, self.at(key))

    def finish(self, check: str = S2) -> None:
        """Лишние ключи."""
        for key in self.data:
            if isinstance(key, str) and key not in self._known:
                self.ck.add(self.at(key), "лишний ключ", check)


def p_mapping(
    value_parse: Parse,
    *,
    nonempty: bool,
    key_check: Callable[[Collector, Any, str], bool] | None = None,
    empty_check: str = S7,
    check: str = S3,
) -> Parse:
    """Словарь «строковый ключ → значение»."""

    def parse(ck: Collector, value: Any, place: str) -> Any:
        if is_null(ck, value, place):
            return INVALID
        if not isinstance(value, dict):
            ck.add(place, f"ожидался словарь, получено: {describe(value)}", check)
            return INVALID
        if nonempty and not value:
            ck.add(place, "словарь не может быть пустым", empty_check)
            return INVALID
        result: dict[str, Any] = {}
        ok = True
        for key, element in value.items():
            key_place = join(place, key)
            if not isinstance(key, str):
                ck.add(key_place, f"ключ должен быть строкой, получено: {describe(key)}", check)
                ok = False
                continue
            if key_check is not None and not key_check(ck, key, key_place):
                ok = False
            parsed = value_parse(ck, element, key_place)
            if parsed is INVALID:
                ok = False
            result[key] = parsed
        return result if ok else INVALID

    return parse
