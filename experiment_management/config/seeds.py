"""Сиды разбиения по выборкам и сиды обучения (структурная проверка 1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .checks import (
    INVALID,
    Reader,
    check_case_collisions,
    check_short_name,
    describe,
    index,
    is_null,
    join,
)
from .errors import Collector, structural

S1 = structural(1)
S7 = structural(7)


@dataclass(frozen=True)
class SeedsConfig:
    """``dataset``: короткое имя выборки → список сидов разбиения (списки одной длины);
    ``training``: сиды обучения."""

    dataset: dict[str, list[int]]
    training: list[int]

    def to_dict(self) -> dict:
        return {
            "dataset": {name: list(seeds) for name, seeds in self.dataset.items()},
            "training": list(self.training),
        }


def _seed_list(ck: Collector, value: Any, place: str) -> Any:
    if is_null(ck, value, place, S1):
        return INVALID
    if not isinstance(value, list):
        ck.add(place, f"ожидался список сидов, получено: {describe(value)}", S1)
        return INVALID
    if not value:
        ck.add(place, "список сидов не может быть пустым", S7)
        return INVALID
    ok = True
    for i, seed in enumerate(value):
        if is_null(ck, seed, index(place, i), S1):
            ok = False
        elif isinstance(seed, bool) or not isinstance(seed, int):
            ck.add(index(place, i), f"сид должен быть целым числом, получено: {describe(seed)}", S1)
            ok = False
        elif seed < 0:
            ck.add(index(place, i), f"сид {seed} должен быть не меньше 0", S1)
            ok = False
    return list(value) if ok else INVALID


def read_seeds(ck: Collector, value: Any, place: str = "seeds") -> SeedsConfig | Any:
    """Разбирает секцию ``seeds``; нарушения пишет в ``ck``."""
    reader = Reader.open(ck, value, place, S1)
    if reader is None:
        return INVALID

    training = reader.req("training", _seed_list, S1)
    if training is not INVALID:
        repeated = sorted({seed for seed in training if training.count(seed) > 1})
        if repeated:
            ck.add(reader.at("training"), f"сиды обучения повторяются: {', '.join(map(str, repeated))}", S1)
            training = INVALID

    dataset = reader.req("dataset", lambda c, v, p: _read_dataset_seeds(c, v, p), S1)
    reader.finish(S1)
    if training is INVALID or dataset is INVALID:
        return INVALID
    return SeedsConfig(dataset=dataset, training=training)


def _read_dataset_seeds(ck: Collector, value: Any, place: str) -> Any:
    if not isinstance(value, dict):
        ck.add(place, f"ожидался словарь «короткое имя выборки → список сидов», получено: {describe(value)}", S1)
        return INVALID
    if not value:
        ck.add(place, "словарь сидов разбиения не может быть пустым", S7)
        return INVALID
    ok = True
    result: dict[str, list[int]] = {}
    for key, seeds in value.items():
        key_place = join(place, key)
        if not check_short_name(ck, key, key_place, S1):
            ok = False
        parsed = _seed_list(ck, seeds, key_place)
        if parsed is INVALID:
            ok = False
        elif isinstance(key, str):
            result[key] = parsed
    if not check_case_collisions(ck, value.keys(), place, S1):
        ok = False
    if not ok:
        return INVALID

    lengths = {name: len(seeds) for name, seeds in result.items()}
    if len(set(lengths.values())) > 1:
        described = ", ".join(f"{name}: {length}" for name, length in lengths.items())
        ck.add(place, f"списки сидов разной длины ({described}); запуск i берёт i-й сид каждой выборки", S1)
        return INVALID

    names = sorted(result)
    first_index: dict[tuple[int, ...], int] = {}
    for i in range(next(iter(lengths.values()))):
        combo = tuple(result[name][i] for name in names)
        if combo in first_index:
            pairs = ", ".join(f"{name}={seed}" for name, seed in zip(names, combo))
            ck.add(
                place,
                f"номера {first_index[combo]} и {i} (с нуля) дают одинаковый набор сидов ({pairs}): "
                f"два запуска с одинаковым набором сидов недопустимы",
                S1,
            )
            ok = False
        else:
            first_index[combo] = i
    return result if ok else INVALID
