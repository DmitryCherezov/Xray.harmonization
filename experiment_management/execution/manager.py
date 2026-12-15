"""``ExperimentManager``: перебор запусков, выбор шагов, выполнение, сводка (правила 2, 6, 12, 13, 16, 17).

Порядок ``run(steps)`` (диаграммы 2 и 3 ``experiment_implementation.md``):
1. проверить, что у каждого блока конфига есть шаг в реестре шагов;
2. развернуть запуски, склеить пути и выполнить проверки на машине для всех
   запусков (и для отчёта вне запуска) до начала первого;
3. по каждому запуску составить план (``new`` / ``skip`` / ``resume``) — все ошибки
   плана (другой конфиг, изменённый код, повреждённое состояние, нужный
   незапрошенный шаг не готов) выдаются до начала первого запуска;
4. выполнить запуски; сбой одного не останавливает остальные (правило 16);
5. построить отчёт вне запуска, если он запрошен и все запуски готовы;
6. вернуть ``ExperimentSummary``.
"""

from __future__ import annotations

import traceback
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from experiment_management.config import (
    ConfigError,
    ExperimentConfig,
    MachineFolders,
    ReportPaths,
    ResolvedPaths,
    RunConfig,
)
from experiment_management.config.errors import BLOCK_ORDER
from experiment_management.config.machine import STATE_DONE

from . import registry
from .base import MachineResources, RunContext, Step, TrainingStep
from .provenance import CODE_ROOT, CodeState, collect_provenance
from .run_folder import CorruptedRunError, RunFolder, RunStatus, file_sha256

IN_MEMORY_STEPS = ("data", "harmonization")


