# Чтение конфига эксперимента

Версия: 2026-12-07 (первая версия: 2026-11-09, переписано 2026-11-13; 2026-12-03 имя папки запуска; 2026-12-04 копии выборки вместо производных выборок, поиск модели по ссылке; 2026-12-07 решения группы 1 из `work_notes/critical_issues.md`: X-1, G-3 с вопросом 7, G-4, G-5, G-6, G-7; 2026-12-14 демография из файла при версии выборки: `ReportPaths.datasets_root`, проверка на машине 4, база только для справочного хеша). Статус: чтение, структурные и межблочные проверки и разворачивание запусков реализованы в `Code/experiment_management/config` (2026-12-07); склейка путей и проверки на машине пока не реализованы (дефект 2.12 в `comments.md`).

Как конфиг эксперимента читается, проверяется и превращается в объекты, с которыми работает `ExperimentManager`. Здесь только схема: пять диаграмм и пояснения к ним. Решения, их причины и таблицы допустимых значений записаны в `work_notes/config_summary.md`. Версия от 2026-11-14 учитывает обзоры от 13 и 14 ноября; разбор первых трёх кругов лежит в `work_notes/config_critics_response.md`. Версия от 2026-11-22 учитывает обзоры от 21 и 22 ноября. Версия от 2026-11-25: сиды разбиения у каждой выборки свои, производные выборки гармонизации, реализация шагов вынесена в `experiment_implementation.md`.

## Основные правила

1. В конфиге пять блоков: `data`, `harmonization`, `training`, `performance`, `report`. Любой блок может отсутствовать. Если блока нет, его шаг не выполняется.
2. У каждого блока есть имя (`block_name`). Имя блока (`block_name`) выбирает вариант блока: и набор параметров, и код, который эти параметры исполняет. По имени реестр блока выдаёт класс параметров, который читает и проверяет свою секцию. По тому же имени реестр шагов выдаёт реализацию шага: два реестра с общим ключом, см. `experiment_implementation.md`. Новый вариант добавляется под новым именем рядом со старым, старые конфиги продолжают читаться. Версий нет: 19.11 они заменены именами.
3. Внутри блока варианты тоже выбираются по имени: методы гармонизации, аугментации, виды отчёта, разделы отчёта. Все реестры одного класса `NameRegistry`: пять реестров блоков и четыре внутри блоков. Имя всегда выбирает и класс параметров, и реализацию.

Правила для имён блоков:
- имя после первого запуска не меняется и не переиспользуется: сохранённые конфиги запусков ссылаются на него;
- любое изменение формата блока оформляется новым именем рядом со старым, старые конфиги продолжают читаться;
- имя говорит, чем вариант отличается от других (например, `png_classification_cohort` и `dicom_classification_cohort`, а не `data_1` и `data_2`).
- **Расширение после заморозки (решено 2026-12-07).** Новое допустимое значение в старом варианте (новая архитектура, метрика, тест, признак условия) добавляется, только если ни один старый конфиг не меняет результат: старый конфиг читается и даёт тот же запуск и тот же отчёт, что до добавления. Значения, которые код перебирает автоматически, этому правилу не удовлетворяют: новая категория признака из `subgroups.by` (например, новая категория расы) изменила бы таблицы старых отчётов. Для них нужен новый вариант блока (новое `block_name`) или новое имя признака. Удалить или переименовать значение, изменить его смысл или сделать параметр обязательным можно только новым вариантом под новым именем; исправление ошибки кода допустимо всегда.

Первые варианты блоков (2026-12-14 добавлена заглушка обучения `training: png_pean_untrained`, класс `PngPeanUntrainedTrainingConfig`, описание в `work_notes/config_summary.md`, блок обучения): `data: png_classification_cohort`, `harmonization: no_harmonization`, `training: png_pean_binary_classification`, `performance: logits`, `report: png_binary_classification`. Их классы: `PngClassificationCohortDataConfig`, `NoHarmonizationConfig`, `PngPeanBinaryClassificationTrainingConfig`, `LogitsPerformanceConfig`, `PngBinaryClassificationReportConfig`.

Правило имён классов: класс варианта блока называется `<вариант><тип блока>Config` (`PngClassificationCohort` + `Data` + `Config`, `NoHarmonizationConfig`). Класс выбора внутри блока называется `<имя><вид>` без `Config`: `NoneHarmonizationMethod`, `Rotate90Augmentation`, `OverallSection`; их общий предок называется по виду: `Augmentation`, `Section`. Исключений нет. Вспомогательные классы параметров внутри блока (`ModelConfig`, `GroupConfig`, `ThresholdConfig` и т. п.) вариантами не являются и по имени не выбираются.
4. Умолчаний нет. Каждый параметр пишется явно, пропуск даёт ошибку. Лишние ключи отвергаются. Параметр, который к выбранному варианту не относится, писать нельзя. Файл конфига — в кодировке UTF-8; все числа конечны (`.inf` и `.nan` отвергаются).
5. «Выключено» пишется явно: словом `none` для обычных параметров, пустым списком `[]` для списков и пустым словарём `{}` для условий (`where: {}`). Слово `none` в YAML является обычной строкой. Пустое значение YAML (`null`, `~` или ничего после двоеточия) парсер отвергает как пропущенный параметр.
6. Конфиг хранит только имена, не зависящие от машины, и читается без локальных папок. Локальные папки (`MachineFolders`, четыре папки) задаёт пользователь, их получает `ExperimentManager` и передаёт в методы конфига `RunConfig.resolve_paths` и `ExperimentConfig.resolve_report_paths`. Код склейки путей находится в классах конфига. В сохраняемый конфиг запуска пишутся только имена; фактические пути сохраняются отдельной записью (`ResolvedPaths`), её печатает паспорт отчёта.
7. В конфиге сиды разбиения (свой список у каждой выборки блока данных, все списки одной длины) и список сидов обучения. `seeds` пишется тогда и только тогда, когда есть блок данных: у отчёта по ссылке запусков нет. Запуск номер *i* берёт *i*-й сид каждой выборки; запуски — все сочетания номера в списках и сида обучения. У каждого запуска свой сохранённый конфиг (`RunConfig`). Он пишется в формате конфига эксперимента со списками из одного сида (`seeds.dataset: {A: [3]}`, `seeds.training: [42]`) и читается `ConfigParser` обратно; `expand_runs()` прочитанного конфига даёт ровно этот запуск. Сиды — целые числа не меньше 0.
8. Проверки трёх видов: структурные, межблочные и проверки на машине. Проверка, которой нужен диск, выполняется только на машине.

## Диаграмма 1. Классы чтения конфига

