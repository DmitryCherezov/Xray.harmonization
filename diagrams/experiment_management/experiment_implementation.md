# Выполнение эксперимента

Версия: 2026-12-07 (2026-12-04 копии выборки вместо производных выборок; 2026-12-07 правило 15, шаг отчёта в запуске, G-7). Статус: дизайн, кода ещё нет.

Как `ExperimentManager` выполняет прочитанный конфиг: как внутри запуска выполняются пять шагов, как по имени блока выбирается реализация шага, чем шаги обмениваются и как выполняются выбранные шаги. Продолжение `config_parsing.md`: чтение конфига, разворачивание запусков, папка результатов, `status.yaml`, `provenance.yaml` и правила повторного запуска описаны там и здесь не повторяются. Рассуждения по экспериментам статьи 1 и общий список вопросов: `work_notes/experiment_config.md`.

Пометки: **[согласовано]** — решение принято; **[предложено]** — предложение, ждёт подтверждения; **[вопрос N]** — открытый вопрос, номер из раздела «Вопросы» в конце файла.

## Основные правила

1. **[согласовано]** У каждого типа блока свой абстрактный шаг: `DataStep`, `HarmonizationStep`, `TrainingStep`, `PerformanceStep`, `ReportStep`. Реализация варианта называется `<вариант><тип блока>Step` по тому же правилу, что классы конфига: `PngClassificationCohortDataStep`, `NoHarmonizationStep`, `PngPeanBinaryClassificationTrainingStep`, `LogitsPerformanceStep`, `PngBinaryClassificationReportStep`. Шаг создаётся из своего объекта параметров: `step_cls(config)`.
2. **[согласовано]** Реализации шагов регистрируются фабриками под тем же именем `block_name`, что и класс параметров: два реестра с общим ключом. Реестр параметров (`data_blocks` и т. д.) лежит в пакете конфига, реестр шагов (`data_steps` и т. д.) в пакете выполнения. Менеджер берёт `block_name` из объекта конфига, по нему находит класс шага, создаёт шаг и вызывает его `run`. Причина двух реестров: пакет конфига не импортирует torch, Lightning и PIL, поэтому конфиг читается и проверяется без GPU-окружения, и юнит-тесты конфига (`todo.md`, п. 11) тоже идут без него.
   - Цена: возможно имя, у которого есть класс параметров, но нет шага. Это ловят две проверки: `ExperimentManager` при создании проверяет, что для каждого блока из конфига в реестре шагов есть его имя; юнит-тест сверяет, что наборы имён в реестре параметров и в реестре шагов одинаковы.
   - То же правило работает для выборов внутри блоков: методы гармонизации (параметры) ↔ гармонизаторы (реализация), аугментации ↔ преобразования, разделы отчёта ↔ построители разделов, виды отчёта ↔ построители отчёта.
