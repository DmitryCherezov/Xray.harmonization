# Чтение конфига эксперимента

Версия: 2026-11-14, четвёртая правка (первая версия: 2026-11-09, переписано 2026-11-13). Статус: дизайн, кода ещё нет.

Как конфиг эксперимента читается, проверяется и превращается в объекты, с которыми работает `ExperimentManager`. Здесь только схема: пять диаграмм и пояснения к ним. Решения, их причины и таблицы допустимых значений записаны в `work_notes/config_summary.md`. Версия от 2026-11-14 учитывает обзоры от 13 и 14 ноября; разбор первых трёх кругов лежит в `work_notes/config_critics_response.md`.

## Основные правила

1. В конфиге пять блоков: `data`, `harmonization`, `training`, `performance`, `report`. Любой блок может отсутствовать. Если блока нет, его шаг не выполняется.
2. У каждого блока есть версия. Версия блока описывает и набор параметров блока, и код, который эти параметры исполняет. По версии `BlockRegistry` выдаёт класс параметров, который читает и проверяет свою секцию. Как по той же версии выбирается реализация шага, будет показано на диаграмме выполнения эксперимента. Новая версия добавляется рядом со старой, старые конфиги продолжают читаться.
3. Внутри блока варианты выбираются по имени. Реестров по имени четыре, они независимы и используют один класс `NameRegistry`: методы гармонизации, аугментации, виды отчёта, разделы отчёта. Имя, как и версия, выбирает и класс параметров, и реализацию.
4. Умолчаний нет. Каждый параметр пишется явно, пропуск даёт ошибку. Лишние ключи отвергаются. Параметр, который к выбранному варианту не относится, писать нельзя.
5. «Выключено» пишется явно: словом `none` для обычных параметров и пустым списком `[]` для списков. Слово `none` в YAML является обычной строкой. Пустое значение YAML (`null`, `~` или ничего после двоеточия) парсер отвергает как пропущенный параметр.
6. Конфиг хранит только имена, не зависящие от машины, и читается без локальных папок. Локальные папки (`MachineFolders`, четыре папки) задаёт пользователь, их получает `ExperimentManager` и передаёт в методы конфига `RunConfig.resolve_paths` и `ExperimentConfig.resolve_report_paths`. Код склейки путей находится в классах конфига. В сохраняемый конфиг запуска пишутся только имена; фактические пути сохраняются отдельной записью (`ResolvedPaths`), её печатает паспорт отчёта.
7. В конфиге два списка сидов. Конфиг эксперимента разворачивается в запуски, по одному на пару сидов. У каждого запуска свой сохранённый конфиг (`RunConfig`).
8. Проверки трёх видов: структурные, межблочные и проверки на машине. Проверка, которой нужен диск, выполняется только на машине.

## Диаграмма 1. Классы чтения конфига