```mermaid
classDiagram
    direction TB

    class ConfigParser {
        -block_registries: dict~str, NameRegistry~
        +parse(path: Path) ExperimentConfig
        -_read_yaml(path: Path) dict
        -_check_top_level(raw: dict) dict
        -_parse_block(name: str, section: dict) BlockConfig
    }

    class NameRegistry {
        +kind: str
        -_names: dict~str, type~
        +register(name: str) decorator
        +get(name: str) type
        +available_names() list~str~
    }

    class BlockConfig {
        <<abstract>>
        +block_name: str
        +from_dict(section: dict) BlockConfig$
        +to_dict() dict
    }

    class DataConfig {
        <<abstract>>
        +dataset_sources()* dict
    }
    class HarmonizationConfig {
        <<abstract>>
        +selections()* list~SelectionRef~
    }
    class TrainingConfig {
        <<abstract>>
        +train_selections()* list~SelectionRef~
        +validation_selections()* list~SelectionRef~
        +stopping_monitor()* tuple
        +architecture()* ArchitectureRef
    }
    class PerformanceConfig {
        <<abstract>>
        +model_ref()* ModelRef
    }
    class ReportConfig {
        <<abstract>>
        +report_type_name()* str
        +referenced_experiments()* dict
        +group_refs()* dict~str, GroupRef~
        +group_tag_refs()* list~TagRef~
        +threshold_rule()* str
        +threshold_chosen_on()* str
    }

    class PngClassificationCohortDataConfig
    class NoHarmonizationConfig
    class PngPeanBinaryClassificationTrainingConfig
    class PngPeanUntrainedTrainingConfig
    class LogitsPerformanceConfig
    class PngBinaryClassificationReportConfig

    class SeedsConfig {
        +dataset: dict~str, list~int~~
        +training: list~int~
    }

    class ExperimentConfig {
        +name: str
        +description: str
        +seeds: SeedsConfig | None
        +data: DataConfig | None
        +harmonization: HarmonizationConfig | None
        +training: TrainingConfig | None
        +performance: PerformanceConfig | None
        +report: ReportConfig | None
        +check_consistency() None
        +expand_runs() list~RunConfig~
        +resolve_report_paths(machine: MachineFolders) ReportPaths
        +check_report_on_machine(paths: ReportPaths) None
        +to_dict() dict
    }

    class RunConfig {
        +experiment_name: str
        +description: str
        +dataset_seeds: dict~str, int~
        +training_seed: int
        +data: DataConfig | None
        +harmonization: HarmonizationConfig | None
        +training: TrainingConfig | None
        +performance: PerformanceConfig | None
        +report: ReportConfig | None
        +run_id() str
        +resolve_paths(machine: MachineFolders) ResolvedPaths
        +check_on_machine(paths: ResolvedPaths) None
        +to_dict() dict
    }

    class MachineFolders {
        +datasets_root: Path
        +database_file: Path
        +pretrained_root: Path
        +results_root: Path
    }

    class ResolvedPaths {
        +run_folder: Path
        +dataset_folders: dict~str, Path~
        +database_file: Path | None
        +weights_file: Path | None
        +trained_model_file: Path | None
        +model_file: Path | None
        +patients_file: Path | None
        +outputs_file: Path | None
        +logs_folder: Path | None
        +report_folder: Path | None
        +to_dict() dict
    }

    class ReportPaths {
        +report_folder: Path
        +datasets_root: Path
        +database_file: Path
        +experiment_folders: dict~str, Path~
        +to_dict() dict
    }

    class ExperimentManager

    ConfigParser o-- "5" NameRegistry : реестры блоков, по одному на блок
    ConfigParser ..> ExperimentConfig : создаёт и проверяет
    NameRegistry ..> BlockConfig : хранит классы вариантов блоков
    BlockConfig <|-- DataConfig
    BlockConfig <|-- HarmonizationConfig
    BlockConfig <|-- TrainingConfig
    BlockConfig <|-- PerformanceConfig
    BlockConfig <|-- ReportConfig
    DataConfig <|-- PngClassificationCohortDataConfig
    HarmonizationConfig <|-- NoHarmonizationConfig
    TrainingConfig <|-- PngPeanBinaryClassificationTrainingConfig
    TrainingConfig <|-- PngPeanUntrainedTrainingConfig
    PerformanceConfig <|-- LogitsPerformanceConfig
    ReportConfig <|-- PngBinaryClassificationReportConfig
    NoHarmonizationConfig ..> "1" NameRegistry : методы гармонизации
    PngPeanBinaryClassificationTrainingConfig ..> "1" NameRegistry : аугментации
    PngBinaryClassificationReportConfig ..> "2" NameRegistry : виды отчёта, разделы отчёта
    ExperimentConfig *-- "0..1" SeedsConfig : только при блоке данных
    ExperimentConfig *-- "0..1" DataConfig
    ExperimentConfig *-- "0..1" HarmonizationConfig
    ExperimentConfig *-- "0..1" TrainingConfig
    ExperimentConfig *-- "0..1" PerformanceConfig
    ExperimentConfig *-- "0..1" ReportConfig
    ExperimentConfig ..> RunConfig : разворачивает по сидам
    RunConfig *-- "0..1" DataConfig
    RunConfig *-- "0..1" HarmonizationConfig
    RunConfig *-- "0..1" TrainingConfig
    RunConfig *-- "0..1" PerformanceConfig
    RunConfig *-- "0..1" ReportConfig
    RunConfig ..> MachineFolders : получает папки
    RunConfig ..> ResolvedPaths : склеивает и проверяет пути
    ExperimentConfig ..> MachineFolders : получает папки
    ExperimentConfig ..> ReportPaths : склеивает и проверяет пути отчёта
    ExperimentManager --> ExperimentConfig : получает
    ExperimentManager --> MachineFolders : получает и передаёт
    ExperimentManager ..> RunConfig : выполняет и сохраняет

    note for ExperimentManager "конструктор ExperimentManager(config, machine)<br/>на диаграмме не показан"
    note for NameRegistry "по имени выбирается и класс параметров,<br/>и реализация шага; реестр шагов показан<br/>в experiment_implementation.md"
    note for ExperimentConfig "name: [a-z0-9_]+, не длиннее 64 символов,<br/>не зарезервированное имя Windows;<br/>seeds пишется тогда и только тогда,<br/>когда есть блок данных"
```

Пояснения:
- Между `BlockConfig` и классами вариантов стоят пять абстрактных типов блоков. Поля `ExperimentConfig` и `RunConfig` привязаны к типу блока, а не к варианту, поэтому с появлением, например, `DicomClassificationCohortDataConfig` они не меняются.
- Абстрактные методы типов блоков (решено 2026-12-07, дефект 2.4 в `comments.md`): межблочные проверки читают блок только через них, а не через поля варианта. Новый вариант без этих методов не создаётся, поэтому проверки не пропускаются молча. Методы возвращают типы-ссылки из `blocks/refs.py` (`SelectionRef`, `GroupRef`, `TagRef`, `ModelRef`, `ArchitectureRef`); если проверка к варианту не относится, метод возвращает `[]` или `None` (на диаграмме возвращаемые типы упрощены: `… | None` не показано). `from_dict` в коде — метод класса.
- `RunConfig.resolve_paths`, `check_on_machine`, `ExperimentConfig.resolve_report_paths`, `check_report_on_machine` и `to_dict` у `ResolvedPaths` и `ReportPaths` нарисованы по дизайну; в коде их пока нет (2.12).
- Каждый блок может отсутствовать: тип поля `<тип блока> | None`, кратность связи «0..1». `seeds` тоже бывает не у каждого конфига: он пишется тогда и только тогда, когда есть блок данных (решено 2026-12-07, вопрос 7 и G-3), поэтому `ExperimentConfig.seeds: SeedsConfig | None` и связь «0..1». У отчёта по ссылке `seeds` нет и `expand_runs()` возвращает пустой список.
- Имя эксперимента (`name`) состоит из `[a-z0-9_]+` и не длиннее 64 символов (решено 2026-12-07, G-4): имя становится папкой, на Windows регистр в именах папок не различается, длина пути ограничена. Зарезервированные имена Windows (`con`, `prn`, `aux`, `nul`, `com1`…`com9`, `lpt1`…`lpt9`) недопустимы.
- Экземпляров `NameRegistry` девять, они независимы. Пять из них являются реестрами блоков, по одному на блок (связь с `ConfigParser`). Четыре работают внутри блоков: `NoHarmonizationConfig` обращается к одному (методы гармонизации), `PngPeanBinaryClassificationTrainingConfig` к одному (аугментации), `PngBinaryClassificationReportConfig` к двум (виды отчёта и разделы отчёта).
- `ExperimentManager` на диаграмме 1 показан только как получатель конфига и локальных папок. Порядок его вызовов показан на диаграмме 5. Его внутреннее устройство (как внутри запуска выполняются пять шагов) описано в `experiment_implementation.md`.
- Пути одного запуска собирает `RunConfig.resolve_paths` (объект `ResolvedPaths`), пути отчёта вне запуска собирает `ExperimentConfig.resolve_report_paths` (объект `ReportPaths`).

Локальные папки и папка результатов:

