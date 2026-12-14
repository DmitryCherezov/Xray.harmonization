# Выполнение эксперимента

Версия: 2026-12-14 (2026-12-14 заглушка обучения `png_pean_untrained`, правило 23; 2026-12-14 демография из файла при версии выборки, правило 24; 2026-12-04 копии выборки вместо производных выборок; 2026-12-07 правило 15, шаг отчёта в запуске, G-7; 2026-12-08 приняты правила 5, 6, 9, 11, 12, 13 и решены вопросы 2–6 и 9, добавлены правила 16–22; обсуждение: `work_notes/experiment_implementation_discussion.md`). Статус: дизайн, кода ещё нет.

Как `ExperimentManager` выполняет прочитанный конфиг: как внутри запуска выполняются пять шагов, как по имени блока выбирается реализация шага, чем шаги обмениваются и как выполняются выбранные шаги. Продолжение `config_parsing.md`: чтение конфига, разворачивание запусков, папка результатов, `status.yaml`, `provenance.yaml` и правила повторного запуска описаны там и здесь не повторяются. Рассуждения по экспериментам статьи 1 и общий список вопросов: `work_notes/experiment_config.md`.

Пометки: **[согласовано]** — решение принято; **[предложено]** — предложение, ждёт подтверждения; **[вопрос N]** — открытый вопрос, номер из раздела «Вопросы» в конце файла.

## Основные правила

1. **[согласовано]** У каждого типа блока свой абстрактный шаг: `DataStep`, `HarmonizationStep`, `TrainingStep`, `PerformanceStep`, `ReportStep`. Реализация варианта называется `<вариант><тип блока>Step` по тому же правилу, что классы конфига: `PngClassificationCohortDataStep`, `NoHarmonizationStep`, `PngPeanBinaryClassificationTrainingStep` (заглушка обучения: `PngPeanUntrainedTrainingStep`, правило 23), `LogitsPerformanceStep`, `PngBinaryClassificationReportStep`. Шаг создаётся из своего объекта параметров: `step_cls(config)`.
2. **[согласовано]** Реализации шагов регистрируются фабриками под тем же именем `block_name`, что и класс параметров: два реестра с общим ключом. Реестр параметров (`data_blocks` и т. д.) лежит в пакете конфига, реестр шагов (`data_steps` и т. д.) в пакете выполнения. Менеджер берёт `block_name` из объекта конфига, по нему находит класс шага, создаёт шаг и вызывает его `run`. Причина двух реестров: пакет конфига не импортирует torch, Lightning и PIL, поэтому конфиг читается и проверяется без GPU-окружения, и юнит-тесты конфига (`todo.md`, п. 11) тоже идут без него.
   - Цена: возможно имя, у которого есть класс параметров, но нет шага. Это ловят две проверки: `ExperimentManager` при создании проверяет, что для каждого блока из конфига в реестре шагов есть его имя; юнит-тест сверяет, что наборы имён в реестре параметров и в реестре шагов одинаковы.
   - То же правило работает для выборов внутри блоков: методы гармонизации (параметры) ↔ гармонизаторы (реализация), аугментации ↔ преобразования, разделы отчёта ↔ построители разделов, виды отчёта ↔ построители отчёта.