```mermaid
classDiagram
    direction TB

    class ConfigParser {
        -block_registries: dict~str, BlockRegistry~
        +parse(path: Path) ExperimentConfig
        -_read_yaml(path: Path) dict
        -_check_top_level(raw: dict) None
        -_parse_block(name: str, section: dict) BlockConfig
    }

    class BlockRegistry {
        +block_name: str
        -_versions: dict~str, type~
        +register(version: str) decorator
        +get(version: str) type
        +available_versions() list~str~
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
        +version: str
        +from_dict(section: dict) BlockConfig$
        +to_dict() dict
    }

    class DataConfig {
        <<abstract>>
    }
    class HarmonizationConfig {
        <<abstract>>
    }
    class TrainingConfig {
        <<abstract>>
    }
    class PerformanceConfig {
        <<abstract>>
    }
    class ReportConfig {
        <<abstract>>
    }

    class DataConfigV1
    class HarmonizationConfigV1
    class TrainingConfigV1
    class PerformanceConfigV1
    class ReportConfigV1

    class SeedsConfig {
        +dataset: list~int~
        +training: list~int~
    }

    class ExperimentConfig {
        +name: str
        +description: str
        +seeds: SeedsConfig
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
        +dataset_seed: int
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
        +to_dict() dict
    }

    class ReportPaths {
        +report_folder: Path
        +database_file: Path
        +experiment_folders: dict~str, Path~
        +to_dict() dict
    }

    class ExperimentManager

    ConfigParser o-- "5" BlockRegistry : по одному на блок
    ConfigParser ..> ExperimentConfig : создаёт и проверяет
    BlockRegistry ..> BlockConfig : хранит классы версий
    BlockConfig <|-- DataConfig
    BlockConfig <|-- HarmonizationConfig
    BlockConfig <|-- TrainingConfig
    BlockConfig <|-- PerformanceConfig
    BlockConfig <|-- ReportConfig
    DataConfig <|-- DataConfigV1
    HarmonizationConfig <|-- HarmonizationConfigV1
    TrainingConfig <|-- TrainingConfigV1
    PerformanceConfig <|-- PerformanceConfigV1
    ReportConfig <|-- ReportConfigV1
    HarmonizationConfigV1 ..> "1" NameRegistry : методы гармонизации
    TrainingConfigV1 ..> "1" NameRegistry : аугментации
    ReportConfigV1 ..> "2" NameRegistry : виды отчёта, разделы отчёта
    ExperimentConfig *-- "1" SeedsConfig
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
    RunConfig ..> ResolvedPaths : склеивает пути
    ExperimentConfig ..> MachineFolders : получает папки
    ExperimentConfig ..> ReportPaths : склеивает пути отчёта
    ExperimentManager --> ExperimentConfig : получает
    ExperimentManager --> MachineFolders : получает и передаёт
    ExperimentManager ..> RunConfig : выполняет и сохраняет

    note for BlockRegistry "по версии выбирается и класс параметров,<br/>и реализация шага; реализация показана<br/>на диаграмме выполнения эксперимента"
```

Пояснения:
- Между `BlockConfig` и классами версий стоят пять абстрактных типов блоков. Поля `ExperimentConfig` и `RunConfig` привязаны к типу блока, а не к версии, поэтому с появлением `DataConfigV2` они не меняются.
- Каждый блок может отсутствовать: тип поля `<тип блока> | None`, кратность связи «0..1».
- Экземпляров `BlockRegistry` пять, по одному на блок. Экземпляров `NameRegistry` четыре, они независимы: `HarmonizationConfigV1` обращается к одному (методы гармонизации), `TrainingConfigV1` к одному (аугментации), `ReportConfigV1` к двум (виды отчёта и разделы отчёта).
- `ExperimentManager` на диаграмме 1 показан только как получатель конфига и локальных папок. Порядок его вызовов показан на диаграмме 5. Не определено его внутреннее устройство: как внутри запуска выполняются пять шагов.
- Пути одного запуска собирает `RunConfig.resolve_paths` (объект `ResolvedPaths`), пути отчёта вне запуска собирает `ExperimentConfig.resolve_report_paths` (объект `ReportPaths`).

Локальные папки и папка результатов:

Локальные папки задаёт пользователь в ноутбуке перед запуском и передаёт в `ExperimentManager`. Их четыре:

| Поле `MachineFolders` | Что лежит | Пример на текущей машине |
|---|---|---|
| `datasets_root` | подготовленные выборки; конкретная выборка находится внутри по имени, задаче, версии и сиду | `E:\004.cohorts\Xray-Harmonization` |
| `database_file` | файл базы данных; из неё отчёт берёт пол, расу и возраст | `E:\003.DataBase\001.Xray-Harmonization\mimic-iv-v3.1.db` |
| `pretrained_root` | модели, сделанные не нашими запусками: начальные веса для обучения (например, ImageNet) и внешние обученные модели для проверки | пока нет |
| `results_root` | всё, что создают запуски и отчёты | пока нет |

Исходные данные (MIMIC-IV, MIMIC-CXR, JPG) эксперимент не читает: они нужны только подготовке выборок, их пути остаются в `config/default.yaml` и в `MachineFolders` не входят.

Структура папки результатов:

```
results/
  <эксперимент>/
    <запуск, например dataset_03_training_42>/
      config.yaml          конфиг запуска (RunConfig)
      paths.yaml           фактические пути (ResolvedPaths)
      model/               обученная модель
      outputs/             logits по каждому снимку
      logs/                журналы обучения (TensorBoard)
      report/              отчёт по запуску (single_run)
    report/                отчёт по эксперименту (experiment)
  <сравнение>/
    report/                сравнительный отчёт (comparison)
```

Модель, её выходы и конфиг, с которым она получена, лежат в одной папке запуска и не могут разойтись. Сравнительный отчёт находит чужой эксперимент по имени. Гармонизированные снимки считаются на лету и не сохраняются.

Поля `ResolvedPaths`:

| Поле | Что это | Когда есть | Вход или выход |
|---|---|---|---|
| `run_folder` | папка запуска | всегда | выход: её создаёт запуск |
| `dataset_folders` | папки выборок с нужным сидом разбиения | есть блок данных | вход |
| `database_file` | файл базы данных | есть блок отчёта | вход |
| `weights_file` | предобученные начальные веса для обучения | есть блок обучения и веса не `scratch` | вход |
| `trained_model_file` | модель своего запуска: её сохраняет блок обучения и читает блок производительности | есть блок обучения | выход: файл создаёт запуск |
| `model_file` | модель, взятая по ссылке: из другого эксперимента или внешняя | блока обучения нет, а блок производительности есть | вход |

Правило: `ResolvedPaths` содержит каждый путь, который запуск читает или пишет, и для каждого пути известно, вход это или выход. Проверки на машине относятся только ко входам. Таблица описывает пути одного запуска. Пути для отчёта, который строится вне запуска, собирает `ExperimentConfig.resolve_report_paths` в объект `ReportPaths`.

Откуда берутся файлы: `dataset_folders` из `datasets_root`; `database_file` из одноимённого поля `MachineFolders`; `weights_file` и внешняя модель в `model_file` из `pretrained_root`; модель другого эксперимента в `model_file`, `run_folder` и `trained_model_file` из `results_root`.

Поля `ReportPaths`:

| Поле | Что это |
|---|---|
| `report_folder` | куда сохраняется отчёт: папка `report` эксперимента или сравнения |
| `database_file` | файл базы данных |
| `experiment_folders` | папки экспериментов, результаты которых читает отчёт: для `experiment` одна (свой эксперимент), для `comparison` по одной на каждое короткое имя из `experiments` |

## Диаграмма 2. Состав блоков данных и обучения

```mermaid
classDiagram
    direction LR

    class DataConfigV1 {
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
    class TrainingConfigV1 {
        +train_on: list~DataSelection~
        +validate_on: list~DataSelection~
        +model: ModelConfig
        +batch_size: int
        +balance_classes: bool
        +augmentation: list~AugmentationConfig~
        +input_normalization: InputNormalization
        +optimizer: OptimizerConfig
        +scheduler: SchedulerConfig
        +loss: LossConfig
        +max_epochs: int
        +stopping: StoppingConfig
    }
    class AugmentationConfig {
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
        +gamma: float
    }
    class LossConfig {
        +pos_weight: float | None
    }
    class StoppingConfig {
        +monitor: str
        +patience: int | None
    }


    DataConfigV1 *-- "1..*" DatasetRef : под короткими именами
    TrainingConfigV1 *-- "1..*" DataSelection : train_on
    TrainingConfigV1 *-- "0..*" DataSelection : validate_on
    DataSelection ..> DatasetRef : ссылка по имени
    TrainingConfigV1 *-- "0..*" AugmentationConfig : augmentation
    AugmentationConfig <|-- Rotate90Augmentation
    AugmentationConfig <|-- FlipAugmentation
    TrainingConfigV1 *-- ModelConfig
    TrainingConfigV1 *-- InputNormalization
    TrainingConfigV1 *-- OptimizerConfig
    TrainingConfigV1 *-- SchedulerConfig
    TrainingConfigV1 *-- LossConfig
    TrainingConfigV1 *-- StoppingConfig
```

## Диаграмма 3. Состав блоков гармонизации, производительности и отчёта