Локальные папки задаёт пользователь в ноутбуке перед запуском и передаёт в `ExperimentManager`. Решено 2026-12-08 (этап 1, вопрос 1.1 в `work_notes/experiment_implementation_discussion.md`): один способ задавать пути — `MachineFolders.build(profile, roots=ROOTS)` из того же словаря корней `ROOTS`, что и `DataSetsSettings.build`; `datasets_root` = корень `cohorts` + путь из нового ключа `default.yaml` (например, `COHORTS_ROOT: {root: cohorts, path: Xray-Harmonization}`), `database_file` = `DB_root` / `DB_name` из `default.yaml`, `results_root` = корень `results`, `pretrained_root` = корень `pretrained` (обязателен только при `weights: imagenet` и при внешней модели). `pretrained_root` — папка с весами нескольких свободных предобученных моделей; файл выбирается по имени модели (точное правило имени — при работе над todo 6). Папок четыре:

| Поле `MachineFolders` | Что лежит | Пример на текущей машине |
|---|---|---|
| `datasets_root` | подготовленные выборки; конкретная выборка находится внутри по имени, задаче, версии и сиду | `E:\004.cohorts\Xray-Harmonization` |
| `database_file` | файл базы данных; эксперимент его не читает (2026-12-14: пол, возраст и расу отчёт берёт из файла демографии выборки), хеш записывается справочно, если файл есть | `E:\003.DataBase\001.Xray-Harmonization\mimic-iv-v3.1.db` |
| `pretrained_root` | модели, сделанные не нашими запусками: начальные веса для обучения (например, ImageNet) и внешние обученные модели для проверки | пока нет |
| `results_root` | всё, что создают запуски и отчёты | пока нет |

Исходные данные (MIMIC-IV, MIMIC-CXR, JPG) эксперимент не читает: они нужны только подготовке выборок, их пути остаются в `config/default.yaml` и в `MachineFolders` не входят.

Структура папки результатов:

```
results/
  <эксперимент>/
    dataset_<имя>-<сид>_…_training_<сид>/   папка запуска, например dataset_A-003_B-007_training_042
      config.yaml          конфиг запуска (RunConfig)
      paths.yaml           фактические пути (ResolvedPaths)
      provenance.yaml      запись о происхождении запуска
      status.yaml          состояние запуска по шагам
      code.diff            незакоммиченные правки кода (только если они были)
      model/               обученная модель и список пациентов обучения
      outputs/             logits по каждому снимку
      logs/                журналы обучения (TensorBoard)
      report/              отчёт по запуску (single_run)
    report/                отчёт по эксперименту (experiment)
  <отчёт по ссылке>/
    report/                отчёт experiment или comparison по ссылке
    <запуск>/report/       отчёты single_run по ссылке, по одному на запуск
```

Имя папки запуска (решено 2026-12-03): `dataset_<короткое имя>-<сид>_…_training_<сид>`. В имя входят сиды разбиения всех выборок из `seeds.dataset`, короткие имена идут в порядке `sorted()` (по алфавиту), затем сид обучения. Пример: `dataset_A-003_B-007_training_042`; при одной выборке `dataset_main-003_training_042`. Копии выборки для гармонизации входят в имя как обычные выборки (`dataset_A-001_B-001_Bqm-001_training_042`). Сиды пишутся не менее чем тремя цифрами с ведущими нулями, без обрезки, то есть `str(seed).zfill(3)` (3 → `003`, 42 → `042`, 1234 → `1234`), чтобы папки сортировались по порядку. Формат имени после первого запуска не меняется: по имени папки менеджер узнаёт готовые запуски, эксперимент без обучения находит модель по ссылке, а отчёт по ссылке находит запуски других экспериментов. Отклонённый вариант: номер позиции в списках сидов (`split_003_training_042`): при перестановке или вставке в список тот же номер означает другие разбиения, и поиск модели в другом эксперименте становится хрупким. Имя строит `RunConfig.run_id()`.

Короткие имена выборок (ключи `data.datasets` и `seeds.dataset`) состоят только из латинских букв и цифр (`[A-Za-z0-9]+`): `-` и `_` служат разделителями в имени папки запуска. Два коротких имени в одном конфиге не могут отличаться только регистром (G-4). После первого запуска короткое имя не меняется: оно входит в имя папки, и по нему эксперимент без обучения ищет модель по ссылке.

**Запись о происхождении запуска** (`provenance.yaml`). Её записывает `ExperimentManager` один раз, в начале запуска, и потом не меняет; паспорт отчёта её печатает. Состав:
- когда и где: дата и время начала, имя машины;
- код: номер коммита git, ветка, пометка о незакоммиченных правках; сами правки (`git diff`) сохраняются рядом файлом `code.diff`, так что код восстанавливается точно: коммит плюс эти правки;
- новые файлы, ещё не добавленные в git: пометка и список имён без содержимого (`git diff` их не видит);
- окружение: версии Python, PyTorch и Lightning, модель видеокарты: при тех же сидах результат может немного отличаться на других версиях и другой видеокарте;
- хеши входов: сертификат каждой выборки, файл демографии каждой выборки (2026-12-14), файл весов, модель по ссылке, база данных (справочно; записывается, если файл базы есть). Хеш базы (большой файл) считается один раз на эксперимент и копируется в запись каждого запуска.

**Состояние запуска** (`status.yaml`). `ExperimentManager` обновляет его после каждого шага: данные, гармонизация, обучение, производительность, отчёт. Шаг отчёта есть в запуске только при `type: single_run`; при `type: experiment` его в запуске и в `status.yaml` нет, отчёт `experiment` строит менеджер после всех запусков (решено 2026-12-07, G-7). По каждому шагу записываются состояние (`running`, `done`, `failed`), время начала и конца, при сбое текст ошибки, а у шагов с выходными файлами (модель и список пациентов, таблица выходов, файлы отчёта) ещё и хеши этих файлов. Запуск готов, когда все его шаги в состоянии `done`.

**Повторный запуск.** `config.yaml`, `paths.yaml`, `provenance.yaml` (и `code.diff`) записываются в начале запуска, до первого шага, чтобы при повторном запуске было с чем сравнивать. Если папка запуска уже есть:
1. конфиг запуска отличается: ошибка с просьбой сменить имя эксперимента. Сравнивается конфиг отдельного запуска, а не список сидов;
2. конфиг совпадает и все шаги `done`: запуск пропускается;
3. конфиг совпадает, запуск не завершён (упал или был прерван), код совпадает с записанным в `provenance.yaml` (коммит и `code.diff`): запуск продолжается с первого неготового шага, и все следующие шаги тоже выполняются заново, потому что зависят от предыдущих;
4. конфиг совпадает, запуск не завершён, а код изменился: ошибка «код изменился, удалите папку запуска или смените имя эксперимента». Иначе модель была бы обучена одной версией кода, а выходы посчитаны другой.

Готовым считается шаг, у которого в `status.yaml` стоит `done` и выходные файлы существуют с теми же хешами; если файл пропал или изменился, шаг выполняется заново. Шаги данных и гармонизации выполняются всегда: их результат на диск не сохраняется, а сами шаги быстрые. Обучение, прерванное посреди эпох, всегда начинается заново с нуля. Продолжение обучения с последнего чекпойнта не предусмотрено: при продолжении с чекпойнта не всё случайное состояние восстанавливается точно, и результат отличался бы от запуска без сбоя.

Своя модель, её выходы и конфиг, с которым она получена, лежат в одной папке запуска и не могут разойтись. Внешняя модель лежит в `pretrained_root`, к ней это не относится. Отчёт по ссылке находит чужой эксперимент по имени. Гармонизированные снимки считаются на лету и не сохраняются.

Поля `ResolvedPaths`:

| Поле | Что это | Когда есть | Вход или выход |
|---|---|---|---|
| `run_folder` | папка запуска | всегда | выход: её создаёт запуск |
| `dataset_folders` | папки выборок, у каждой выборки со своим сидом разбиения; через сертификат сида в них находится и файл демографии выборки (ссылка `storage.demographics`, 2026-12-14) | есть блок данных | вход |
| `database_file` | файл базы данных; только для справочного хеша, не обязателен (2026-12-14) | есть блок отчёта | вход (не проверяется) |
| `weights_file` | предобученные начальные веса для обучения | есть блок обучения и веса не `scratch` | вход |
| `trained_model_file` | модель своего запуска: её сохраняет блок обучения и читает блок производительности | есть блок обучения | выход: файл создаёт запуск |
| `model_file` | модель, взятая по ссылке: из другого эксперимента или внешняя | блока обучения нет, а блок производительности есть | вход |
| `patients_file` | список пациентов обучения: на ком модель училась и по кому останавливалась; лежит рядом с моделью | есть блок обучения (выход) или модель взята из другого эксперимента (вход); у внешней модели нет | выход или вход |
| `outputs_file` | таблица выходов: logit по каждому снимку | есть блок производительности | выход |
| `logs_folder` | журналы обучения | есть блок обучения | выход |
| `report_folder` | отчёт по запуску | отчёт вида `single_run` | выход |