3. **[согласовано]** Шаги обмениваются через `RunContext`. Результаты шагов данных и гармонизации хранятся в памяти: эти шаги быстрые и выполняются всегда, когда выполняется любой следующий шаг. Результаты обучения, производительности и отчёта существуют только как файлы по путям из `ResolvedPaths`; следующий шаг читает файл, а не объект из памяти. Поэтому для продолжения запуска ничего восстанавливать не нужно: у готового шага файлы уже на месте. Эти файлы и есть промежуточные результаты.
4. **[согласовано]** Каждый шаг объявляет свои выходные файлы (`output_files(paths)`). По ним в `status.yaml` пишутся хеши и проверяется, готов ли шаг. У шагов данных и гармонизации список пуст.
5. **[предложено]** Шаг данных возвращает не DataLoader, а список снимков (манифест, `LoadedData`) одного запуска: по каждой выборке и каждой части список `ImageRecord`. Загрузчик строит тот шаг, которому он нужен, из выбранных записей: обучению нужно объединение `train_on` из нескольких выборок и частей, балансировка и аугментации; производительности нужны все выборки и все части без перемешивания; `fit` гармонизации нужен список снимков референса, а не батчи. Так и в `research_plan.md`: фабрика отдаёт манифест, загрузка изображений отдельным слоем.
6. **[предложено]** Перебор запусков остаётся у менеджера (`expand_runs`). Для работы в ноутбуке (просмотр данных, дообучение) у менеджера есть помощник `iter_data()`, который по каждому запуску выдаёт имя запуска и его `LoadedData`.
7. **[согласовано]** Гармонизатор является обёрткой с двумя методами: `fit(records)` оценивает параметры по снимкам референса, `apply(image)` применяет их к одному снимку. У `none` метод `fit` ничего не делает, а `apply` возвращает тот же снимок. У методов по одному изображению (эквализация, CLAHE) `fit` тоже пустой. Методы по популяции могут копить статистику потоком (например, суммировать гистограммы), поэтому большой референс не требует памяти. `fit` вызывается в каждом запуске: обучающая часть референса своя у каждого сида разбиения.
8. **[согласовано 2026-12-04]** Гармонизация изменяет выборку на месте: шаг гармонизации вызывает `fit` по данным из `fit_on` и закрепляет гармонизатор за каждой выборкой из `apply_to` (`LoadedData.set_harmonizer`). При чтении снимка такой выборки вызывается `apply` её гармонизатора. Исходные и гармонизированные снимки в одном эксперименте — это выборка и её копия (`B` и `Bqm`), объявленные в блоке данных. Особых случаев в шагах нет: обучение, производительность и отчёт работают с короткими именами выборок. Формат блока: `work_notes/config_summary.md`, блок гармонизации.
9. **[предложено]** Порядок обработки снимка при чтении: чтение файла (число каналов) → `apply` гармонизатора (только у гармонизированной выборки) → аугментация (только при обучении) → тензор → `input_normalization`.
10. **[согласовано]** Сид обучения: шаг обучения вызывает `seed_everything(training_seed, workers=True)` непосредственно перед созданием модели и загрузчиков. Сиды разбиения только выбирают папки `seed_<N>` выборок.
11. **[предложено]** Где строится отчёт, решает вид отчёта, а не менеджер: у реализации вида есть `scope`, `run` для `single_run` и `experiment` для `experiment` и любого отчёта по ссылке. В менеджере нет проверки `if type == ...`.
12. **[предложено]** `run(steps)` получает список шагов, которые нужно выполнить; без аргумента выполняются все блоки конфига. Так обучение и проверку можно запускать отдельно, например в разных ноутбуках. Правила:
    - шаги данных и гармонизации добавляются сами, если выполняется хотя бы один следующий шаг;
    - шаг с файлами, который не запрошен, но нужен запрошенному (например, обучение для производительности), должен быть готов; иначе ошибка до начала первого запуска со списком запусков, где он не готов;
    - запрошенный шаг выполняется, если он не готов или если в этом же вызове заново выполнен шаг с файлами перед ним;
    - когда шаг выполняется, состояние всех следующих шагов в `status.yaml` сбрасывается: их файлы получены от прежнего результата;
    - принудительного пересчёта готового шага нет: для пересчёта удаляется папка запуска, как в правилах повторного запуска;
    - отчёт вида `experiment` строится, только если `report` есть в `steps` и все запуски готовы.
13. **[предложено]** `run()` возвращает сводку (`ExperimentSummary`): по каждому запуску состояние шагов и пути к его файлам. По ней в ноутбуке сразу открывается таблица выходов.
14. **[согласовано 2026-12-07]** Без умолчаний в коде шагов (H-6 в `work_notes/critical_issues.md`). Каждое значение, которое влияет на результат, шаг передаёт в функции и классы явно, из своего объекта параметров или из `ResolvedPaths`; умолчаниями аргументов функций и классов шаги не пользуются. Это продолжение принципа «нет умолчаний» конфига: иначе значение, которого нет в сохранённом конфиге, всё равно влияет на запуск. Если в конфиге параметра нет, а функции он нужен, это повод добавить параметр в конфиг, а не оставить умолчание.
15. **[согласовано 2026-12-07]** Шаг отчёта в запуске есть только у отчёта вида `single_run` (G-7 в `work_notes/critical_issues.md`). При `type: experiment` шага отчёта в запуске нет: его нет в списке шагов запуска и в `status.yaml` запуска, и запуск готов, когда готовы шаги данных, гармонизации, обучения и производительности. Отчёт `experiment` строит менеджер после всех запусков; есть ли у него свой `status.yaml`, решает вопрос 6. У отчёта по ссылке запусков нет вовсе. Правило согласуется с правилом 11: запуск включает шаг отчёта, только если `scope` вида отчёта равен `run`.