```mermaid
classDiagram
    direction LR

    class HarmonizationConfigV1 {
        +method: str
    }
    class NameRegistry {
        класс с диаграммы 1
    }

    class PerformanceConfigV1 {
        +model: ModelSource | None
    }
    class ModelSource {
        +kind: str
        +name: str
    }

    class ReportConfigV1 {
        +type: str
        +experiments: dict~str, str~ | None
        +groups: dict~str, GroupConfig~
        +threshold: ThresholdConfig
        +ci: CIConfig
        +sections: list~SectionConfig~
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
        +chosen_on: str
    }
    class CIConfig {
        +n_resamples: int
        +level: float
    }
    class SectionConfig {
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
        +age_groups: list~int~ | None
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

    HarmonizationConfigV1 ..> "1" NameRegistry : методы гармонизации
    ReportConfigV1 ..> "2" NameRegistry : виды отчёта, разделы отчёта
    PerformanceConfigV1 *-- "0..1" ModelSource : только без блока обучения
    ReportConfigV1 *-- "0..*" GroupConfig : по тегам
    ReportConfigV1 *-- ThresholdConfig
    ReportConfigV1 *-- CIConfig
    ReportConfigV1 *-- "1..*" SectionConfig
    GroupConfig ..> DatasetRef : ссылка по имени
    ThresholdConfig ..> GroupConfig : тег группы
    SectionConfig <|-- PassportSection
    SectionConfig <|-- OverallSection
    SectionConfig <|-- SubgroupsSection
    SectionConfig <|-- ComparisonsSection
    OverallSection ..> GroupConfig : теги групп
    SubgroupsSection ..> GroupConfig : теги групп
    ComparisonsSection *-- "1..*" ComparisonItem
    ComparisonItem ..> GroupConfig : теги a и b

    note for HarmonizationConfigV1 "заглушка: пока есть только method = none"
    note for GroupConfig "поле experiment пишется<br/>только в отчёте вида comparison"
    note for ReportConfigV1 "список experiments пишется<br/>только в отчёте вида comparison"
```

Пояснения:
- `NameRegistry` и `DatasetRef` показаны без полей: это классы с диаграмм 1 и 2.
- Блок гармонизации пока является заглушкой с единственным методом `none`. С первым настоящим методом блок расширится: имя метода, параметры метода (класс из реестра), по каким данным оцениваются параметры, к каким частям метод применяется.
- Поле `experiment` у группы и список `experiments` у отчёта нужны отчёту вида `comparison`: в его конфиге нет блока данных, поэтому группа называет эксперимент, из сохранённых результатов которого берутся данные. Имя выборки тогда ищется в блоке данных сохранённого конфига этого эксперимента. В остальных видах отчёта писать их нельзя. На диаграмме у каждого из двух полей своя заметка.
- В разделе `comparisons` поле `effect_size` задаёт размер эффекта (`cliffs_delta`), а допустимые тесты зависят от вида отчёта; см. «Сравнение экспериментов».

Источник модели (`ModelSource`):

| Поле | Смысл | Значения |
|---|---|---|
| `kind` | откуда модель | `experiment`, `external` |
| `name` | имя эксперимента или внешней модели | строка |

Запись в конфиге: `model: {kind: experiment, name: a1_e2_effusion_A}`. Указать оба источника сразу при такой записи нельзя, отдельная проверка не нужна.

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
| `InputNormalization.mean`, `std` | `list[float] \| None`; в объекте `None` только при `kind = "none"` | пишутся, только когда нормализация задана числами |
| `PerformanceConfigV1.model` | `ModelSource \| None` | не пишется, если есть блок обучения |
| `ThresholdConfig.value` | `float \| None` | не пишется, если `rule` не `fixed` |
| `SubgroupsSection.age_groups` | `list[int] \| None` | не пишется, если в `by` нет `age_group` |
| `ReportConfigV1.experiments` | `dict[str, str] \| None` | в отчёте `comparison` обязательно; в остальных видах писать нельзя |
| `GroupConfig.experiment` | `str \| None` | в отчёте `comparison` обязательно; в остальных видах писать нельзя |