`trained_model_file` и `model_file` одновременно не бывают: модель задана ровно одним способом (межблочная проверка 2).

Правило: `ResolvedPaths` содержит каждый путь, который запуск читает или пишет, и для каждого пути известно, вход это или выход. Исключение составляют служебные файлы папки запуска (`config.yaml`, `paths.yaml`, `provenance.yaml`, `status.yaml`, `code.diff`): их место задаёт сама папка запуска. Проверки на машине относятся только ко входам. Таблица описывает пути одного запуска. Пути для отчёта, который строится вне запуска, собирает `ExperimentConfig.resolve_report_paths` в объект `ReportPaths`.

Откуда берутся файлы: `dataset_folders` из `datasets_root`; файл демографии выборки — по ссылке из сертификата сида (отдельного поля нет, как и у `data_root`); `database_file` из одноимённого поля `MachineFolders`; `weights_file` и внешняя модель в `model_file` из `pretrained_root`; модель другого эксперимента в `model_file` и её `patients_file`, а также `run_folder`, `trained_model_file`, `outputs_file`, `logs_folder` и `report_folder` из `results_root`.

Поля `ReportPaths`:

| Поле | Что это |
|---|---|
| `report_folder` | куда сохраняется отчёт: папка `report` своего эксперимента; для отчёта по ссылке папка `results/<имя конфига>/`, а для `single_run` по ссылке внутри неё по папке на запуск |
| `datasets_root` | корень подготовленных выборок (поле `MachineFolders`); по нему и по сохранённым конфигам запусков отчёт находит сертификаты сидов и файлы демографии выборок (2026-12-14) |
| `database_file` | файл базы данных; только для справочного хеша (2026-12-14) |
| `experiment_folders` | корневые папки экспериментов (в них лежат папки запусков и `report/`), результаты которых читает отчёт: для `experiment` по своим запускам одна (свой эксперимент), для отчёта по ссылке по одной на каждое короткое имя из `experiments` |

## Диаграмма 2. Состав блоков данных и обучения

```mermaid
classDiagram
    direction LR

    class PngClassificationCohortDataConfig {
        +image_format: str
        +datasets: dict~str, DatasetRef~
    }
    class DatasetRef {
        +dataset: str
        +task: str
        +dataset_version: str
    }
    class DataSelection {
        +data: str
        +parts: list~str~
    }
    class PngPeanBinaryClassificationTrainingConfig {
        +train_on: list~DataSelection~
        +validate_on: list~DataSelection~
        +model: ModelConfig
        +batch_size: int
        +balance_classes: bool
        +augmentation: list~Augmentation~
        +input_normalization: InputNormalization
        +optimizer: OptimizerConfig
        +scheduler: SchedulerConfig
        +loss: LossConfig
        +max_epochs: int
        +stopping: StoppingConfig
    }
    class PngPeanUntrainedTrainingConfig {
        +train_on: list~DataSelection~
        +validate_on: list~DataSelection~
        +model: ModelConfig
        +input_normalization: InputNormalization
    }
    class Augmentation {
        <<abstract>>
        +name: str
    }
    class Rotate90Augmentation {
        +angles: list~int~
    }
    class FlipAugmentation {
        +direction: str
        +probability: float
    }
    class ModelConfig {
        +name: str
        +weights: str
        +in_channels: int
        +aggregation: str
        +top_k: int | None
        +evidence_threshold: float
    }
    class InputNormalization {
        +kind: str
        +mean: list~float~ | None
        +std: list~float~ | None
    }
    class OptimizerConfig {
        +name: str
        +learning_rate: float
        +momentum: float | None
        +weight_decay: float
    }
    class SchedulerConfig {
        +name: str
        +factor: float | None
        +patience: int | None
        +min_lr: float | None
    }
    class LossConfig {
        +pos_weight: float | None
    }
    class StoppingConfig {
        +monitor: str
        +patience: int | None
    }


    PngClassificationCohortDataConfig *-- "1..*" DatasetRef : под короткими именами
    PngPeanBinaryClassificationTrainingConfig *-- "1..*" DataSelection : train_on
    PngPeanBinaryClassificationTrainingConfig *-- "0..*" DataSelection : validate_on
    DataSelection ..> DatasetRef : ссылка по имени
    PngPeanBinaryClassificationTrainingConfig *-- "0..*" Augmentation : augmentation
    Augmentation <|-- Rotate90Augmentation
    Augmentation <|-- FlipAugmentation
    PngPeanBinaryClassificationTrainingConfig *-- ModelConfig
    PngPeanBinaryClassificationTrainingConfig *-- InputNormalization
    PngPeanBinaryClassificationTrainingConfig *-- OptimizerConfig
    PngPeanBinaryClassificationTrainingConfig *-- SchedulerConfig
    PngPeanBinaryClassificationTrainingConfig *-- LossConfig
    PngPeanBinaryClassificationTrainingConfig *-- StoppingConfig
    PngPeanUntrainedTrainingConfig *-- "1..*" DataSelection : train_on
    PngPeanUntrainedTrainingConfig *-- "0..*" DataSelection : validate_on
    PngPeanUntrainedTrainingConfig *-- ModelConfig
    PngPeanUntrainedTrainingConfig *-- InputNormalization
    note for PngPeanUntrainedTrainingConfig "заглушка обучения (2026-12-14):<br/>модель строится и сохраняется<br/>с начальными весами, без обучения"
```

## Диаграмма 3. Состав блоков гармонизации, производительности и отчёта

```mermaid
classDiagram
    direction LR

    class NoHarmonizationConfig {
        +method: str
    }
    class NameRegistry {
        класс с диаграммы 1
    }

    class LogitsPerformanceConfig {
        +model: ModelSource | None
    }
    class ModelSource {
        +kind: str
        +name: str
    }

    class PngBinaryClassificationReportConfig {
        +type: str
        +experiments: dict~str, str~ | None
        +groups: dict~str, GroupConfig~
        +threshold: ThresholdConfig
        +ci: CIConfig | None
        +sections: list~Section~
    }
    class GroupConfig {
        +experiment: str | None
        +data: str
        +parts: list~str~
        +where: dict~str, str~
    }
    class DatasetRef {
        из блока data
    }
    class ThresholdConfig {
        +rule: str
        +value: float | None
        +chosen_on: str | dict~str, str~ | None
    }
    class CIConfig {
        +n_resamples: int
        +level: float
    }
    class Section {
        <<abstract>>
        +name: str
    }
    class PassportSection
    class OverallSection {
        +groups: list~str~
        +metrics: list~str~
        +plots: list~str~
    }
    class SubgroupsSection {
        +groups: list~str~
        +by: list~list~str~~
        +age_groups: list~tuple[int, int]~ | None
        +min_group_size: int
        +metrics: list~str~
        +plots: list~str~
    }
    class ComparisonsSection {
        +correction: str
        +effect_size: str
        +items: list~ComparisonItem~
    }
    class ComparisonItem {
        +a: str
        +b: str
        +metric: str
        +test: str
    }

    NoHarmonizationConfig ..> "1" NameRegistry : методы гармонизации
    PngBinaryClassificationReportConfig ..> "2" NameRegistry : виды отчёта, разделы отчёта
    LogitsPerformanceConfig *-- "0..1" ModelSource : только без блока обучения
    PngBinaryClassificationReportConfig *-- "0..*" GroupConfig : по тегам
    PngBinaryClassificationReportConfig *-- ThresholdConfig
    PngBinaryClassificationReportConfig *-- "0..1" CIConfig : только при разделах с интервалами
    PngBinaryClassificationReportConfig *-- "1..*" Section
    GroupConfig ..> DatasetRef : ссылка по имени
    ThresholdConfig ..> GroupConfig : тег группы
    Section <|-- PassportSection
    Section <|-- OverallSection
    Section <|-- SubgroupsSection
    Section <|-- ComparisonsSection
    OverallSection ..> GroupConfig : теги групп
    SubgroupsSection ..> GroupConfig : теги групп
    ComparisonsSection *-- "1..*" ComparisonItem
    ComparisonItem ..> GroupConfig : теги a и b

    note for NoHarmonizationConfig "заглушка: пока есть только method = none"
    note for ThresholdConfig "пишется всегда: паспорт показывает порог;<br/>chosen_on: тег группы validation, только при youden;<br/>в отчёте по ссылке словарь эксперимент → тег;<br/>выборка группы есть в train_on модели;<br/>при внешней модели только fixed"
    note for CIConfig "только при разделах overall,<br/>subgroups или comparisons"
    note for SubgroupsSection "age_groups: пары [a, b], обе границы включаются;<br/>0 ≤ a ≤ b, одинаковых пар нет;<br/>порядок и пересечение не проверяются"
    note for GroupConfig "поле experiment пишется<br/>только в отчёте по ссылке"
    note for PngBinaryClassificationReportConfig "список experiments пишется<br/>только в отчёте по ссылке"
    note for ComparisonItem "допустимые тесты зависят от вида отчёта:<br/>single_run: bootstrap_unpaired, bootstrap_paired,<br/>для auc delong_unpaired, delong_paired;<br/>experiment: wilcoxon, paired_t;<br/>comparison: mann_whitney, welch_t"
```

