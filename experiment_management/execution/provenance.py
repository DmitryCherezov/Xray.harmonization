"""Запись о происхождении запуска (``provenance.yaml``).

Состав (``config_summary.md``): когда и где; код — коммит git, ветка, пометка о
незакоммиченных правках, сами правки в ``code.diff``, список неотслеживаемых
файлов; окружение — версии Python, PyTorch, Lightning, видеокарта; ресурсы машины
и режим детерминизма; хеши входов — сертификаты выборок, файлы демографии выборок
(``inputs.demographics``, todo 21: отчёт сверяет с ними файл при построении), файл
весов, модель по ссылке, база данных (справочно, если файл базы есть; считается один
раз на эксперимент).

``code.identity`` — то, с чем сравнивается код при продолжении запуска:
коммит, хеш ``git diff HEAD`` и хеш содержимого неотслеживаемых файлов
(``git diff`` их не видит, а новый модуль кода — тоже код).
"""

from __future__ import annotations

import hashlib
import platform
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from experiment_management.config import ResolvedPaths
from experiment_management.config.machine import MachineFolders

from .base import MachineResources
from .run_folder import file_sha256, now

CODE_ROOT = Path(__file__).resolve().parents[2]


def _git(code_root: Path, *args: str) -> str:
    # safe.directory только для этого вызова и только для папки кода: на смонтированных
    # дисках git иначе отказывается читать репозиторий другого владельца.
    command = ["git", "-c", f"safe.directory={code_root}", "-C", str(code_root), *args]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)}: код {result.returncode}")
    return result.stdout


@dataclass(frozen=True)
class CodeState:
    """Состояние кода: коммит, ветка, правки, неотслеживаемые файлы."""

    commit: str | None
    branch: str | None
    diff: str
    untracked: tuple[str, ...]
    untracked_sha256: str
    error: str | None

    @classmethod
    def collect(cls, code_root: Path) -> CodeState:
        try:
            commit = _git(code_root, "rev-parse", "HEAD").strip()
            branch = _git(code_root, "rev-parse", "--abbrev-ref", "HEAD").strip()
            diff = _git(code_root, "diff", "HEAD", "--no-color", "--no-ext-diff")
            untracked = tuple(
                sorted(line for line in _git(code_root, "ls-files", "--others", "--exclude-standard").splitlines() if line)
            )
        except (RuntimeError, OSError) as error:
            # Без git код сравнивается по содержимому всех .py файлов папки кода.
            digest = hashlib.sha256()
            for path in sorted(code_root.rglob("*.py")):
                if any(part.startswith(".") for part in path.relative_to(code_root).parts):
                    continue
                digest.update(str(path.relative_to(code_root)).encode("utf-8"))
                digest.update(file_sha256(path).encode("ascii"))
            return cls(None, None, "", (), digest.hexdigest(), f"git недоступен: {error}")
        digest = hashlib.sha256()
        for name in untracked:
            path = code_root / name
            digest.update(name.encode("utf-8"))
            if path.is_file():
                digest.update(file_sha256(path).encode("ascii"))
        return cls(commit, branch, diff, untracked, digest.hexdigest(), None)

    def identity(self) -> dict[str, Any]:
        """Что должно совпасть, чтобы незаконченный запуск можно было продолжить."""
        return {
            "commit": self.commit,
            "diff_sha256": hashlib.sha256(self.diff.encode("utf-8")).hexdigest(),
            "untracked_sha256": self.untracked_sha256,
            "git_error": self.error,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "commit": self.commit,
            "branch": self.branch,
            "uncommitted_changes": bool(self.diff),
            "diff_file": "code.diff" if self.diff else None,
            "untracked_files": list(self.untracked),
            "identity": self.identity(),
        }


def environment() -> dict[str, Any]:
    import lightning
    import numpy
    import torch

    gpus = []
    if torch.cuda.is_available():
        gpus = [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "torch": str(torch.__version__),
        "lightning": str(lightning.__version__),
        "numpy": str(numpy.__version__),
        "cuda": None if torch.version.cuda is None else str(torch.version.cuda),
        "cudnn": torch.backends.cudnn.version() if torch.backends.cudnn.is_available() else None,
        "gpus": gpus,
    }


def demographics_hashes(paths: ResolvedPaths) -> dict[str, str | None]:
    """sha256 файла демографии каждой выборки запуска (по короткому имени); ``None`` — ссылки в сертификате нет."""
    from experiment_management.config.machine_checks import seed_demographics

    hashes: dict[str, str | None] = {}
    for name, folder in paths.dataset_folders.items():
        path = seed_demographics(folder, verify=False).path
        hashes[name] = file_sha256(path) if path is not None and path.is_file() else None
    return hashes


def input_hashes(paths: ResolvedPaths, database_sha256: str | None) -> dict[str, Any]:
    certificates = {
        name: file_sha256(folder / "config" / "certificate.yaml") for name, folder in paths.dataset_folders.items()
    }
    return {
        "certificates": certificates,
        "demographics": demographics_hashes(paths),
        "weights_file": None if paths.weights_file is None else file_sha256(paths.weights_file),
        "model_file": None if paths.model_file is None else file_sha256(paths.model_file),
        "database_file": database_sha256,
    }


def collect_provenance(
    *,
    code: CodeState,
    machine: MachineFolders,
    resources: MachineResources,
    paths: ResolvedPaths,
    database_sha256: str | None,
    determinism: bool | str | None,
) -> dict[str, Any]:
    return {
        "started": now(),
        "machine": {"host": socket.gethostname(), "folders": machine.to_dict()},
        "code": code.to_dict(),
        "environment": environment(),
        "resources": resources.to_dict(),
        "determinism": {"trainer_deterministic": determinism},
        "inputs": input_hashes(paths, database_sha256),
    }