3. **[согласовано]** Шаги обмениваются через `RunContext`. Результаты шагов данных и гармонизации хранятся в памяти: эти шаги быстрые и выполняются всегда, когда выполняется любой следующий шаг. Результаты обучения, производительности и отчёта существуют только как файлы по путям из `ResolvedPaths`; следующий шаг читает файл, а не объект из памяти. Поэтому для продолжения запуска ничего восстанавливать не нужно: у готового шага файлы уже на месте. Эти файлы и есть промежуточные результаты.
4. **[согласовано]** Каждый шаг объявляет свои выходные файлы (`output_files(paths)`). По ним в `status.yaml` пишутся хеши и проверяется, готов ли шаг. У шагов данных и гармонизации список пуст.
5. **[согласовано 2026-12-08]** Шаг данных возвращает не DataLoader, а список снимков (манифест, `LoadedData`) одного запуска: по каждой выборке и каждой части список `ImageRecord`. Загрузчик строит тот шаг, которому он нужен, из выбранных записей: обучению нужно объединение `train_on` из нескольких выборок и частей, балансировка и аугментации; производительности нужны все выборки и все части без перемешивания; `fit` гармонизации нужен список снимков референса, а не батчи. Так и в `research_plan.md`: фабрика отдаёт манифест, загрузка изображений отдельным слоем.
6. **[согласовано 2026-12-08]** Перебор запусков остаётся у менеджера (`expand_runs`). Для работы в ноутбуке (просмотр данных, дообучение) у менеджера есть помощник `iter_data()`, который по каждому запуску выдаёт имя запуска и его `LoadedData`.
7. **[согласовано]** Гармонизатор является обёрткой с двумя методами: `fit(records)` оценивает параметры по снимкам референса, `apply(image)` применяет их к одному снимку. У `none` метод `fit` ничего не делает, а `apply` возвращает тот же снимок. У методов по одному изображению (эквализация, CLAHE) `fit` тоже пустой. Методы по популяции могут копить статистику потоком (например, суммировать гистограммы), поэтому большой референс не требует памяти. `fit` вызывается в каждом запуске: обучающая часть референса своя у каждого сида разбиения.
8. **[согласовано 2026-12-04]** Гармонизация изменяет выборку на месте: шаг гармонизации вызывает `fit` по данным из `fit_on` и закрепляет гармонизатор за каждой выборкой из `apply_to` (`LoadedData.set_harmonizer`). При чтении снимка такой выборки вызывается `apply` её гармонизатора. Исходные и гармонизированные снимки в одном эксперименте — это выборка и её копия (`B` и `Bqm`), объявленные в блоке данных. Особых случаев в шагах нет: обучение, производительность и отчёт работают с короткими именами выборок. Формат блока: `work_notes/config_summary.md`, блок гармонизации.
9. **[согласовано 2026-12-08]** Порядок обработки снимка при чтении: чтение файла → `apply` гармонизатора (только у гармонизированной выборки) → размножение каналов до `model.in_channels` → аугментация (только при обучении) → тензор → `input_normalization`. Гармонизация работает с одноканальным серым снимком, до размножения каналов.
10. **[согласовано]** Сид обучения: шаг обучения вызывает `seed_everything(training_seed, workers=True)` непосредственно перед созданием модели и загрузчиков. Сиды разбиения только выбирают папки `seed_<N>` выборок.
11. **[согласовано 2026-12-08]** Где строится отчёт, решает вид отчёта, а не менеджер: у реализации вида есть `scope`, `run` для `single_run` и `experiment` для `experiment` и любого отчёта по ссылке. В менеджере нет проверки `if type == ...`.
12. **[согласовано 2026-12-08]** `run(steps)` получает список шагов, которые нужно выполнить; без аргумента выполняются все блоки конфига. Выбор шагов делается сразу, в первой версии кода (решено 2026-12-08, этап 1, вопрос 1.2; раньше предлагалось отложить). Так обучение и проверку можно запускать отдельно, например в разных ноутбуках. Правила:
    - шаги данных и гармонизации добавляются сами, если выполняется хотя бы один следующий шаг;
    - шаг с файлами, который не запрошен, но нужен запрошенному (например, обучение для производительности), должен быть готов; иначе ошибка до начала первого запуска со списком запусков, где он не готов;
    - запрошенный шаг выполняется, если он не готов или если в этом же вызове заново выполнен шаг с файлами перед ним;
    - когда шаг выполняется, состояние всех следующих шагов в `status.yaml` сбрасывается: их файлы получены от прежнего результата;
    - принудительного пересчёта готового шага нет: для пересчёта удаляется папка запуска, как в правилах повторного запуска;
    - отчёт вида `experiment` строится, только если `report` есть в `steps` и все запуски готовы.
13. **[согласовано 2026-12-08]** `run()` возвращает сводку (`ExperimentSummary`): по каждому запуску состояние шагов и пути к его файлам. По ней в ноутбуке сразу открывается таблица выходов.
14. **[согласовано 2026-12-07]** Без умолчаний в коде шагов (H-6 в `work_notes/critical_issues.md`). Каждое значение, которое влияет на результат, шаг передаёт в функции и классы явно, из своего объекта параметров или из `ResolvedPaths`; умолчаниями аргументов функций и классов шаги не пользуются. Это продолжение принципа «нет умолчаний» конфига: иначе значение, которого нет в сохранённом конфиге, всё равно влияет на запуск. Если в конфиге параметра нет, а функции он нужен, это повод добавить параметр в конфиг, а не оставить умолчание.
15. **[согласовано 2026-12-07]** Шаг отчёта в запуске есть только у отчёта вида `single_run` (G-7 в `work_notes/critical_issues.md`). При `type: experiment` шага отчёта в запуске нет: его нет в списке шагов запуска и в `status.yaml` запуска, и запуск готов, когда готовы шаги данных, гармонизации, обучения и производительности. Отчёт `experiment` строит менеджер; своего `status.yaml` у него нет (правило 21). У отчёта по ссылке запусков нет вовсе. Правило согласуется с правилом 11: запуск включает шаг отчёта, только если `scope` вида отчёта равен `run`.