Списки всегда имеют тип списка, «нет» пишется пустым списком: `validate_on: []` (нет проверочных данных, тогда `stopping.monitor: none`), `augmentation: []`.

Допустимые значения `ComparisonItem.test` зависят от вида отчёта: в `single_run` тест считается перевыборкой пациентов (`bootstrap_unpaired`, `bootstrap_paired`); в `experiment` и `comparison` тест считается по запускам (`mann_whitney`, `welch_t`).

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
| `rotate90` | `angles` | углы, из которых случайно выбирается поворот | подмножество `[0, 90, 180, 270]` |
| `flip` | `direction` | направление отражения | `horizontal`, `vertical` |
| `flip` | `probability` | вероятность отражения | от 0 до 1 |

Применяются только к обучающим данным. `[]` означает «без аугментаций». Повороты и отражения допустимы и в задаче определения домена, и в диагностических задачах.

Сравнение экспериментов:

Сравнение двух экспериментов всегда непарное. Номер сида у разных выборок ничего не гарантирует: сид 3 в D110 и сид 3 в S120 являются разными разбиениями разных пациентов, поэтому запуски в пары не ставятся.

Каждый запуск даёт одно значение метрики. Сравниваются два набора таких значений, по одному на эксперимент:
1. Разница средних с доверительным интервалом; интервал считается перевыборкой запусков.
2. p-значение: тест Манна–Уитни (`mann_whitney`, не требует нормальности) или t-тест Уэлча (`welch_t`).
3. Размер эффекта: дельта Клиффа (`cliffs_delta`), доля пар «запуск X — запуск Y» в пользу одного из экспериментов.

В отчёте указывается ограничение: разбиения сделаны из одних и тех же пациентов, запуски не вполне независимы, поэтому p-значение несколько оптимистично.

Сравнение задаётся тем же разделом `comparisons`: группы указывают эксперимент, выборку и части, а пункт сравнения называет две группы, метрику и тест. Пример:

```yaml
report:
  version: v1
  type: comparison
  experiments: {x: a1_e2_effusion_A, y: a1_e3_effusion_B_to_A_quantile}
  groups:
    x_test: {experiment: x, data: B, parts: [test], where: {}}
    y_test: {experiment: y, data: B, parts: [test], where: {}}
  threshold: {rule: youden, chosen_on: x_test}
  ci: {n_resamples: 2000, level: 0.95}
  sections:
    - name: passport
    - name: comparisons
      correction: none
      effect_size: cliffs_delta
      items:
        - {a: x_test, b: y_test, metric: auc, test: mann_whitney}
```

Вид таблиц:
- отчёт `experiment`: строка на каждый запуск (метрика и её доверительный интервал), столбцы — метрики, внизу сводка: среднее ± стандартное отклонение, минимум, максимум;
- отчёт `comparison`: для каждого эксперимента такая же таблица по запускам со сводкой, затем строка сравнения: среднее в первом эксперименте, во втором, разница с интервалом, p-значение, размер эффекта.

Не показано на диаграммах: параметры настоящих методов гармонизации (пока есть только заглушка `none`).

## Диаграмма 4. Последовательность: чтение конфига

```mermaid
sequenceDiagram
    actor U as Ноутбук или скрипт
    participant P as ConfigParser
    participant R as BlockRegistry блока
    participant C as Класс версии блока
    participant N as NameRegistry
    participant E as ExperimentConfig

    U->>P: parse("a1_e1.yaml")
    P->>P: _read_yaml()
    P->>P: _check_top_level()
    Note over P: name, description и seeds обязательны,<br/>лишние ключи дают ошибку
    loop для каждого блока, который есть в файле (блок, которого нет, пропускается)
        P->>R: get(section["version"])
        alt версия зарегистрирована
            R-->>P: класс версии, напр. TrainingConfigV1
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
        else версии нет
            R-->>P: ошибка "версия v2 не найдена, есть: v1"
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
    E-->>M: список RunConfig, по одному на пару сидов (у отчёта comparison список пуст)
    loop для каждого RunConfig, до начала первого запуска
        M->>R: resolve_paths(machine)
        R-->>M: ResolvedPaths
        M->>R: check_on_machine(paths)
        R-->>M: файлы на месте либо ошибка с описанием
    end
    opt есть отчёт вне запуска (вид experiment или comparison)
        M->>E: resolve_report_paths(machine)
        E-->>M: ReportPaths
        M->>E: check_report_on_machine(paths)
        E-->>M: файлы на месте либо ошибка с описанием
    end
    loop для каждого RunConfig
        alt папки запуска нет
            M->>M: выполнить запуск
            M->>M: сохранить RunConfig.to_dict() и ResolvedPaths.to_dict()
        else папка есть, конфиг запуска совпадает
            M->>M: пропустить запуск
        else папка есть, конфиг запуска отличается
            M-->>U: ошибка "смените имя эксперимента"
        end
    end
    opt есть отчёт вне запуска (вид experiment или comparison)
        M->>M: построить отчёт и сохранить его в ReportPaths.report_folder
    end
```