Пояснения:
- `NameRegistry` и `DatasetRef` показаны без полей: это классы с диаграмм 1 и 2.
- Гармонизация изменяет выборку на месте и новых имён не создаёт (решено 2026-12-04). Чтобы сравнить исходные и гармонизированные снимки в одном эксперименте, в блоке данных объявляется копия выборки (`B` и `Bqm`: та же выборка, задача, версия и сиды), и гармонизация применяется к копии. Общая запись блока: `apply` со списком `{method, fit_on, apply_to}` (`work_notes/config_summary.md`, «Блок гармонизации»). Класс варианта `population_harmonization` на диаграмму будет добавлен вместе с параметрами методов (вопрос 8).
- Блок гармонизации пока является заглушкой с единственным методом `none`. Параметры метода хранит класс из реестра методов: для `none` это `NoneHarmonizationMethod` без полей. Его не нужно путать с `NoHarmonizationConfig`, классом всего блока. С первым настоящим методом блок расширится: имя метода, параметры метода (класс из реестра), по каким данным оцениваются параметры, к каким частям метод применяется.
- Поле `experiment` у группы и список `experiments` у отчёта нужны отчёту по ссылке: в его конфиге нет блока данных, поэтому группа называет эксперимент, из сохранённых результатов которого берутся данные. Имя выборки тогда ищется в блоке данных сохранённого конфига этого эксперимента. В отчёте по своим запускам писать их нельзя. Отчёт по ссылке бывает любого вида; `comparison` бывает только по ссылке. На диаграмме у каждого из двух полей своя заметка.
- Порог (решено 2026-12-07, X-1 и G-5): `threshold` пишется в каждом отчёте, потому что паспорт показывает правило, группу выбора и значение порога. Выборка группы `chosen_on` есть в `train_on` модели, а часть этой группы для этой выборки в `train_on` не входит; для модели по ссылке и отчёта по ссылке это проверяется на машине по сохранённому конфигу эксперимента, где модель обучалась; для внешней модели допустим только `rule: fixed`.
- `ci` пишется тогда и только тогда, когда в отчёте есть раздел с интервалами: `overall`, `subgroups` или `comparisons` (G-5). Отчёту из одного паспорта `ci` не нужен.
- Возрастные группы (G-6): `age_groups` — список пар `[a, b]`, обе границы включаются, например `[[18, 39], [40, 59], [60, 79], [80, 91]]` (90 лет и старше в MIMIC записаны как 91). Пациенты вне всех интервалов в `subgroups` не участвуют. Группы берутся в порядке записи, порядок и пересечение пар не проверяются; каждая пара — два целых числа `0 ≤ a ≤ b`, одинаковых пар нет.
- В разделе `comparisons` поле `effect_size` задаёт размер эффекта (`none`, `rank_biserial_paired` или `cliffs_delta`, по виду отчёта), а допустимые тесты зависят от вида отчёта; см. «Сравнение экспериментов».

Источник модели (`ModelSource`):

| Поле | Смысл | Значения |
|---|---|---|
| `kind` | откуда модель | `experiment`, `external` |
| `name` | имя эксперимента или внешней модели | при `experiment` — правило имени эксперимента; при `external` — имя файла, а не путь: латинские буквы, цифры, `_`, `-`, `.`, первый символ — буква или цифра, последний — не точка, не длиннее 64 символов, не зарезервированное имя Windows (2.2 в `comments.md`) |

Запись в конфиге: `model: {kind: experiment, name: a1_e2_effusion_a}`. Сиды не пишутся: запуск берёт модель из запуска того эксперимента с теми же сидами разбиения у тех же коротких имён выборок и тем же сидом обучения, что в текущем `RunConfig`. Указать оба источника сразу при такой записи нельзя, отдельная проверка не нужна.

Представление нормализации входа (`InputNormalization`):

| В YAML | Объект |
|---|---|
| `input_normalization: none` | `kind = "none"`, `mean = None`, `std = None` |
| `input_normalization: imagenet` | `kind = "imagenet"`, `mean` и `std` заполняются константами ImageNet |
| `input_normalization: {mean: [...], std: [...]}` | `kind = "custom"`, `mean` и `std` как в файле |

При `imagenet` числа заполняет код, чтобы паспорт запуска печатал фактические значения, а не только имя.

Поля, которые могут отсутствовать:

В классе поле, которое может отсутствовать, имеет тип `X | None`. В YAML есть два разных случая:
- «выключено» как явный выбор: параметр пишется всегда, значение `none` (для списков `[]`);
- параметр не относится к выбранному варианту: параметр не пишется вовсе.

| Поле | Тип в классе | В YAML |
|---|---|---|
| блоки в `ExperimentConfig` и `RunConfig` | `<тип блока> \| None` | блок не пишется |
| `LossConfig.pos_weight` | `float \| None` | пишется всегда; `none` означает «нет» |
| `ModelConfig.top_k` | `int \| None` | не пишется, если `aggregation` не `topk` |
| `OptimizerConfig.momentum` | `float \| None` | не пишется, если `name` не `sgd` |
| `StoppingConfig.patience` | `int \| None` | не пишется при `monitor: none` |
| `SchedulerConfig.factor`, `patience`, `min_lr` | `float \| None`, `int \| None`, `float \| None` | не пишутся при `name: none` |
| `InputNormalization.mean`, `std` | `list[float] \| None`; в объекте `None` только при `kind = "none"` | пишутся, только когда нормализация задана числами |
| `LogitsPerformanceConfig.model` | `ModelSource \| None` | не пишется, если есть блок обучения |
| `ThresholdConfig.value` | `float \| None` | не пишется, если `rule` не `fixed` |
| `ThresholdConfig.chosen_on` | `str \| dict[str, str] \| None` | не пишется при `rule: fixed`: порог задан числом, группа для его выбора не нужна |
| `SubgroupsSection.age_groups` | `list[tuple[int, int]] \| None` | не пишется, если в `by` нет `age_group` |
| `ExperimentConfig.seeds` | `SeedsConfig \| None` | пишется тогда и только тогда, когда есть блок данных |
| `PngBinaryClassificationReportConfig.ci` | `CIConfig \| None` | пишется тогда и только тогда, когда есть раздел `overall`, `subgroups` или `comparisons` |
| `PngBinaryClassificationReportConfig.experiments` | `dict[str, str] \| None` | в отчёте по ссылке обязательно; в отчёте по своим запускам писать нельзя |
| `GroupConfig.experiment` | `str \| None` | в отчёте по ссылке обязательно; в отчёте по своим запускам писать нельзя |