## Шаги: что читают и что создают

| Шаг | Читает | Создаёт | Где хранится |
|---|---|---|---|
| данные | `DataConfig`, `dataset_folders`, `dataset_seeds` | `LoadedData`: по каждой выборке и части список `ImageRecord`; хеши сертификатов | в памяти |
| гармонизация | `LoadedData`, `HarmonizationConfig` | гармонизаторы после `fit`, закреплённые за выборками из `apply_to`, в `LoadedData`; для `none` ничего | в памяти |
| обучение | `LoadedData`, `TrainingConfig`, `training_seed`, `weights_file` | `trained_model_file`, `patients_file`, `logs_folder` | файлы |
| производительность | `LoadedData`, модель (`trained_model_file` или `model_file`), `patients_file` | `outputs_file`: строка на каждый снимок всех выборок блока данных (включая копии), по всем частям; у гармонизированных выборок по гармонизированным снимкам | файлы |
| отчёт `single_run` | `outputs_file`, `config.yaml`, `provenance.yaml`, `paths.yaml`, база данных | файлы в `report_folder` | файлы |

Отчёт `experiment` и отчёт по ссылке не являются шагом запуска: их строит менеджер после всех запусков по `ReportPaths` (диаграмма 5 в `config_parsing.md`).

Проверка на тесте своего домена и проверка на другом домене отдельного режима не требуют: это разные группы отчёта по одной таблице выходов (см. `work_notes/experiment_config.md`).

## Диаграмма 1. Классы выполнения

```mermaid
classDiagram
    direction TB

    class ExperimentManager {
        -config: ExperimentConfig
        -machine: MachineFolders
        -resources: MachineResources
        -step_registries: dict~str, NameRegistry~
        +run(steps: list~str~ | None) ExperimentSummary
        +iter_data() iterator~tuple~str, LoadedData~~
        -_check_steps_registered() None
        -_plan(run: RunConfig, folder: RunFolder, steps) RunPlan
        -_build_experiment_report(paths: ReportPaths) None
    }
    class MachineResources {
        +accelerator: str
        +devices: str
        +num_workers: int
        +eval_batch_size: int
        +log_every_n_steps: int
    }
    class RunFolder {
        +path: Path
        +exists() bool
        +write_start(run, paths, provenance) None
        +same_config(run: RunConfig) bool
        +same_code(provenance: Provenance) bool
        +read_status() RunStatus
        +mark(step: str, state: str, files: dict) None
        +reset_after(step: str) None
    }
    class RunStatus {
        +steps: dict~str, StepStatus~
        +is_done(step: Step, paths: ResolvedPaths) bool
    }
    class StepStatus {
        +state: str
        +started: datetime
        +finished: datetime | None
        +error: str | None
        +file_hashes: dict~str, str~
    }
    class Provenance {
        +collect(machine, resources, inputs, db_hash)$ Provenance
        +to_dict() dict
    }
    class RunPlan {
        +run_id: str
        +decision: str
        +steps_to_run: list~str~
    }
    class RunExecutor {
        +execute(ctx: RunContext, steps: list~Step~, plan: RunPlan) None
    }
    class RunContext {
        +run: RunConfig
        +paths: ResolvedPaths
        +resources: MachineResources
        +data: LoadedData | None
    }
    class Step {
        <<abstract>>
        +block: str
        +run(ctx: RunContext) None
        +output_files(paths: ResolvedPaths) dict~str, Path~
    }
    class DataStep {
        <<abstract>>
    }
    class HarmonizationStep {
        <<abstract>>
    }
    class TrainingStep {
        <<abstract>>
    }
    class PerformanceStep {
        <<abstract>>
    }
    class ReportStep {
        <<abstract>>
    }
    class LoadedData {
        +datasets: dict~str, DatasetParts~
        +select(selections: list~DataSelection~) list~ImageRecord~
        +set_harmonizer(name: str, harmonizer: Harmonizer) None
        +harmonizer_of(name: str) Harmonizer | None
    }
    class ImageRecord {
        +file: Path
        +patient_id: str
        +study_id: str
        +image_id: str
        +dataset: str
        +part: str
        +label: int
    }
    class Harmonizer {
        <<abstract>>
        +fit(records: list~ImageRecord~) None
        +apply(image) image
    }
    class NoneHarmonizer
    class ReportKind {
        <<abstract>>
        +scope: str
        +build(inputs, folder: Path) None
    }
    class ExperimentSummary {
        +runs: dict~str, RunStatus~
        +paths: dict~str, ResolvedPaths~
    }

    ExperimentManager --> MachineResources
    ExperimentManager ..> RunFolder : по одной на запуск
    ExperimentManager ..> RunPlan : решает, что выполнять
    ExperimentManager ..> RunExecutor : выполняет шаги
    ExperimentManager ..> Provenance : собирает в начале запуска
    ExperimentManager ..> ExperimentSummary : возвращает
    RunFolder *-- RunStatus
    RunStatus *-- "1..5" StepStatus
    RunExecutor ..> RunContext
    RunExecutor ..> "1..5" Step
    Step <|-- DataStep
    Step <|-- HarmonizationStep
    Step <|-- TrainingStep
    Step <|-- PerformanceStep
    Step <|-- ReportStep
    RunContext *-- "0..1" LoadedData
    LoadedData *-- "1..*" ImageRecord
    LoadedData o-- "0..*" Harmonizer : у гармонизированных выборок
    Harmonizer <|-- NoneHarmonizer
    ReportStep ..> ReportKind : по report.type

    note for ExperimentManager "класс шага выбирается по block_name<br/>в реестре шагов; класс параметров —<br/>по тому же имени в реестре конфига"
    note for MachineResources "на результат не влияет: в конфиг не входит,<br/>пишется в provenance.yaml (вопрос 3)"
```