class ExecutionError(RuntimeError):
    """Ошибки до начала первого запуска; ``problems`` — по одной строке на нарушение."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        lines = [f"эксперимент не начат, ошибок: {len(self.problems)}"] + [f"  - {p}" for p in self.problems]
        super().__init__("\n".join(lines))


@dataclass(frozen=True)
class RunPlan:
    run_id: str
    decision: str  # new, skip, resume
    steps_to_run: list[str]
    step_order: list[str]


@dataclass
class ExperimentSummary:
    """Сводка ``run()``: состояние шагов и пути каждого запуска (правило 13)."""

    runs: dict[str, RunStatus | None]
    paths: dict[str, ResolvedPaths]
    decisions: dict[str, str]
    failed: dict[str, str]
    report_paths: ReportPaths | None
    report_built: bool
    report_message: str | None = None

    def finished_runs(self) -> list[str]:
        return [run_id for run_id, status in self.runs.items() if _all_done(status, self.step_names.get(run_id, []))]

    step_names: dict[str, list[str]] = field(default_factory=dict)


def _all_done(status: RunStatus | None, order: list[str]) -> bool:
    return status is not None and all(status.state(name) == STATE_DONE for name in order)


class RunExecutor:
    """Выполняет шаги одного запуска по плану (диаграмма 3)."""

    def execute(self, ctx: RunContext, steps: dict[str, Step], plan: RunPlan, folder: RunFolder) -> str | None:
        """``None`` — запуск прошёл; иначе текст ошибки (шаг отмечен ``failed``)."""
        for name in plan.step_order:
            if name not in plan.steps_to_run:
                continue
            step = steps[name]
            folder.mark_running(name)
            if name not in IN_MEMORY_STEPS:
                folder.reset_after(name, plan.step_order)
            try:
                details = step.run(ctx)
                folder.mark_done(name, step.output_files(ctx.paths), details)
            except Exception:  # noqa: BLE001  сбой шага: отмечается и не останавливает другие запуски
                text = traceback.format_exc()
                folder.mark_failed(name, text)
                return f"шаг {name}: {text.strip().splitlines()[-1]}"
        return None


class ExperimentManager:
    """Выполняет прочитанный конфиг на машине с папками ``machine`` и ресурсами ``resources``."""

    def __init__(self, config: ExperimentConfig, machine: MachineFolders, resources: MachineResources) -> None:
        self.config = config
        self.machine = machine
        self.resources = resources
        self._check_steps_registered()
        self._database_sha256: str | None = None

    # --- реестры --------------------------------------------------------

    def _check_steps_registered(self) -> None:
        problems = []
        for block in BLOCK_ORDER:
            config_block = getattr(self.config, block)
            if config_block is None:
                continue
            if config_block.block_name not in registry.STEP_REGISTRIES[block]:
                problems.append(
                    f"блок {block}: для варианта {config_block.block_name} нет шага в реестре шагов "
                    f"({', '.join(registry.STEP_REGISTRIES[block].available_names())})"
                )
        report = self.config.report
        if report is not None and report.report_type_name() not in registry.report_kinds:
            problems.append(f"блок report: для вида {report.report_type_name()} нет построителя отчёта")
        if problems:
            raise ExecutionError(problems)

    def _make_step(self, run: RunConfig, block: str) -> Step:
        config_block = getattr(run, block)
        step_cls = registry.STEP_REGISTRIES[block].get(config_block.block_name)
        return step_cls(config_block)

    @staticmethod
    def run_step_names(run: RunConfig) -> list[str]:
        """Шаги запуска по порядку; шаг отчёта — только у отчёта, который строится в запуске (правило 15)."""
        names = []
        for block in BLOCK_ORDER:
            config_block = getattr(run, block)
            if config_block is None:
                continue
            if block == "report" and (
                config_block.report_scope() != "run" or config_block.referenced_experiments() is not None
            ):
                continue
            names.append(block)
        return names

    # --- подготовка -----------------------------------------------------

    def _requested(self, steps: list[str] | None) -> set[str]:
        present = [block for block in BLOCK_ORDER if getattr(self.config, block) is not None]
        if steps is None:
            return set(present)
        unknown = sorted(set(steps) - set(present))
        if unknown:
            raise ExecutionError([f"шагов {', '.join(unknown)} нет в конфиге, есть: {', '.join(present)}"])
        return set(steps)

    def _prepare(self) -> tuple[list[RunConfig], dict[str, ResolvedPaths], list[str]]:
        runs = self.config.expand_runs()
        paths: dict[str, ResolvedPaths] = {}
        problems: list[str] = []
        for run in runs:
            run_paths = run.resolve_paths(self.machine)
            paths[run.run_id()] = run_paths
            try:
                run.check_on_machine(run_paths)
            except ConfigError as error:
                problems.append(str(error))
        return runs, paths, problems

    def _plan(self, run: RunConfig, paths: ResolvedPaths, requested: set[str], code: CodeState) -> RunPlan:
        order = self.run_step_names(run)
        steps = {name: self._make_step(run, name) for name in order}
        files = {name: steps[name].output_files(paths) for name in order}
        folder = RunFolder(paths.run_folder)
        exists = folder.exists()
        done = {name: False for name in order}
        if exists:
            if not folder.same_config(run):
                raise _PlanProblem(
                    f"запуск {run.run_id()}: папка {paths.run_folder} есть, а конфиг запуска отличается — "
                    "смените имя эксперимента"
                )
            status = folder.read_status()
            for name in order:
                if files[name]:
                    done[name] = status.is_done(name, files[name], folder.path)
        file_steps = [name for name in order if files[name]]
        to_run: list[str] = []
        missing: list[str] = []
        rerun = False
        for index, name in enumerate(file_steps):
            later_requested = any(other in requested for other in file_steps[index + 1:])
            if name in requested:
                if not done[name] or rerun:
                    to_run.append(name)
                    rerun = True
            elif later_requested and (not done[name] or rerun):
                missing.append(name)
        if missing:
            raise _PlanProblem(
                f"запуск {run.run_id()}: шаги {', '.join(missing)} не запрошены, но нужны запрошенным и не готовы"
            )
        if not to_run:
            return RunPlan(run.run_id(), "skip", [], order)
        to_run = [name for name in order if name in IN_MEMORY_STEPS] + to_run
        decision = "resume" if exists else "new"
        if decision == "resume" and folder.recorded_code() != code.identity():
            raise _PlanProblem(
                f"запуск {run.run_id()}: код изменился с начала запуска — удалите папку запуска "
                f"{paths.run_folder} или смените имя эксперимента"
            )
        return RunPlan(run.run_id(), decision, to_run, order)

    def _database_hash(self, paths: ResolvedPaths) -> str | None:
        """Справочный хеш базы (эксперимент её не читает, todo 21): ``None``, если файла базы нет."""
        if paths.database_file is None or not paths.database_file.is_file():
            return None
        if self._database_sha256 is None:
            self._database_sha256 = file_sha256(paths.database_file)
        return self._database_sha256

    def _determinism(self, run: RunConfig) -> bool | str | None:
        if run.training is None:
            return None
        step = self._make_step(run, "training")
        return step.determinism() if isinstance(step, TrainingStep) else None

    # --- выполнение -----------------------------------------------------

    def run(self, steps: list[str] | None = None) -> ExperimentSummary:
        """Выполняет шаги ``steps`` (``None`` — все блоки конфига) во всех запусках."""
        requested = self._requested(steps)
        runs, paths, problems = self._prepare()
        report_paths = self.config.resolve_report_paths(self.machine)
        if report_paths is not None and "report" in requested:
            try:
                self.config.check_report_on_machine(report_paths)
            except ConfigError as error:
                problems.append(str(error))
        if problems:
            raise ExecutionError(problems)

        code = CodeState.collect(CODE_ROOT)
        plans: dict[str, RunPlan] = {}
        for run in runs:
            try:
                plans[run.run_id()] = self._plan(run, paths[run.run_id()], requested, code)
            except (_PlanProblem, CorruptedRunError) as error:
                problems.append(str(error))
        if problems:
            raise ExecutionError(problems)

        failed: dict[str, str] = {}
        for run in runs:
            plan = plans[run.run_id()]
            if plan.decision == "skip":
                continue
            run_paths = paths[run.run_id()]
            folder = RunFolder(run_paths.run_folder)
            try:
                if plan.decision == "new":
                    provenance = collect_provenance(
                        code=code,
                        machine=self.machine,
                        resources=self.resources,
                        paths=run_paths,
                        database_sha256=self._database_hash(run_paths),
                        determinism=self._determinism(run),
                    )
                    folder.write_start(run, run_paths, provenance, code.diff or None)
                steps_by_name = {name: self._make_step(run, name) for name in plan.step_order}
                ctx = RunContext(run=run, paths=run_paths, resources=self.resources)
                error = RunExecutor().execute(ctx, steps_by_name, plan, folder)
            except Exception:  # noqa: BLE001  сбой вне шага тоже не останавливает другие запуски
                error = traceback.format_exc().strip().splitlines()[-1]
            if error is not None:
                failed[run.run_id()] = error

        statuses: dict[str, RunStatus | None] = {}
        orders: dict[str, list[str]] = {}
        for run in runs:
            folder = RunFolder(paths[run.run_id()].run_folder)
            statuses[run.run_id()] = folder.read_status() if folder.exists() else None
            orders[run.run_id()] = plans[run.run_id()].step_order

        if failed:
            print("Упавшие запуски:")
            for run_id, error in failed.items():
                print(f"  {run_id}: {error}")

        summary = ExperimentSummary(
            runs=statuses,
            paths=paths,
            decisions={run_id: plan.decision for run_id, plan in plans.items()},
            failed=failed,
            report_paths=report_paths,
            report_built=False,
            step_names=orders,
        )
        if report_paths is not None and "report" in requested:
            self._build_experiment_report(report_paths, runs, summary)
        return summary

    def _build_experiment_report(self, report_paths: ReportPaths, runs: list[RunConfig], summary: ExperimentSummary) -> None:
        """Отчёт вне запуска: вид отчёта решает, что строить (правила 11, 21)."""
        kind_cls = registry.report_kinds.get(self.config.report.report_type_name())
        kind = kind_cls(self.config.report)
        finished = [run for run in runs if _all_done(summary.runs[run.run_id()], summary.step_names[run.run_id()])]
        message = kind.build_outside_run(
            config=self.config,
            report_paths=report_paths,
            finished=[(run, summary.paths[run.run_id()]) for run in finished],
            all_finished=len(finished) == len(runs),
        )
        summary.report_built = message is None
        summary.report_message = message

    # --- ноутбук --------------------------------------------------------

    def iter_data(self) -> Iterator[tuple[str, Any]]:
        """По каждому запуску имя запуска и его ``LoadedData`` (правило 6); ничего не пишет на диск."""
        for run in self.config.expand_runs():
            paths = run.resolve_paths(self.machine)
            run.check_on_machine(paths)
            ctx = RunContext(run=run, paths=paths, resources=self.resources)
            for name in IN_MEMORY_STEPS:
                if getattr(run, name) is not None:
                    self._make_step(run, name).run(ctx)
            yield run.run_id(), ctx.data


class _PlanProblem(Exception):
    pass


def run_folder_files(paths: ResolvedPaths) -> list[Path]:
    """Все файлы папки запуска (для сводки в ноутбуке)."""
    return sorted(path for path in paths.run_folder.rglob("*") if path.is_file())