Списки всегда имеют тип списка, «нет» пишется пустым списком: `validate_on: []` (нет проверочных данных, тогда `stopping.monitor: none`), `augmentation: []`.

Допустимые значения `ComparisonItem.test` зависят от вида отчёта: в `single_run` тест считается перевыборкой пациентов (`bootstrap_unpaired`, `bootstrap_paired`), а для `metric: auc` допустим ещё кластерный по пациентам DeLong (`delong_unpaired`, `delong_paired`); в `experiment` тест парный по запускам (`wilcoxon`, `paired_t`): обе группы из одних и тех же запусков; в `comparison` тест непарный по запускам (`mann_whitney`, `welch_t`). `effect_size`: в `single_run` только `none` (размер эффекта даёт разность метрик с интервалом); в `experiment` `none` или `rank_biserial_paired`; в `comparison` `none` или `cliffs_delta`.

Про `mean` и `std`. Столбцы «в классе» и «в YAML» отвечают на разные вопросы, и для этих двух полей они расходятся. При `input_normalization: imagenet` в YAML чисел нет, а в объекте `mean` и `std` заполнены: их подставляет код.

Аугментации:

Аугментации задаются списком, каждая по имени из реестра аугментаций, со своими параметрами:

```yaml
augmentation:
  - {name: rotate90, angles: [0, 90, 180, 270]}
  - {name: flip, direction: horizontal, probability: 0.5}
```

| Имя | Параметр | Смысл | Значения |
|---|---|---|---|
| `rotate90` | `angles` | углы, из которых случайно выбирается поворот | непустое подмножество `[0, 90, 180, 270]` без повторов |
| `flip` | `direction` | направление отражения | `horizontal`, `vertical` |
| `flip` | `probability` | вероятность отражения | от 0 до 1 |

Применяются только к обучающим данным. `[]` означает «без аугментаций». Повороты и отражения допустимы и в задаче определения домена, и в диагностических задачах.

Сравнение экспериментов:

Сравнение двух экспериментов всегда непарное. Номер сида у разных выборок ничего не гарантирует: сид 3 в D110 и сид 3 в S120 являются разными разбиениями разных пациентов, поэтому запуски в пары не ставятся. Парное по смыслу сравнение (одна модель на одних и тех же снимках, например исходные снимки и методы гармонизации) ставится внутри одного эксперимента через копии выборки в блоке данных.

Каждый запуск даёт одно значение метрики. Сравниваются два набора таких значений, по одному на эксперимент:
1. Разница средних с доверительным интервалом; интервал считается перевыборкой запусков.
2. p-значение: тест Манна–Уитни (`mann_whitney`, не требует нормальности) или t-тест Уэлча (`welch_t`).
3. Размер эффекта: дельта Клиффа (`cliffs_delta`), доля пар «запуск X — запуск Y» в пользу одного из экспериментов.

В отчёте указывается ограничение: разбиения сделаны из одних и тех же пациентов, запуски не вполне независимы, поэтому p-значение несколько оптимистично.

Сравнение задаётся тем же разделом `comparisons`: группы указывают эксперимент, выборку и части, а пункт сравнения называет две группы, метрику и тест. Полный конфиг отчёта по ссылке (решено 2026-12-07, G-3): без `seeds` и без других блоков; модель A на test A против модели B на test B, снимки разные, сравнение непарное:

```yaml
name: a1_e2_effusion_compare_a_b
description: >
  Статья 1, эксперимент 2. Плевральный выпот: качество диагностики внутри
  домена — модель, обученная на A (D110), на test A против модели, обученной
  на B (S120), на test B. Разные снимки и пациенты, сравнение непарное.

report:
  block_name: png_binary_classification
  type: comparison
  experiments: {x: a1_e2_effusion_a, y: a1_e2_effusion_b}
  groups:
    x_val:  {experiment: x, data: A, parts: [validation], where: {}}
    y_val:  {experiment: y, data: B, parts: [validation], where: {}}
    x_test: {experiment: x, data: A, parts: [test], where: {}}
    y_test: {experiment: y, data: B, parts: [test], where: {}}
  threshold: {rule: youden, chosen_on: {x: x_val, y: y_val}}
  ci: {n_resamples: 2000, level: 0.95}
  sections:
    - name: passport
    - name: comparisons
      correction: holm
      effect_size: cliffs_delta
      items:
        - {a: x_test, b: y_test, metric: auc, test: mann_whitney}
        - {a: x_test, b: y_test, metric: balanced_accuracy, test: mann_whitney}
```

Открыто (X-2 в `critical_issues.md`, вместе с S-7): если два эксперимента используют одну выборку с одинаковыми списками сидов, запуск *i* в обоих видит одни и те же снимки, и непарное сравнение теряет эту связь.

Вид таблиц:
- отчёт `experiment`: строка на каждый запуск (метрика и её доверительный интервал), столбцы — метрики, внизу сводка: среднее ± стандартное отклонение, минимум, максимум;
- отчёт `comparison`: для каждого эксперимента такая же таблица по запускам со сводкой, затем строка сравнения: среднее в первом эксперименте, во втором, разница с интервалом, p-значение, размер эффекта.

Не показано на диаграммах: параметры настоящих методов гармонизации (пока есть только заглушка `none`).

## Диаграмма 4. Последовательность: чтение конфига

```mermaid
sequenceDiagram
    actor U as Ноутбук или скрипт
    participant P as ConfigParser
    participant R as Реестр блока (NameRegistry)
    participant C as Класс варианта блока
    participant N as Реестр внутри блока (NameRegistry)
    participant E as ExperimentConfig

    U->>P: parse("a1_e1.yaml")
    P->>P: _read_yaml()
    P->>P: _check_top_level()
    Note over P: name и description обязательны,<br/>name из [a-z0-9_]+, не длиннее 64 символов,<br/>seeds есть тогда и только тогда, когда есть секция data,<br/>лишние ключи дают ошибку
    loop для каждого блока, который есть в файле (блок, которого нет, пропускается)
        P->>P: _parse_block(name, section)
        P->>R: get(section["block_name"])
        alt имя блока зарегистрировано
            R-->>P: класс варианта, напр. PngPeanBinaryClassificationTrainingConfig
            P->>C: from_dict(section)
            Note over C: все параметры на месте, лишних ключей нет,<br/>значения допустимы, условные параметры согласованы,<br/>пустое значение YAML отвергается
            opt в блоке есть выбор по имени
                C->>N: get(имя метода, вида или раздела)
                alt имя зарегистрировано
                    N-->>C: класс параметров
                else имени нет
                    N-->>C: ошибка со списком доступных имён
                end
            end
            C-->>P: проверенный объект блока
        else имени нет
            R-->>P: ошибка "блок data: имя dicom_classification_cohort не найдено, есть: png_classification_cohort"
        end
    end
    P->>E: собрать ExperimentConfig
    P->>E: check_consistency()
    E-->>P: блоки согласованы либо ошибка с описанием
    P-->>U: ExperimentConfig
```

## Диаграмма 5. Последовательность: разворачивание запусков