Пояснения:
- Варианты шагов (`PngClassificationCohortDataStep` и т. д.) на диаграмме не показаны: каждый наследует свой абстрактный тип шага, как классы вариантов конфига наследуют тип блока.
- `RunContext` не хранит модель и таблицу выходов: они существуют только как файлы (правило 3).
- `RunPlan.decision`: `new`, `skip`, `resume` или ошибка; правила выбора — «Повторный запуск» в `config_parsing.md` и правило 12 здесь.

## Диаграмма 2. Последовательность: `run(steps)`

Раскрывает строку «выполнить шаги» диаграммы 5 из `config_parsing.md` и добавляет выбор шагов.

```mermaid
sequenceDiagram
    actor U as Ноутбук или скрипт
    participant M as ExperimentManager
    participant F as RunFolder
    participant X as RunExecutor

    U->>M: run(steps)
    M->>M: _check_steps_registered()
    Note over M: expand_runs, resolve_paths, check_on_machine<br/>и проверки отчёта вне запуска — как на диаграмме 5
    loop каждый RunConfig, до начала первого запуска
        M->>F: состояние папки запуска
        M->>M: _plan(run, folder, steps) → RunPlan
        Note over M: нужный, но не запрошенный шаг с файлами не готов → ошибка
    end
    loop каждый RunPlan
        alt decision = skip
            M->>M: пропустить запуск
        else new или resume
            opt new
                M->>F: write_start(config, paths, provenance)
            end
            M->>X: execute(ctx, шаги, plan)
            X-->>M: запуск готов или упал (вопрос 2)
        end
    end
    opt report в steps, отчёт вне запуска, все запуски готовы
        M->>M: _build_experiment_report(ReportPaths)
    end
    M-->>U: ExperimentSummary
```

## Диаграмма 3. Последовательность: выполнение шагов одного запуска

```mermaid
sequenceDiagram
    participant X as RunExecutor
    participant F as RunFolder
    participant S as Шаг (Step)
    participant C as RunContext

    loop каждый шаг из RunConfig по порядку
        alt шаг в plan.steps_to_run
            X->>F: mark(step, running)
            X->>F: reset_after(step)
            X->>S: run(ctx)
            S->>C: данные и гармонизаторы выборок (в памяти)<br/>либо файлы по ResolvedPaths
            alt успех
                X->>F: mark(step, done, хеши output_files)
            else исключение
                X->>F: mark(step, failed, текст ошибки)
                X-->>X: остановить запуск
            end
        else шаг не нужен или готов
            X->>X: пропустить
        end
    end
```

