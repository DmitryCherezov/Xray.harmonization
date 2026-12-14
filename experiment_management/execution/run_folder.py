"""Папка запуска, ``status.yaml`` и повреждённое состояние (правила 4, 16, 17).

Служебные файлы папки запуска пишутся один раз в начале запуска
(``config.yaml``, ``paths.yaml``, ``provenance.yaml``, ``code.diff``) и потом не
меняются; ``status.yaml`` обновляется после каждого шага. Код ничего не удаляет:
повреждённое состояние — ``CorruptedRunError`` с именем папки запуска.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from experiment_management.config import ResolvedPaths, RunConfig
from experiment_management.config.machine import (
    CODE_DIFF_FILE,
    CONFIG_FILE,
    PATHS_FILE,
    PROVENANCE_FILE,
    STATE_DONE,
    STATE_FAILED,
    STATE_RUNNING,
    STATUS_FILE,
)

STATES = (STATE_RUNNING, STATE_DONE, STATE_FAILED)


class CorruptedRunError(RuntimeError):
    """Состояние запуска повреждено; папку удаляет автор (правило 17)."""

    def __init__(self, folder: Path, reason: str) -> None:
        self.folder = folder
        self.reason = reason
        super().__init__(
            f"повреждённое состояние запуска {folder}: {reason}. Код ничего не удаляет и не перезаписывает: "
            "проверьте папку и удалите её сами, если результат не нужен"
        )


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_yaml_atomic(path: Path, data: Any) -> None:
    """Запись через временный файл: прерывание не оставляет половину файла."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    os.replace(tmp, path)


@dataclass
class StepStatus:
    state: str
    started: str
    finished: str | None
    error: str | None
    file_hashes: dict[str, str] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "started": self.started,
            "finished": self.finished,
            "error": self.error,
            "file_hashes": dict(self.file_hashes),
            "details": dict(self.details),
        }

    @classmethod
    def from_dict(cls, data: Any) -> StepStatus:
        if not isinstance(data, dict):
            raise ValueError("запись шага не словарь")
        missing = sorted({"state", "started", "finished", "error", "file_hashes", "details"} - set(data))
        if missing:
            raise ValueError(f"нет полей: {', '.join(missing)}")
        if data["state"] not in STATES:
            raise ValueError(f"неизвестное состояние {data['state']!r}")
        if not isinstance(data["file_hashes"], dict) or not isinstance(data["details"], dict):
            raise ValueError("file_hashes и details должны быть словарями")
        return cls(
            state=data["state"],
            started=data["started"],
            finished=data["finished"],
            error=data["error"],
            file_hashes={str(k): str(v) for k, v in data["file_hashes"].items()},
            details=dict(data["details"]),
        )


@dataclass
class RunStatus:
    """Состояние шагов одного запуска (``status.yaml``)."""

    steps: dict[str, StepStatus]

    def to_dict(self) -> dict[str, Any]:
        return {"steps": {name: step.to_dict() for name, step in self.steps.items()}}

    def state(self, step: str) -> str | None:
        status = self.steps.get(step)
        return None if status is None else status.state

    def is_done(self, step: str, files: dict[str, Path], folder: Path) -> bool:
        """Шаг готов: ``done`` и выходные файлы на месте с записанными хешами.

        ``done`` с пропавшим или изменённым файлом — повреждённое состояние (правило 17).
        """
        status = self.steps.get(step)
        if status is None or status.state != STATE_DONE:
            return False
        if set(status.file_hashes) != set(files):
            raise CorruptedRunError(
                folder,
                f"шаг {step}: в {STATUS_FILE} записаны хеши файлов {sorted(status.file_hashes)}, "
                f"шаг объявляет {sorted(files)}",
            )
        for name, path in files.items():
            if not path.is_file():
                raise CorruptedRunError(folder, f"шаг {step} отмечен done, но файла {name} нет: {path}")
            if file_sha256(path) != status.file_hashes[name]:
                raise CorruptedRunError(folder, f"шаг {step}: хеш файла {name} не совпадает с записанным ({path})")
        return True


