# Experiment Configuration Manual

How to describe and run an experiment with a YAML config. Reports are described separately in [reports_manual.md](reports_manual.md).

**Contents**

1. [General concepts](#1-general-concepts)
2. [Quick start](#2-quick-start)
3. [Rules of the file format](#3-rules-of-the-file-format)
4. [Top level: `name`, `description`, `seeds`](#4-top-level-name-description-seeds)
5. [Block `data`](#5-block-data)
6. [Block `harmonization`](#6-block-harmonization)
7. [Block `training`](#7-block-training)
8. [Block `performance`](#8-block-performance)
9. [Block `report`](#9-block-report)
10. [Rules that connect the blocks](#10-rules-that-connect-the-blocks)
11. [Running an experiment](#11-running-an-experiment)
12. [Results folder](#12-results-folder)
13. [Recipes](#13-recipes)
14. [Common errors](#14-common-errors)
15. [Current limitations](#15-current-limitations)
16. [Extending the format](#16-extending-the-format)

## 1. General concepts

**One config = one experiment.** All experiments use the same code and differ only in which blocks are present and how they are set.

**Experiment and run.** A *run* is one execution of the experiment with one set of seeds. The config lists the seeds, and the code expands them into runs. A separate config per seed is not needed. A different architecture is a different experiment with a different name.

**Five blocks**, always executed in this order:

| Block | What it does | If absent |
|---|---|---|
| `data` | names the prepared datasets to read | the config is a report on finished experiments |
| `harmonization` | transforms the images | images are used as they are |
| `training` | trains the model | an existing model is evaluated |
| `performance` | applies the model, saves one logit per image | no outputs are saved |
| `report` | computes metrics, tables, figures and the PDF | no report |

**Block variants.** Every block has a `block_name`, which selects both the set of parameters and the code that executes them.

**What is outside the config:**

| What | Where it is set |
|---|---|
| Image selection, PNG conversion, splits, demographics | before the experiment, in `nb_datasplit.ipynb` |
| Folders of this computer | `ROOTS` in the notebook and `config/default.yaml` |
| GPU, number of workers, evaluation batch size | `MachineResources` in the notebook |

A config contains only names and no paths, so the same file works on any computer.

**Metrics are computed from saved outputs.** `performance` stores a logit for every image, so a report can be rebuilt or changed later without retraining.

## 2. Quick start

1. Prepare the datasets (`nb_datasplit.ipynb`).
2. Copy an existing config from `experiment_configs/` and give it a new `name`.
3. Check that it can be read. This needs neither data nor a GPU:

```python
from experiment_management.config import ConfigParser

config = ConfigParser().parse("experiment_configs/a1_e1_pean_tiny.yaml")
for run in config.expand_runs():
    print(run.run_id())        # dataset_main-001_training_042, ...
```

4. Do a dry run with the training stub (section 7.8): it checks data, outputs and the report without training.
5. Run the experiment (section 11).

Configs provided:

| File | Purpose |
|---|---|
| `a1_e1_pean_tiny.yaml` | domain detection with `pean_tiny`, 10 splits |
| `a1_e1_pean_tiny_smoke.yaml` | the same with the training stub, 3 splits |

## 3. Rules of the file format

- **No defaults.** Every parameter of the chosen variant must be written. A missing parameter is an error.
- **No extra keys.** A parameter that does not apply to the chosen option is an error too. For example, `momentum` with `adam`, or `top_k` with `gap`.
- **"Off" is written explicitly:** `none` for a parameter, `[]` for a list, `{}` for a condition. An empty YAML value (`null`, `~`, or nothing after the colon) is rejected.
- Numbers must be finite. Write exponents with a decimal point: `1.0e-6`. YAML reads `1e-6` as text.
- The file is saved in UTF-8. Repeated keys are rejected.
- The parser collects all the violations it finds and reports them together. Rules between blocks (section 10) are checked only when every block is correct by itself.

## 4. Top level: `name`, `description`, `seeds`

```yaml
name: a1_e1_pean_tiny
description: >
  Paper 1, experiment 1. Is the acquisition domain recoverable from a PNG image?
seeds:
  dataset:
    main: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
  training: [42]
```

| Parameter | Meaning | Allowed values |
|---|---|---|
| `name` | experiment name; becomes the results folder | lowercase letters, digits, `_`; up to 64 characters; not a reserved Windows name (`con`, `nul`, `com1`, ...) |
| `description` | purpose of the experiment, printed in the report | non-empty text |
| `seeds` | seeds of the runs | required if there is a `data` block, forbidden otherwise |
| `seeds.dataset.<short name>` | split seeds of the dataset; seed `3` is the folder `seed_3` | non-empty list of integers ≥ 0 |
| `seeds.training` | initial weights and image order | non-empty list of integers ≥ 0, no repeats |

**How runs are formed**

- Every dataset of the `data` block has its own list under its short name, and all lists have the same length.
- Run *i* takes the *i*-th seed of every list. Lists are paired by position, not combined in a grid.
- Each such set is combined with every training seed: number of runs = list length × number of training seeds.
- A seed may be repeated within a list, but two runs with the same set of seeds are not allowed.
- Seed 3 of dataset `A` and seed 3 of dataset `B` are unrelated splits of different patients.

A list can be extended later: finished runs are skipped and only new ones are computed.

> **`description` is part of the run config.** Changing it after the first run makes the code ask for a new experiment name.

## 5. Block `data`

Names the prepared datasets. It does not build or split them.

```yaml
data:
  block_name: png_classification_cohort
  image_format: png
  datasets:
    A: {dataset: d110_PA_pleural_effusion, task: pleural-effusion-d110, dataset_version: v1.0.0}
    B: {dataset: s120_PA_pleural_effusion, task: pleural-effusion-s120, dataset_version: v1.0.0}
```

| Parameter | Meaning | Allowed values |
|---|---|---|
| `block_name` | block variant | `png_classification_cohort` |
| `image_format` | how images are read | `png` |
| `datasets` | datasets under short names | one or more; a short name has only letters and digits |
| `datasets.<name>.dataset` | dataset name from its certificate | e.g. `d110_PA_pleural_effusion` |
| `datasets.<name>.task` | task folder | e.g. `pleural-effusion-d110` |
| `datasets.<name>.dataset_version` | version folder | e.g. `v1.0.0` |

All other blocks refer to a dataset by its short name. Do not change it after the first run: it is part of the run folder name. Two short names may not differ only in case (`A` and `a`).

The dataset is read from `<COHORTS_ROOT>/<task>/<dataset_version>/seed_<N>`. Each one has three parts: `training`, `validation` and `test`.

**Datasets defined in `nb_datasplit.ipynb`** (version `v1.0.0`, seeds 1–10):

| `dataset` | `task` | Label 0 / label 1 |
|---|---|---|
| `d110_s120_PA_acquisition_parameters_detection` | `domain-detection` | D110 / S120, healthy only |
| `d110_PA_atelectasis`, `s120_PA_atelectasis` | `atelectasis-d110`, `atelectasis-s120` | healthy / atelectasis |
| `d110_PA_cardiomegaly`, `s120_PA_cardiomegaly` | `cardiomegaly-d110`, `cardiomegaly-s120` | healthy / cardiomegaly or enlarged cardiomediastinum |
| `d110_PA_pleural_effusion`, `s120_PA_pleural_effusion` | `pleural-effusion-d110`, `pleural-effusion-s120` | healthy / pleural effusion |
| `d90_AP_<disease>` | `<disease>-d90` | the same for AP 90 kVp; for testing only, not part of the main analysis |

D110 = PA, DIRECT detector, 110 kVp. S120 = PA, SCINTILLATOR detector, 120 kVp.

**Dataset copy.** The same dataset may be listed twice under different short names (`B` and `Bqm`). This is intended for comparing original and harmonized images inside one experiment. Copies must have identical seed lists.

## 6. Block `harmonization`

```yaml
harmonization:
  block_name: no_harmonization
  method: none
```

| Parameter | Meaning | Allowed values |
|---|---|---|
| `block_name` | block variant | `no_harmonization` |
| `method` | harmonization method | `none` |

Only this stub exists now: images are passed unchanged. The variant with real methods (histogram matching, quantile mapping, optimal transport) is designed but not implemented.

## 7. Block `training`

Two variants: `png_pean_binary_classification` (real training) and `png_pean_untrained` (stub, section 7.8).

```yaml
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
  optimizer: {name: adam, learning_rate: 0.001, weight_decay: 0.0}
  scheduler: {name: reduce_on_plateau, factor: 0.5, patience: 5, min_lr: 1.0e-6}
  loss: {pos_weight: none}
  max_epochs: 1000
  stopping: {monitor: val_loss, patience: 25}
```

### 7.1 Training data

| Parameter | Meaning | Allowed values |
|---|---|---|
| `train_on` | images the model learns from | non-empty list of `{data, parts}` |
| `validate_on` | images used for early stopping and choosing the best epoch | list of `{data, parts}`; `[]` = none |
| `...data` | short dataset name | a key of `data.datasets` |
| `...parts` | parts of the dataset | non-empty list from `training`, `validation`, `test` |

- Every dataset in `validate_on` must also be in `train_on`: stopping on a domain the model does not learn from is forbidden.
- The same part of a dataset cannot be in both lists.
- With `validate_on: []`, `stopping.monitor` must be `none`.

### 7.2 Model

| Parameter | Meaning | Allowed values |
|---|---|---|
| `model.name` | architecture | see below |
| `model.weights` | initial weights | `scratch`; `imagenet` is accepted by the parser for ResNet-based models with `in_channels: 3`, but **cannot be run yet** |
| `model.in_channels` | input channels; the grayscale image is repeated | `1`, `3` |
| `model.aggregation` | how the evidence map becomes one score | `gap` (mean over the map), `topk` (mean of the largest values) |
| `model.top_k` | how many values `topk` averages | integer ≥ 1; only with `topk` |
| `model.evidence_threshold` | score at which the logit is 0 | number > 0 |

| Family | Names |
|---|---|
| PEAN | `pean_tiny` (50K parameters), `pean_small` (98K), `pean_medium` (200K), `pean_large` (500K), `pean_xlarge` (1M) |
| PEAN-ResNet | `pean_resnet18`, `pean_resnet34`, `pean_resnet50`, `pean_resnet101`, `pean_resnet152`, `pean_resnext50_32x4d`, `pean_resnext101_32x8d`, `pean_wide_resnet50_2`, `pean_wide_resnet101_2` |

Parameter counts are for `in_channels: 3`.

### 7.3 Batches and class balance

| Parameter | Meaning | Allowed values |
|---|---|---|
| `batch_size` | training batch size | integer ≥ 1 |
| `balance_classes` | show both classes equally often | `true`, `false` |

- `false`: every image is used once per epoch, in random order.
- `true`: random positive and negative images alternate. An epoch has 2 × (size of the larger class) images, drawn with replacement, so some repeat and some are not shown.

### 7.4 Augmentation

A list applied in the given order, to training images only. `[]` = none.

```yaml
augmentation:
  - {name: rotate90, angles: [0, 90, 180, 270]}
  - {name: flip, direction: horizontal, probability: 0.5}
```

| Name | Parameter | Meaning | Allowed values |
|---|---|---|---|
| `rotate90` | `angles` | the rotation angle is drawn from this list | non-empty subset of `0`, `90`, `180`, `270`, no repeats |
| `flip` | `direction` | flip direction | `horizontal`, `vertical` |
| `flip` | `probability` | flip probability | 0 to 1 |

Both only move pixels and do not change intensities, so they do not erase the intensity signature of a domain.

### 7.5 Input normalization

Images are read as numbers from 0 to 1. The same formula, (x − mean) / std, is then applied to all images.

| Value | Meaning |
|---|---|
| `none` | no normalization |
| `imagenet` | ImageNet mean and std; only with `in_channels: 3` |
| `{mean: [...], std: [...]}` | own values, one per input channel; `std` > 0 |

### 7.6 Optimization

| Parameter | Meaning | Allowed values |
|---|---|---|
| `optimizer.name` | optimizer | `adam`, `sgd` |
| `optimizer.learning_rate` | initial learning rate | > 0 |
| `optimizer.momentum` | momentum | 0 to 1; only with `sgd` |
| `optimizer.weight_decay` | L2 regularization | ≥ 0; `0.0` = none |
| `scheduler.name` | learning-rate schedule | `reduce_on_plateau`, `none` (constant) |
| `scheduler.factor` | multiplier of the learning rate on a plateau | between 0 and 1, exclusive |
| `scheduler.patience` | epochs without improvement to wait before reducing | integer ≥ 1, less than `stopping.patience` |
| `scheduler.min_lr` | lower limit of the learning rate | ≥ 0, less than `optimizer.learning_rate` |
| `loss.pos_weight` | weight of the positive class in the BCE loss | > 0 or `none` |

`factor`, `patience` and `min_lr` are written only with `reduce_on_plateau`. The scheduler watches the same metric as `stopping.monitor`, so it needs a monitor other than `none`.

### 7.7 Stopping and model selection

| Parameter | Meaning | Allowed values |
|---|---|---|
| `max_epochs` | maximum number of epochs | integer ≥ 1 |
| `stopping.monitor` | metric for early stopping **and** for choosing the best epoch | `val_loss` (lower is better), `val_auc` (higher is better), `none` |
| `stopping.patience` | epochs without improvement before stopping | integer ≥ 1; not written with `none` |

With `monitor: none` all `max_epochs` are trained and the last epoch is saved.

### 7.8 Training stub `png_pean_untrained`

Builds the model and saves its initial weights without training. Use it to test the pipeline in a short time. The AUC should be near 0.5, and the report is marked as untrained. The results have no scientific meaning.

It has only four parameters, with the same meaning as above: `train_on`, `validate_on`, `model`, `input_normalization`.

```yaml
training:
  block_name: png_pean_untrained
  train_on:    [{data: main, parts: [training]}]
  validate_on: [{data: main, parts: [validation]}]
  model: {name: pean_tiny, weights: scratch, in_channels: 3, aggregation: gap, evidence_threshold: 0.5}
  input_normalization: none
```

## 8. Block `performance`

Applies the model and saves one logit per image for **all** datasets of the `data` block and all their parts. Which of them enter the metrics is decided in the report.

```yaml
performance:
  block_name: logits
```

| Parameter | Meaning | Allowed values |
|---|---|---|
| `block_name` | block variant | `logits` |
| `model` | which existing model to apply | written only if there is **no** `training` block |
| `model.kind` | where the model comes from | `experiment`; `external` is accepted by the parser, but **cannot be run yet** |
| `model.name` | name of the source experiment, or file name of the external model | experiment name; for `external`, a file name without a path |

**Model from another experiment**

```yaml
performance:
  block_name: logits
  model: {kind: experiment, name: a1_e2_effusion_a}
```

Each run takes the model from the source run with the same seeds. For this:

- every dataset of the source experiment must be present under the same short name, with the same dataset, task, version and split seed;
- the training seed must be the same;
- additional datasets are allowed;
- the source experiment must have trained the model itself (it has a `training` block).

Architecture and normalization are taken from the source experiment.

**Patient check.** Each output row states whether the patient was seen in training or validation. The report excludes such patients from the metrics.

## 9. Block `report`

Computes metrics from the saved outputs. A minimal block:

```yaml
report:
  block_name: png_binary_classification
  type: experiment
  groups:
    validation: {data: main, parts: [validation], where: {}}
    test:       {data: main, parts: [test], where: {}}
  threshold: {rule: youden, chosen_on: validation}
  ci: {n_resamples: 2000, level: 0.95}
  sections:
    - name: passport
    - name: overall
      groups: [test]
      metrics: [auc, sensitivity, specificity]
      plots: [roc]
```

| Parameter | Meaning |
|---|---|
| `type` | `single_run`, `experiment` or `comparison` |
| `experiments` | finished experiments to read; only in a config without a `data` block |
| `groups` | named sets of images |
| `threshold` | how the decision threshold is chosen |
| `ci` | confidence-interval settings |
| `sections` | contents of the report; `passport` is mandatory |

All values, tests and output files are described in [reports_manual.md](reports_manual.md).

## 10. Rules that connect the blocks

| Rule | Why |
|---|---|
| `harmonization`, `training` and `performance` need `data` | there is nothing to process without it |
| A report on own runs needs `performance` | it reads the saved outputs |
| The model is given in exactly one way: a `training` block or `performance.model` | otherwise it is unclear which model is evaluated |
| Every short name used in other blocks exists in `data.datasets` and has seeds | references must be valid |
| `validate_on` uses only datasets from `train_on`, and other parts of them | no stopping on the target domain or on training data |
| The threshold group contains only the `validation` part, its dataset is in `train_on`, and the part itself is not | the threshold is chosen neither on another domain nor on training data |
| Copies of one dataset have the same seeds | before/after comparisons stay paired |
| An external model requires `threshold.rule: fixed` | its training data are unknown |
| A config without `data` contains only `report` and no `seeds` | it reads finished experiments |

## 11. Running an experiment

Use `nb_experiments.ipynb`, or the same code in a script started from the repository root (the folder with `pyproject.toml`):

```python
from experiment_management.config import ConfigParser, MachineFolders
from experiment_management.execution import ExperimentManager, MachineResources

ROOTS = {
    "datasets": r"E:\000.datasets",
    "database": r"E:\003.DataBase",
    "cohorts":  r"E:\004.cohorts",    # prepared datasets
    "results":  r"E:\005.results",    # created by the experiments
}

machine = MachineFolders.build("default", roots=ROOTS)
config = ConfigParser().parse("experiment_configs/a1_e1_pean_tiny.yaml")
resources = MachineResources(
    accelerator="gpu",       # cpu, gpu, cuda, mps
    devices=1,               # only 1 is allowed
    num_workers=4,
    eval_batch_size=64,
    log_every_n_steps=50,
)
summary = ExperimentManager(config, machine, resources).run()
```

`"default"` is the profile `config/default.yaml`. It stores paths relative to the roots, and `COHORTS_ROOT` in it points to the folder with prepared datasets.

**Selected steps.** `run(["training", "performance"])` executes only these blocks. `data` and `harmonization` are added automatically. A required step that is neither requested nor finished is an error.

**Before the first run** the code checks for all runs that the datasets, seeds and source models exist. If there is a report, it also checks the demographics files. If anything is missing, nothing starts.

**If a run fails,** the other runs continue. The failed ones are listed in `summary.failed`, and the error text is saved in their `status.yaml`.

**Starting again with the same config:**

| State of the run folder | What happens |
|---|---|
| does not exist | new run |
| all steps finished | skipped |
| unfinished, code unchanged | continues from the first unfinished step; interrupted training starts from the beginning |
| unfinished, code changed | error: delete the run folder or use a new experiment name |
| config differs | error: use a new experiment name |
| an output file is missing or was changed | error: check the folder and delete it yourself |

> **"Code" here means the whole git working copy**, including notebooks (also their saved outputs) and documentation. Commit your changes before a long experiment and do not edit files of the repository until it is finished. Otherwise an interrupted run cannot be continued.

The code never deletes a run folder.

## 12. Results folder

```
<results>/<experiment>/
  dataset_main-001_training_042/     one folder per run
    config.yaml                      config of this run
    paths.yaml                       actual paths
    provenance.yaml                  git commit, library versions, input hashes
    code.diff                        uncommitted changes, if any
    status.yaml                      state of every step
    model/model.ckpt                 best model
    model/patients.csv               patients seen in training and validation
    outputs/outputs.csv              one logit per image
    logs/                            TensorBoard and CSV metrics per epoch
    report/                          only with type: single_run
  report/                            only with type: experiment
```

The run folder name contains the split seed of every dataset, in alphabetical order of short names, and then the training seed: `dataset_A-003_B-007_training_042`.

Columns of `outputs.csv`: `patient_id`, `study_id`, `image_id`, `file`, `dataset`, `part`, `label`, `logit`, `patient_seen` (`training`, `validation`, `unseen`, or `NA` if unknown).

## 13. Recipes

### 13.1 Train on domain A, test on A and B

```yaml
name: a1_e2_effusion_a
description: Pleural effusion. Model trained on D110 (A), tested on D110 and S120 (B).

seeds:
  dataset:
    A: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    B: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
  training: [42]

data:
  block_name: png_classification_cohort
  image_format: png
  datasets:
    A: {dataset: d110_PA_pleural_effusion, task: pleural-effusion-d110, dataset_version: v1.0.0}
    B: {dataset: s120_PA_pleural_effusion, task: pleural-effusion-s120, dataset_version: v1.0.0}

harmonization:
  block_name: no_harmonization
  method: none

training:
  block_name: png_pean_binary_classification
  train_on:    [{data: A, parts: [training]}]
  validate_on: [{data: A, parts: [validation]}]
  model: {name: pean_tiny, weights: scratch, in_channels: 3, aggregation: gap, evidence_threshold: 0.5}
  batch_size: 32
  balance_classes: true
  augmentation: []
  input_normalization: none
  optimizer: {name: adam, learning_rate: 0.001, weight_decay: 0.0}
  scheduler: {name: reduce_on_plateau, factor: 0.5, patience: 5, min_lr: 1.0e-6}
  loss: {pos_weight: none}
  max_epochs: 1000
  stopping: {monitor: val_loss, patience: 25}

performance:
  block_name: logits

report:
  block_name: png_binary_classification
  type: experiment
  groups:
    val_A:  {data: A, parts: [validation], where: {}}
    test_A: {data: A, parts: [test], where: {}}
    test_B: {data: B, parts: [test], where: {}}
  threshold: {rule: youden, chosen_on: val_A}
  ci: {n_resamples: 2000, level: 0.95}
  sections:
    - name: passport
    - name: overall
      groups: [test_A, test_B]
      metrics: [auc, sensitivity, specificity, balanced_accuracy]
      plots: [roc, logit_histogram]
    - name: comparisons
      correction: none
      effect_size: rank_biserial_paired
      items:
        - {a: test_A, b: test_B, metric: auc, test: wilcoxon}
```

To test on the whole domain B, use `parts: [training, validation, test]` in its group.

### 13.2 Evaluate an existing model on another dataset

Take recipe 13.1 and change three things:

1. give the experiment a new `name`;
2. delete the `training` block;
3. add the model to `performance`:

```yaml
performance:
  block_name: logits
  model: {kind: experiment, name: a1_e2_effusion_a}
```

Dataset `A` stays in `data` with the same seeds: it is used to find the source run and to choose the threshold. New datasets are added next to it.

### 13.3 Another architecture

Copy the config, change `name` and `model.name`, and keep the seeds. The two experiments can then be compared with a `comparison` report.

### 13.4 Rebuild or change a report without retraining

Write a config that contains only a `report` block. See section 9 of [reports_manual.md](reports_manual.md).

## 14. Common errors

Messages are in Russian and name the block, the parameter and the rule that was broken.

| Situation | Solution |
|---|---|
| A parameter is missing | write it explicitly; use `none`, `[]` or `{}` for "off" |
| Unknown or extra key | check the spelling and whether the parameter applies to the chosen option |
| `1e-6` is reported as text | write `1.0e-6` |
| Seed lists of different length | give every dataset the same number of seeds |
| No list of seeds for a dataset, or an extra key | the keys of `seeds.dataset` must match `data.datasets` |
| `monitor` with `validate_on: []` | set `stopping.monitor: none` and `scheduler.name: none` |
| Dataset, version or seed not found | check `task` and `dataset_version`, the `cohorts` root, and that `nb_datasplit.ipynb` was run |
| No `storage.demographics` link in the certificate | run the demographics cells of `nb_datasplit.ipynb` |
| Run config differs from the saved one | use a new experiment `name` |
| Metrics are undefined for a validation group | expected: these patients were seen by the model and are excluded; report on `test` |

## 15. Current limitations

- No real harmonization methods.
- `weights: imagenet` and external models are accepted by the parser, but cannot be run.
- Reports by race are not available: `race` works only as `where: {race: any}`.
- Only PNG images and binary classification.
- One device per run.

## 16. Extending the format

The format is **frozen**: existing configs must keep working and give the same results.

- A new block variant, method or section is added under a **new name**; the old one is not changed.
- A new allowed value may be added to an existing variant only if no existing config changes its result.
- Renaming or removing a value, changing its meaning, or adding a required parameter needs a new variant.

A new block variant consists of a parameter class in `experiment_management/config/blocks/` and a step in `experiment_management/execution/`, both registered under the same `block_name`, plus tests. The design is described in [config_parsing.md](../diagrams/experiment_management/config_parsing.md) and [experiment_implementation.md](../diagrams/experiment_management/experiment_implementation.md) (in Russian).