Когда строится отчёт. Шаги данных, гармонизации, обучения и производительности выполняются в каждом запуске. Отчёт вида `single_run` тоже строится в каждом запуске. Отчёт вида `experiment` строится один раз, после всех запусков эксперимента. Отчёт вида `comparison` запусков не имеет: он читает сохранённые результаты других экспериментов.

Как `RunConfig` передаётся в пять шагов выполнения, здесь не показано: это содержание будущей диаграммы выполнения эксперимента.

## Проверки

| Вид | Что проверяется | Кто выполняет | Нужен диск |
|---|---|---|---|
| 1. Структурные | внутри одной секции: обязательные параметры на месте, лишних ключей нет, значения допустимы, условные параметры согласованы, пустое значение YAML отвергается | `ConfigParser._check_top_level` для верхнего уровня; `from_dict` класса версии для блока | нет |
| 2. Межблочные | согласованность блоков между собой | `ExperimentConfig.check_consistency()`; парсер вызывает его после сборки объекта | нет |
| 3. На машине | существование и содержимое файлов | проверки запуска: `RunConfig.check_on_machine(paths)`; проверки отчёта, который строится вне запуска: `ExperimentConfig.check_report_on_machine(paths)`; оба вызывает `ExperimentManager` | да |

К структурным проверкам относится и правило для полей сравнительного отчёта. В отчёте `comparison` список `experiments` и поле `experiment` у каждой группы обязательны; в остальных видах отчёта писать их нельзя. Запрет следует из общего правила «лишние ключи отвергаются».

Межблочные проверки, полный список:
1. Сочетание блоков допустимо: блоки обучения и производительности требуют блока данных; отчёт видов `single_run` и `experiment`, в котором есть группы, тоже требует блока данных.
2. Модель задана ровно одним способом: если есть блок производительности, то либо есть блок обучения, либо задан `performance.model`.
3. Каждое имя выборки в `train_on`, `validate_on` и в группах отчёта есть в `data.datasets`. К группам отчёта вида `comparison` эта проверка не применяется: у них задано поле `experiment`, и имя выборки проверяется на машине (проверка на машине 6).
4. Части из `validate_on` не входят в `train_on`. Если проверочных данных нет (`validate_on: []`), то `stopping.monitor: none`.
5. Для выбранной архитектуры существует выбранный набор весов. Проверяется по каталогу моделей, без диска.
6. Ссылки внутри отчёта целы: каждый тег в разделах отчёта и в `threshold.chosen_on` есть в `report.groups`; в отчёте `comparison` поле `experiment` каждой группы называет короткое имя из списка `experiments`.

Проверки на машине, полный список:
1. Формат изображений и названия частей совпадают с сертификатом выборки; нужные сиды разбиения в выборке есть.
2. Файл предобученных весов существует, если веса не `scratch`.
3. Запуск, из которого берётся модель, существует и содержит файл модели, если модель задана ссылкой.
4. Файл базы данных существует, если в конфиге есть блок отчёта. Нужна и отчёту, который строится вне запуска.
5. Если блока производительности в конфиге нет, а отчёт есть, сохранённые выходы уже лежат на диске.
6. Для группы, которая ссылается на другой эксперимент: его сохранённые результаты существуют, и имя выборки есть в блоке данных его сохранённого конфига. Нужна только отчёту, который строится вне запуска: такие группы есть лишь в отчёте `comparison`.