class RunFolder:
    """Папка одного запуска."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def exists(self) -> bool:
        return self.path.exists()

    # --- начало запуска -------------------------------------------------

    def write_start(self, run: RunConfig, paths: ResolvedPaths, provenance: dict[str, Any], code_diff: str | None) -> None:
        if self.path.exists() and any(self.path.iterdir()):
            raise FileExistsError(f"папка запуска уже есть и не пуста: {self.path}")
        self.path.mkdir(parents=True, exist_ok=True)
        write_yaml_atomic(self.path / CONFIG_FILE, run.to_dict())
        write_yaml_atomic(self.path / PATHS_FILE, paths.to_dict())
        if code_diff:
            (self.path / CODE_DIFF_FILE).write_text(code_diff, encoding="utf-8")
        write_yaml_atomic(self.path / PROVENANCE_FILE, provenance)
        write_yaml_atomic(self.path / STATUS_FILE, RunStatus(steps={}).to_dict())

    # --- сравнение с текущим запуском -----------------------------------

    def read_yaml(self, name: str) -> Any:
        path = self.path / name
        if not path.is_file():
            raise CorruptedRunError(self.path, f"нет файла {name}")
        try:
            return yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, UnicodeError) as error:
            raise CorruptedRunError(self.path, f"{name} не читается: {error}") from None

    def same_config(self, run: RunConfig) -> bool:
        return self.read_yaml(CONFIG_FILE) == run.to_dict()

    def recorded_code(self) -> dict[str, Any]:
        provenance = self.read_yaml(PROVENANCE_FILE)
        if not isinstance(provenance, dict) or not isinstance(provenance.get("code"), dict):
            raise CorruptedRunError(self.path, f"в {PROVENANCE_FILE} нет раздела code")
        code = provenance["code"]
        if "identity" not in code:
            raise CorruptedRunError(self.path, f"в {PROVENANCE_FILE} нет code.identity")
        return code["identity"]

    # --- состояние шагов ------------------------------------------------

    def read_status(self) -> RunStatus:
        data = self.read_yaml(STATUS_FILE)
        if not isinstance(data, dict) or not isinstance(data.get("steps"), dict):
            raise CorruptedRunError(self.path, f"в {STATUS_FILE} нет словаря steps")
        steps = {}
        for name, item in data["steps"].items():
            try:
                steps[str(name)] = StepStatus.from_dict(item)
            except ValueError as error:
                raise CorruptedRunError(self.path, f"{STATUS_FILE}, шаг {name}: {error}") from None
        return RunStatus(steps=steps)

    def _write_status(self, status: RunStatus) -> None:
        write_yaml_atomic(self.path / STATUS_FILE, status.to_dict())

    def mark_running(self, step: str) -> None:
        status = self.read_status()
        status.steps[step] = StepStatus(state=STATE_RUNNING, started=now(), finished=None, error=None)
        self._write_status(status)

    def mark_done(self, step: str, files: dict[str, Path], details: dict[str, Any] | None) -> None:
        status = self.read_status()
        current = status.steps[step]
        missing = [str(path) for path in files.values() if not path.is_file()]
        if missing:
            raise FileNotFoundError(f"шаг {step} не создал объявленные файлы: {', '.join(missing)}")
        current.state = STATE_DONE
        current.finished = now()
        current.file_hashes = {name: file_sha256(path) for name, path in files.items()}
        current.details = dict(details or {})
        self._write_status(status)

    def mark_failed(self, step: str, error: str) -> None:
        status = self.read_status()
        current = status.steps.get(step) or StepStatus(state=STATE_FAILED, started=now(), finished=None, error=None)
        current.state = STATE_FAILED
        current.finished = now()
        current.error = error
        status.steps[step] = current
        self._write_status(status)

    def reset_after(self, step: str, order: list[str]) -> None:
        """Сброс состояния всех шагов после ``step``: их файлы получены от прежнего результата."""
        status = self.read_status()
        later = order[order.index(step) + 1:]
        for name in later:
            status.steps.pop(name, None)
        self._write_status(status)