```mermaid
sequenceDiagram
    actor U as Ноутбук или скрипт
    participant M as ExperimentManager
    participant E as ExperimentConfig
    participant R as RunConfig

    U->>M: ExperimentManager(config, machine)
    M->>E: expand_runs()
    E-->>M: список RunConfig, по одному на набор сидов (у отчёта по ссылке список пуст)
    loop для каждого RunConfig, до начала первого запуска
        M->>R: resolve_paths(machine)
        R-->>M: ResolvedPaths
        M->>R: check_on_machine(paths)
        R-->>M: файлы на месте либо ошибка с описанием
    end
    opt есть отчёт вне запуска (experiment по своим запускам или отчёт по ссылке)
        M->>E: resolve_report_paths(machine)
        E-->>M: ReportPaths
        M->>E: check_report_on_machine(paths)
        E-->>M: файлы на месте либо ошибка с описанием
    end
    loop для каждого RunConfig
        alt папки запуска нет
            M->>M: сохранить config.yaml, paths.yaml, provenance.yaml (и code.diff)
            M->>M: выполнить шаги, обновляя status.yaml после каждого
        else папка есть, конфиг запуска отличается
            M-->>U: ошибка "смените имя эксперимента"
        else конфиг совпадает, все шаги done
            M->>M: пропустить запуск
        else конфиг совпадает, запуск не завершён, код совпадает с provenance.yaml
            M->>M: продолжить с первого неготового шага
        else конфиг совпадает, запуск не завершён, код изменился
            M-->>U: ошибка "код изменился, удалите папку запуска или смените имя"
        end
    end
    opt есть отчёт вне запуска (experiment по своим запускам или отчёт по ссылке)
        M->>M: построить отчёт и сохранить его в ReportPaths.report_folder
    end
```

Правила повторного запуска и признак готового шага описаны выше, в «Запись о происхождении запуска» и «Состояние запуска».

Когда строится отчёт. Шаги данных, гармонизации, обучения и производительности выполняются в каждом запуске. Отчёт вида `single_run` тоже строится в каждом запуске. Отчёт вида `experiment` строится один раз, после всех запусков эксперимента. Отчёт по ссылке (в том числе любой `comparison`) своих запусков не имеет: он читает сохранённые результаты готовых экспериментов и строится один раз.

Как `RunConfig` передаётся в пять шагов выполнения: `experiment_implementation.md`.

## Проверки

| Вид | Что проверяется | Кто выполняет | Нужен диск |
|---|---|---|---|
| 1. Структурные | внутри одной секции: обязательные параметры на месте, лишних ключей нет, значения допустимы, условные параметры согласованы, пустое значение YAML отвергается | `ConfigParser._check_top_level` для верхнего уровня; `from_dict` класса варианта для блока | нет |
| 2. Межблочные | согласованность блоков между собой | `ExperimentConfig.check_consistency()`; парсер вызывает его после сборки объекта | нет |
| 3. На машине | существование и содержимое файлов | проверки запуска: `RunConfig.check_on_machine(paths)`; проверки отчёта, который строится вне запуска: `ExperimentConfig.check_report_on_machine(paths)`; оба вызывает `ExperimentManager` | да |

Структурные проверки, полный список:
1. Верхний уровень: `name` и `description` обязательны, лишних ключей нет. `name` состоит из `[a-z0-9_]+`, не длиннее 64 символов (G-4) и не является зарезервированным именем Windows. `seeds` пишется тогда и только тогда, когда в файле есть секция `data` (вопрос 7, G-3). В `seeds` ровно два ключа, `dataset` и `training`. `seeds.training` является непустым списком целых чисел без повторов. `seeds.dataset` является непустым словарём «короткое имя выборки → непустой список целых чисел»; сиды не меньше 0; все списки одной длины; повтор сида внутри списка допустим, два номера с одинаковым набором сидов всех выборок недопустимы. Каждый ключ `seeds.dataset` состоит только из латинских букв и цифр (`[A-Za-z0-9]+`), потому что короткие имена входят в имя папки запуска; два ключа не могут отличаться только регистром. Выполняет `ConfigParser._check_top_level`.
2. В каждой секции блока: все параметры варианта на месте, лишних ключей нет, пустое значение YAML отвергается.
3. Значения допустимы (таблицы параметров блоков). В том числе: `scheduler.name: reduce_on_plateau` допустим только при `stopping.monitor` не `none`, `scheduler.patience` меньше `stopping.patience`, `scheduler.min_lr` меньше `optimizer.learning_rate`; `image_format` в варианте `png_classification_cohort` только `png`; значение `race` в `where` только `White`, `Black`, `Asian` или `any` (`any` — раса не проверяется), `race` в `by` допустим; в `fit_on` блока гармонизации только часть `training`, у методов по одному снимку `fit_on: []`; ключи `data.datasets` не отличаются друг от друга только регистром; имя эксперимента в `performance.model` (при `kind: experiment`) и в значениях `report.experiments` проходит правило имени эксперимента; имя внешней модели (при `kind: external`) проходит правило имени файла (таблица `ModelSource`); ключи `report.experiments` — короткие имена `[A-Za-z0-9]+`, не отличающиеся только регистром; каждая пара `age_groups` состоит из двух целых чисел `0 ≤ a ≤ b`, одинаковых пар нет; `weights: imagenet` только при `model.in_channels: 3`; `rotate90.angles` — непустой список без повторов; все числа конечны.
4. Условные параметры проверяются в обе стороны: если параметр относится к выбранному варианту, он обязателен, если не относится, писать его нельзя. `top_k` пишется тогда и только тогда, когда `aggregation: topk`; `momentum` — когда `optimizer.name: sgd`; `patience` — когда `stopping.monitor` не `none`; `scheduler.factor`, `scheduler.patience` и `scheduler.min_lr` — когда `scheduler.name: reduce_on_plateau`; `threshold.value` — когда `rule: fixed`; `threshold.chosen_on` — когда `rule: youden`; `ci` — когда есть раздел `overall`, `subgroups` или `comparisons` (`threshold` пишется всегда); `age_groups` — когда в `by` есть `age_group`; `mean` и `std` — когда нормализация задана числами.
5. Поля отчёта по ссылке: если в конфиге нет блока данных, список `experiments` и поле `experiment` у каждой группы обязательны, а `threshold.chosen_on` задаётся словарём; если блок данных есть, `experiments` и `experiment` писать нельзя, а `chosen_on` является одним тегом.
6. `ComparisonItem.test` и `effect_size` берутся из набора, допустимого для вида отчёта (см. «Допустимые значения `ComparisonItem.test`»); тесты `delong_unpaired` и `delong_paired` допустимы только при `metric: auc`.
7. Непустые списки: `seeds.dataset`, `seeds.training` (если `seeds` пишется), `data.datasets`, `train_on`, `metrics`, `sections`, `items`. Пустыми могут быть `validate_on`, `augmentation`, `plots`; условие `where` может быть `{}`.
8. В `sections` раздел `passport` есть ровно один раз.

Межблочные проверки, полный список:
1. Сочетание блоков допустимо: блоки обучения и производительности требуют блока данных. Отчёт по своим запускам требует блоков данных и производительности. Конфиг без блока данных является отчётом по ссылке: в нём есть только блок отчёта и нет `seeds`. Вид `comparison` бывает только по ссылке.
2. Модель задана ровно одним способом: если есть блок производительности, то либо есть блок обучения, либо задан `performance.model`.
3. Каждое имя выборки в `train_on`, `validate_on`, в `fit_on` и `apply_to` блока гармонизации и в группах отчёта есть в `data.datasets`. К группам отчёта по ссылке эта проверка не применяется: у них задано поле `experiment`, и имя выборки проверяется на машине (проверка на машине 5).
4. Каждая выборка из `validate_on` есть в `train_on` (X-1); части из `validate_on` не входят в `train_on`. Если проверочных данных нет (`validate_on: []`), то `stopping.monitor: none`. Выборки сравниваются по короткому имени.
5. Для выбранной архитектуры существует выбранный набор весов. Проверяется по каталогу моделей, без диска.
6. Ссылки внутри отчёта целы: каждый тег в разделах отчёта и в `threshold.chosen_on` есть в `report.groups`; группа из `chosen_on` содержит только часть validation; в отчёте по ссылке поле `experiment` каждой группы называет короткое имя из списка `experiments`, в `chosen_on` (если он пишется) есть ровно по одному тегу на каждый эксперимент, и группа под ключом эксперимента относится к этому эксперименту.
7. Отчёт по ссылке: в `experiments` для видов `single_run` и `experiment` ровно один эксперимент, для `comparison` два и больше; эксперименты в `experiments` попарно различны; имя конфига (`name`) не совпадает ни с одним именем из `experiments`, потому что отчёт по ссылке не пишет в папку чужого эксперимента.
8. Ключи `seeds.dataset` в точности совпадают с короткими именами в `data.datasets`. Копия выборки имеет свой ключ.
9. Копии выборки: если два коротких имени ссылаются на одну выборку (одинаковые `dataset`, `task` и `dataset_version`), их списки в `seeds.dataset` совпадают поэлементно.
10. Гармонизация без цепочек: каждая выборка встречается в `apply_to` не больше одного раза, и выборка из `apply_to` не встречается ни в одном `fit_on`.
11. Где выбирается порог, если модель обучена в этом конфиге (X-1): выборка группы `threshold.chosen_on` есть в `train_on`, а часть этой группы для этой выборки в `train_on` не входит. Для модели по ссылке и отчёта по ссылке то же проверяется на машине (проверки на машине 3 и 5).
12. Внешняя модель (`performance.model` при `kind: external`) и блок отчёта: допустим только `threshold.rule: fixed` (X-1).