Проверки на машине выполняются для всех запусков до начала первого. Тогда ошибка в пути обнаруживается сразу, а не после нескольких часов обучения.

Кто выполняет проверки на машине. Проверки 1 … 5 относятся к запуску, их выполняет `RunConfig.check_on_machine`. Отчёту, который строится вне запуска (виды `experiment` и `comparison`), нужны проверки 4 и 6; их выполняет `ExperimentConfig.check_report_on_machine`, так как у отчёта `comparison` запусков нет. Обе проверки на машине вызывает `ExperimentManager` до начала первого запуска. Готовые выходы своих запусков отчёт `experiment` перед стартом не проверяет: их создадут сами запуски.

Правило для будущих правок: проверка, которой нужен диск, не попадает в `check_consistency()`. Если проверка состоит из двух половин, она разносится по двум спискам. Пример: «блоки обучения и производительности требуют блока данных» стоит в межблочных проверках, а «отчёту без блока производительности нужны готовые выходы на диске» в проверках на машине.

При расчёте отчёта проверяется ещё одно: парный тест допустим только для групп с одними и теми же снимками.

## Регистрация версии и имени в коде (эскиз)

```python
data_registry = BlockRegistry("data")

@data_registry.register("v1")
@dataclass(frozen=True)
class DataConfigV1(DataConfig):
    image_format: str
    datasets: dict[str, DatasetRef]


harmonization_methods = NameRegistry("harmonization method")

@harmonization_methods.register("none")
@dataclass(frozen=True)
class NoHarmonization:
    pass
```

Для новой версии блока рядом пишется `DataConfigV2(DataConfig)` с `register("v2")`. Для нового метода гармонизации рядом пишется класс его параметров с `register("<имя>")`. Остальной код не меняется.

## Полный пример конфига (эксперимент 1)

Значения обучения взяты из ноутбука `nb_model_training.ipynb`. Синтаксис YAML проверен.

```yaml
name: a1_e1_pean_tiny
description: >
  Статья 1, эксперимент 1. Определяется ли домен съёмки (DIRECT 110 kVp
  или SCINTILLATOR 120 kVp) по PNG-снимку здоровых пациентов в проекции PA.

seeds:
  dataset: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
  training: [42]

data:
  version: v1
  image_format: png
  datasets:
    main:
      dataset: d110_s120_PA_acquisition_parameters_detection
      task: ap-detection
      dataset_version: v1.0.0

harmonization:
  version: v1
  method: none

training:
  version: v1
  train_on:    [{data: main, parts: [training]}]
  validate_on: [{data: main, parts: [validation]}]
  model:
    name: pean_tiny
    weights: scratch
    in_channels: 3
    aggregation: gap
    evidence_threshold: 0.5
  batch_size: 4
  balance_classes: true
  augmentation: []
  input_normalization: none
  optimizer:
    name: adam
    learning_rate: 0.001
    weight_decay: 0.0
  scheduler:
    gamma: 0.99
  loss:
    pos_weight: none
  max_epochs: 1000
  stopping:
    monitor: val_loss
    patience: 25

performance:
  version: v1

report:
  version: v1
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
      age_groups: [18, 40, 60, 80]
      min_group_size: 30
      metrics: [auc, sensitivity, specificity, balanced_accuracy]
      plots: [forest]
    - name: comparisons
      correction: none
      items:
        - {a: test_female, b: test_male, metric: auc, test: bootstrap_unpaired}
```

## Что ещё не определено

Всё, что ниже, отложено намеренно и не мешает чтению конфига.

- Как реестр версий хранит реализацию шага: одна запись с классом параметров и классом шага или два реестра с общим ключом. Определяется в диаграмме выполнения эксперимента вместе с внутренним устройством `ExperimentManager`: как внутри запуска выполняются пять шагов. Порядок его вызовов уже показан на диаграмме 5.
- Параметры настоящих методов гармонизации: пока есть только заглушка `none`.