16. **[согласовано 2026-12-08, вопрос 2]** Сбой одного запуска не останавливает эксперимент: остальные запуски того же вызова выполняются; упавший помечается в `status.yaml` как `failed` с текстом ошибки; в конце `run()` выводится список упавших запусков. Сводный отчёт `experiment` не строится, пока готовы не все запуски. При повторном `run()` готовые запуски пропускаются, упавший продолжается с первого незаконченного шага (прерванное обучение — с начала). Общего файла состояния эксперимента нет: состояние берётся из `status.yaml` каждого запуска.
17. **[согласовано 2026-12-08]** Повреждённое состояние запуска (`status.yaml` не читается, нет обязательных полей, хеш выходного файла не совпадает с записанным) — ошибка с именем папки запуска; код ничего не удаляет и не перезаписывает, папку удаляет автор.
18. **[согласовано 2026-12-08, вопрос 3]** `MachineResources` (`accelerator`, `devices`, `num_workers`, `eval_batch_size`, `log_every_n_steps`) — отдельный объект вне конфига, записывается в `provenance.yaml`. Разрешено только `devices: 1` (при нескольких устройствах меняются эффективный батч и порядок данных), иначе ошибка. Результат не должен зависеть от `num_workers`: выбор снимков для `balance_classes` делается в `Sampler` основного процесса с `torch.Generator`, засеянным сидом обучения, а не через `random.choice` внутри воркеров; случайные аугментации (когда понадобятся) получают сид на снимок из (сид обучения, эпоха, индекс снимка).
19. **[согласовано 2026-12-08, вопрос 4]** Файл модели: полный чекпойнт Lightning (веса, состояние оптимизатора, гиперпараметры) лучшей эпохи по `stopping.monitor` (при `monitor: none` — последней). Во время обучения лучший чекпойнт лежит во временной папке запуска, по окончании обучения переносится в `model/`; временная папка удаляется. Номер лучшей эпохи и значение `monitor` записываются в `status.yaml`. Шаг производительности строит модель из конфига запуска и загружает `checkpoint["state_dict"]` (не `load_from_checkpoint`), чтобы изменения гиперпараметров в коде не мешали читать старые файлы. Кроме журнала TensorBoard шаг обучения пишет CSV показателей по эпохам (обучающая и проверочная части).
20. **[согласовано 2026-12-08, вопрос 5]** Детерминизм: `Trainer(deterministic=True)` (`torch.use_deterministic_algorithms(True)`, `cudnn.deterministic`). Если у модели есть операция без детерминированной реализации, для неё режим `"warn"`. Режим записывается в `provenance.yaml`.
21. **[согласовано 2026-12-08, вопрос 6]** Отчёт `experiment` строится заново при каждом `run()` с `report`; старые файлы отчёта заменяются (это производные файлы, таблицы выходов не трогаются); своего `status.yaml` нет. В отчёт записываются время построения и хеши таблиц выходов, по которым он построен. Кроме сводного отчёта, отчёт `experiment` пишет в свою папку PDF по каждому готовому запуску (паспорт запуска и общие метрики по его выходам); PDF по запускам строятся при каждом вызове для всех готовых запусков, сводный отчёт — только когда готовы все запуски. Шага отчёта в запуске по-прежнему нет (правило 15).
22. **[согласовано 2026-12-08]** Таблица выходов шага производительности — CSV (pandas), logit записывается с полной точностью (без округления при записи). Откуда отчёт берёт демографию — **решено 2026-12-14** (правило 24).

23. **[согласовано 2026-12-14]** Заглушка обучения — вариант блока обучения `png_pean_untrained` (шаг `PngPeanUntrainedTrainingStep`). Шаг вызывает `seed_everything(training_seed, workers=True)`, строит модель из `model` и сохраняет её начальные веса в `model/` в том же виде, что после обучения (правило 19), эпоха 0; пишет `patients_file` из `train_on` и `validate_on`; CSV показателей по эпохам не пишет; в `status.yaml` лучшая эпоха и `monitor` — `none`. Шаги производительности и отчёта работают без особых случаев. Назначение — проверить запись выходов и построение отчёта без затрат на обучение; паспорт и PDF помечаются «модель не обучалась». Отчёт должен выдерживать вырожденные выходы необученной модели (одинаковые logit, вырожденный порог, нулевая ширина интервалов): сообщение в отчёте, а не падение. Параметры варианта: `work_notes/config_summary.md`, блок обучения.