Проверки на машине, полный список:
1. Задача (`task`), версия (`dataset_version`) и названия частей совпадают с сертификатом выборки; у каждой выборки есть все сиды из её списка в `seeds.dataset`. Формат изображений не сверяется (решено 2026-12-08).
2. Файл предобученных весов существует, если веса не `scratch`.
3. Запуск, из которого берётся модель, существует и содержит файл модели и список пациентов обучения, если модель задана ссылкой на эксперимент. Запуск ищется по коротким именам эксперимента-источника: каждое из них есть в текущем эксперименте с той же выборкой, задачей, версией и сидом, сид обучения тот же; лишние выборки текущего эксперимента (копии для гармонизации) допустимы. Если в конфиге есть блок отчёта с `rule: youden`, по сохранённому конфигу эксперимента, где модель обучалась (при цепочке ссылок — по последнему в цепочке), проверяется межблочная проверка 11; если в конце цепочки внешняя модель, допустим только `rule: fixed` (X-1).
4. Демография выборок, если в конфиге есть блок отчёта (изменено 2026-12-14; было «файл базы данных существует»): у каждой выборки в сертификате сида есть ссылка `storage.demographics`, файл `demographics.csv` существует, рядом есть `demographics.yaml`, sha256 CSV совпадает со справкой. Для отчёта вне запуска — по выборкам всех запусков, из которых отчёт берёт выходы, через `datasets_root` и сохранённые конфиги запусков. Файл базы не обязателен.
5. Для отчёта по ссылке: каждый эксперимент из `experiments` существует, все его запуски завершены и содержат сохранённые выходы, а имя выборки каждой группы есть в блоке данных сохранённого конфига её эксперимента. Для каждой группы из `chosen_on` по сохранённому конфигу эксперимента, где модель обучалась, проверяется межблочная проверка 11; если модель эксперимента внешняя, допустим только `rule: fixed` (X-1). В отчёте `experiment` по своим запускам групп со ссылкой нет, поэтому там проверка 5 ничего не проверяет.

Проверки на машине выполняются для всех запусков до начала первого. Тогда ошибка в пути обнаруживается сразу, а не после нескольких часов обучения.

Кто выполняет проверки на машине. Проверки 1 … 4 относятся к запуску, их выполняет `RunConfig.check_on_machine`. Отчёту, который строится вне запуска (`experiment` по своим запускам и любой отчёт по ссылке), нужны проверки 4 и 5; их выполняет `ExperimentConfig.check_report_on_machine`, так как у отчёта по ссылке запусков нет. Обе проверки на машине вызывает `ExperimentManager` до начала первого запуска. Готовые выходы своих запусков отчёт `experiment` перед стартом не проверяет: их создадут сами запуски.

Правило для будущих правок: проверка, которой нужен диск, не попадает в `check_consistency()`. Если проверка состоит из двух половин, она разносится по двум спискам. Пример: «каждое имя выборки в группах есть в `data.datasets`» стоит в межблочных проверках, а «имя выборки группы по ссылке есть в сохранённом конфиге её эксперимента» в проверках на машине.

При расчёте отчёта проверяется ещё одно: парный тест (`bootstrap_paired`, `delong_paired`) допустим только для групп с одними и теми же снимками.

## Регистрация имени в коде (эскиз)

```python
data_blocks = NameRegistry("data block")

@data_blocks.register("png_classification_cohort")
@dataclass(frozen=True)
class PngClassificationCohortDataConfig(DataConfig):
    image_format: str
    datasets: dict[str, DatasetRef]


harmonization_methods = NameRegistry("harmonization method")

@harmonization_methods.register("none")
@dataclass(frozen=True)
class NoneHarmonizationMethod:
    pass
```

Для нового варианта блока рядом пишется новый класс, например `DicomClassificationCohortDataConfig(DataConfig)`, с `register("dicom_classification_cohort")`; он реализует абстрактные методы своего типа блока. Для нового метода гармонизации рядом пишется класс его параметров с окончанием `…HarmonizationMethod` и `register("<имя>")`. Остальной код не меняется.

## Полный пример конфига (эксперимент 1)

Значения обучения взяты из ноутбука `nb_model_training.ipynb`. Синтаксис YAML проверен.

```yaml
name: a1_e1_pean_tiny
description: >
  Статья 1, эксперимент 1. Определяется ли домен съёмки (DIRECT 110 kVp
  или SCINTILLATOR 120 kVp) по PNG-снимку здоровых пациентов в проекции PA.

seeds:
  dataset:
    main: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
  training: [42]

data:
  block_name: png_classification_cohort
  image_format: png
  datasets:
    main:
      dataset: d110_s120_PA_acquisition_parameters_detection
      task: domain-detection
      dataset_version: v1.0.0

harmonization:
  block_name: no_harmonization
  method: none

training:
  block_name: png_pean_binary_classification
  train_on:    [{data: main, parts: [training]}]
  validate_on: [{data: main, parts: [validation]}]
  model:
    name: pean_tiny
    weights: scratch
    in_channels: 3
    aggregation: gap
    evidence_threshold: 0.5
  batch_size: 32
  balance_classes: true
  augmentation: []
  input_normalization: none
  optimizer:
    name: adam
    learning_rate: 0.001
    weight_decay: 0.0
  scheduler:
    name: reduce_on_plateau
    factor: 0.5
    patience: 5
    min_lr: 1.0e-6
  loss:
    pos_weight: none
  max_epochs: 1000
  stopping:
    monitor: val_loss
    patience: 25

performance:
  block_name: logits

report:
  block_name: png_binary_classification
  type: experiment
  groups:
    validation:  {data: main, parts: [validation], where: {}}
    test:        {data: main, parts: [test], where: {}}
    test_female: {data: main, parts: [test], where: {sex: F}}
    test_male:   {data: main, parts: [test], where: {sex: M}}
  threshold: {rule: youden, chosen_on: validation}
  ci: {n_resamples: 2000, level: 0.95}
  sections:
    - name: passport
    - name: overall
      groups: [test]
      metrics: [auc, pr_auc, sensitivity, specificity, balanced_accuracy, f1, mcc]
      plots: [roc, pr_curve, confusion_matrix, logit_histogram]
    - name: subgroups
      groups: [test]
      by: [[sex], [age_group]]
      age_groups: [[18, 39], [40, 59], [60, 79], [80, 91]]
      min_group_size: 30
      metrics: [auc, sensitivity, specificity, balanced_accuracy]
      plots: [forest]
    - name: comparisons
      correction: none
      effect_size: rank_biserial_paired
      items:
        - {a: test_female, b: test_male, metric: auc, test: wilcoxon}
```

## Что ещё не определено

Всё, что ниже, отложено намеренно и не мешает чтению конфига. Подробнее: `work_notes/config_summary.md`, «Открыто»; общий список вопросов: `work_notes/experiment_config.md`.

- Блок гармонизации с настоящими методами (вопрос 8): общая запись решена 2026-12-04 (копии выборки, `apply` с `fit_on` и `apply_to`); не определены параметры методов, отбор по метке для эксперимента 4 и окончательное имя варианта. Пока есть только заглушка `none`.
- Парное сравнение экспериментов на одной выборке с одними сидами (X-2 в `critical_issues.md`, вместе с S-7).