Шаги данных и гармонизации попадают в `steps_to_run`, если в план попал хотя бы один следующий шаг.

## Регистрация шага в коде (эскиз)

```python
# пакет выполнения
data_steps = NameRegistry("data step")

@data_steps.register("png_classification_cohort")
class PngClassificationCohortDataStep(DataStep):
    def __init__(self, config: PngClassificationCohortDataConfig) -> None:
        self.config = config

    def run(self, ctx: RunContext) -> None:
        ctx.data = ...  # LoadedData по dataset_folders и dataset_seeds

    def output_files(self, paths: ResolvedPaths) -> dict[str, Path]:
        return {}


harmonizers = NameRegistry("harmonizer")

@harmonizers.register("none")
class NoneHarmonizer(Harmonizer):
    def fit(self, records): pass
    def apply(self, image): return image
```

Менеджер: `step_cls = step_registries[block].get(config.block_name)`, затем `step_cls(config)`.

## Что придётся поменять в текущем коде

Сверено по `Code/utils/models/`:
- `ImageClassificationDataModule` принимает ровно три CSV одной выборки. По конфигу `train_on` и `validate_on` являются списками «выборка и части», `validate_on` может быть пустым. Нужен набор данных, который строится из списка `ImageRecord` и вызывает `apply` гармонизатора, закреплённого за выборкой, и вариант без проверочного загрузчика.
- `BinaryClassificationModule._shared_step` отбрасывает путь к снимку (`todo.md`, п. 7). Шагу производительности нужен свой проход (например, `predict_step`), который возвращает logit вместе с записью снимка.
- `ModelCheckpoint(dirpath="checkpoints")` пишет в текущую папку; нужно писать в `model/` папки запуска. `decision_threshold` в модуле остаётся только для журнала accuracy, в конфиг не выносится.
- `pean_resnet` скачивает веса через `torch.hub` (`todo.md`, п. 6).
- Умолчания, которыми шаги не должны пользоваться (правило 14): `CsvImageDataset(channels=3, …)` — число каналов передаётся из `model.in_channels`; `ModelCheckpoint(dirpath="checkpoints")` — см. выше.
- `CsvImageDataset` при `balance_classes` берёт снимки через `random.choice`; при `seed_everything(..., workers=True)` это повторяемо, менять не нужно.

## Вопросы

Общий список вопросов по экспериментам и выполнению ведётся в `work_notes/experiment_config.md`, раздел «Вопросы». Здесь те, что касаются выполнения:

- **[вопрос 2]** Сбой одного запуска: продолжать остальные запуски (предложено: продолжать; отчёт `experiment` не строить, пока не готовы все; в конце печатать список упавших) или останавливать весь эксперимент.
- **[вопрос 3]** `MachineResources` (`accelerator`, `devices`, `num_workers`, `eval_batch_size`, `log_every_n_steps`): отдельный объект рядом с `MachineFolders`, в конфиг не входит, пишется в `provenance.yaml`.
- **[вопрос 4]** Файл модели: предложено сохранять один файл, лучшую модель по `stopping.monitor`, а при `monitor: none` модель последней эпохи; промежуточные чекпойнты временные.
- **[вопрос 5]** Детерминизм: включать ли `torch.use_deterministic_algorithms(True)` и `cudnn.deterministic` (медленнее, но точнее повторяется); выбранный режим пишется в `provenance.yaml`.
- **[вопрос 6]** Отчёт `experiment`: предложено строить заново при каждом `run()` с `report` в `steps`; он дешёвый и считается по готовым выходам, отдельный `status.yaml` ему не нужен.
- **[вопрос 9]** Подтвердить правила 5, 6, 9, 11, 12 и 13 (манифест вместо DataLoader, `iter_data`, порядок обработки снимка, `scope` вида отчёта, `run(steps)`, сводка).