24. **[согласовано 2026-12-14]** Демография для отчёта берётся из файла демографии версии выборки, а не из базы. Файл `demographics.csv` (строка на пациента: `subject_id`, `gender`, `anchor_age`, `anchor_year`, `race_values` — все значения `admissions.race` через `;`, `n_admissions`) и справка `demographics.yaml` (sha256 базы и CSV, запросы, счётчики) создаются при подготовке выборки и лежат в `<папка данных>/<версия>/`; сертификат сида (`schema_version: "1.2"`) хранит только ссылку `storage.demographics`. Шаги данных, обучения и производительности демографию не читают; таблица выходов и `ImageRecord` не меняются. Менеджер записывает sha256 файла демографии каждой выборки запуска в `provenance.yaml` (`inputs.demographics`); хеш базы — справочно, если файл базы есть. Отчёт (`single_run`, `experiment`, по ссылке) присоединяет файл к выходам по `patient_id`; ошибка, если у пациента из выходов нет строки или если sha256 файла не совпадает с записанным в `provenance.yaml` запуска. Раса не сводится к категориям: пока нет таблицы сопоставления (`todo.md`, пункты 9, 10), `race` в `by` или в `where` (кроме `any`) — ошибка «сопоставление расы с категориями не задано». Паспорт печатает хеши файлов демографии. Подробно: `work_notes/config_summary.md`, «Сведения о пациенте для подгрупп»; задача — `todo.md`, пункт 21.

## Шаги: что читают и что создают

| Шаг | Читает | Создаёт | Где хранится |
|---|---|---|---|
| данные | `DataConfig`, `dataset_folders`, `dataset_seeds` | `LoadedData`: по каждой выборке и части список `ImageRecord`; хеши сертификатов | в памяти |
| гармонизация | `LoadedData`, `HarmonizationConfig` | гармонизаторы после `fit`, закреплённые за выборками из `apply_to`, в `LoadedData`; для `none` ничего | в памяти |
| обучение | `LoadedData`, `TrainingConfig`, `training_seed`, `weights_file` | `trained_model_file` (полный чекпойнт Lightning), `patients_file`, `logs_folder` (TensorBoard и CSV показателей по эпохам) | файлы |
| обучение, заглушка `png_pean_untrained` | `LoadedData`, `TrainingConfig`, `training_seed`, `weights_file` | `trained_model_file` (начальные веса, эпоха 0), `patients_file` | файлы |
| производительность | `LoadedData`, модель (`trained_model_file` или `model_file`), `patients_file` | `outputs_file`: строка на каждый снимок всех выборок блока данных (включая копии), по всем частям; у гармонизированных выборок по гармонизированным снимкам | файлы |
| отчёт `single_run` | `outputs_file`, `config.yaml`, `provenance.yaml`, `paths.yaml`, файлы демографии выборок (по ссылкам из сертификатов, правило 24) | файлы в `report_folder` | файлы |

Отчёт `experiment` и отчёт по ссылке не являются шагом запуска: их строит менеджер по `ReportPaths` (диаграмма 5 в `config_parsing.md`); отчёт `experiment` пишет и PDF по каждому готовому запуску (правило 21).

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
- `CsvImageDataset` при `balance_classes` берёт снимки через `random.choice` внутри воркеров. При `seed_everything(..., workers=True)` это повторяемо только при том же `num_workers`: воркеры сидируются по номеру. Выбор переносится в `Sampler` основного процесса (правило 18; `todo.md`, п. 18).
- `ModelCheckpoint`: лучший чекпойнт во временную папку запуска, затем перенос в `model/` (правило 19); добавить `CSVLogger`; `Trainer(deterministic=True)` (правило 20).

## Вопросы

Общий список вопросов по экспериментам и выполнению ведётся в `work_notes/experiment_config.md`, раздел «Вопросы». Здесь те, что касаются выполнения:

Вопросы 2–6 и 9 решены 2026-12-08 (обсуждение: `work_notes/experiment_implementation_discussion.md`):

- ~~**[вопрос 2]** Сбой одного запуска~~ — решено: продолжать остальные запуски (правило 16).
- ~~**[вопрос 3]** `MachineResources`~~ — решено: отдельный объект, `devices: 1`, результат не зависит от `num_workers` (правило 18).
- ~~**[вопрос 4]** Файл модели~~ — решено: полный чекпойнт Lightning лучшей эпохи (правило 19).
- ~~**[вопрос 5]** Детерминизм~~ — решено: включён, `"warn"` для моделей с недетерминированными операциями (правило 20).
- ~~**[вопрос 6]** Отчёт `experiment`~~ — решено: строится заново при каждом `run()` с `report`, плюс PDF по каждому готовому запуску (правило 21).
- ~~**[вопрос 9]** Правила 5, 6, 9, 11, 12, 13~~ — приняты (G-8), с уточнением к правилу 9 и первой версией правила 12 только для `run()` всех шагов.
