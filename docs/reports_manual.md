# Reports Manual

How to set up the `report` block and read its results. The rest of the config is described in [config_manual.md](config_manual.md).

**Contents**

1. [General concepts](#1-general-concepts)
2. [Report types](#2-report-types)
3. [Groups](#3-groups)
4. [Threshold](#4-threshold)
5. [Confidence intervals](#5-confidence-intervals)
6. [Sections](#6-sections)
7. [Metrics](#7-metrics)
8. [Comparisons and tests](#8-comparisons-and-tests)
9. [Reports on finished experiments](#9-reports-on-finished-experiments)
10. [Where the files are](#10-where-the-files-are)
11. [How to read the report](#11-how-to-read-the-report)
12. [Current limitations](#12-current-limitations)

## 1. General concepts

- A report uses only saved outputs (`outputs.csv`) and patient demographics. It does not apply the model.
- Sex and age come from `demographics.csv` of the dataset version, not from the database.
- **The patient is the unit of resampling.** All images of a patient are drawn together.
- **Patients seen by the model in training or validation are excluded** from the metrics. The number of excluded patients and images is shown.
- Numbers are saved as CSV tables, and the PDF is built from them. The text of the PDF is in Russian.

General form:

```yaml
report:
  block_name: png_binary_classification
  type: experiment
  groups: {...}
  threshold: {...}
  ci: {...}
  sections: [...]
```

| Parameter | When it is written |
|---|---|
| `block_name`, `type`, `groups`, `threshold`, `sections` | always |
| `ci` | if there is a section `overall`, `subgroups` or `comparisons` |
| `experiments` | only in a report on finished experiments (section 9) |

## 2. Report types

| `type` | What it describes | When it is built |
|---|---|---|
| `single_run` | one run | in every run, as its last step |
| `experiment` | all runs of one experiment, with a summary | once, after all runs are finished |
| `comparison` | two or more finished experiments | only in a config without a `data` block |

`experiment` is the usual choice for several splits. It also writes a short PDF for each finished run, and is rebuilt every time the experiment is started with the `report` step. While some runs are unfinished, only the PDFs of the finished runs are written.

## 3. Groups

A group is a named set of images. Sections refer to groups by name.

```yaml
groups:
  validation:  {data: main, parts: [validation], where: {}}
  test:        {data: main, parts: [test], where: {}}
  test_female: {data: main, parts: [test], where: {sex: F}}
```

| Parameter | Meaning | Allowed values |
|---|---|---|
| `data` | short dataset name | a key of `data.datasets` |
| `parts` | parts of the dataset | non-empty list from `training`, `validation`, `test` |
| `where` | condition on the patient | `{}` = none; `sex: F` or `sex: M`; `race: any` = race not checked |
| `experiment` | source experiment | only in a report on finished experiments |

- The whole dataset is `parts: [training, validation, test]`. There is no value `all`.
- Age is not allowed in `where`; age groups are set in the `subgroups` section.
- `race: White`, `Black` and `Asian` are accepted by the parser, but the report stops with an error (section 12).

> **Do not compute metrics on the validation group of the model's own dataset.** Its patients took part in model selection and are excluded, so the group is empty. It is needed only for choosing the threshold.

## 4. Threshold

Turns a logit into a decision: positive if logit ≥ threshold. It is always written, because the passport shows it.

| Parameter | Meaning | Allowed values |
|---|---|---|
| `rule` | how it is chosen | `youden`, `fixed` |
| `chosen_on` | group used to choose it | only with `youden`; a group with `parts: [validation]` |
| `value` | threshold as a probability | only with `fixed`; 0 to 1 |

```yaml
threshold: {rule: youden, chosen_on: validation}
threshold: {rule: fixed, value: 0.5}
```

- `youden` maximizes sensitivity + specificity − 1.
- It is chosen separately in every run and then applied **unchanged** to all groups, including the other domain. This shows how sensitivity and specificity shift when the domain changes.
- The dataset of the `chosen_on` group must be one the model was trained on.
- AUC and PR AUC do not depend on the threshold.

## 5. Confidence intervals

| Parameter | Meaning | Allowed values |
|---|---|---|
| `ci.n_resamples` | number of bootstrap resamples | integer ≥ 1, e.g. `2000` |
| `ci.level` | confidence level | between 0 and 1, e.g. `0.95` |

Intervals are percentile bootstrap intervals over patients, computed within each run. The random seed is the training seed of the run, so the result is repeatable.

## 6. Sections

`sections` is a list. `passport` must be there exactly once and is always printed last; the other sections appear in the given order.

### 6.1 `passport`

No parameters. Records what is needed to repeat the experiment: datasets and their hashes, model, training parameters, seeds, thresholds, git commit, library versions and paths.

```yaml
- name: passport
```

### 6.2 `overall`

Metrics of whole groups.

```yaml
- name: overall
  groups: [test]
  metrics: [auc, pr_auc, sensitivity, specificity, balanced_accuracy]
  plots: [roc, pr_curve, confusion_matrix, logit_histogram]
```

| Parameter | Meaning | Allowed values |
|---|---|---|
| `groups` | groups to describe | names from `groups` |
| `metrics` | metrics | non-empty list, see section 7 |
| `plots` | figures | `roc`, `pr_curve`, `confusion_matrix`, `logit_histogram`; `[]` = none |

TP, FP, TN and FN are always shown. In a report on several runs, `confusion_matrix` gives a table of these counts instead of a figure.

### 6.3 `subgroups`

The same metrics by sex and age.

```yaml
- name: subgroups
  groups: [test]
  by: [[sex], [age_group], [sex, age_group]]
  age_groups: [[18, 39], [40, 59], [60, 79], [80, 91]]
  min_group_size: 30
  metrics: [auc, sensitivity, specificity]
  plots: [forest]
```

| Parameter | Meaning | Allowed values |
|---|---|---|
| `groups` | groups to split | names from `groups` |
| `by` | how to split; each inner list is one grouping | `sex`, `age_group`; `[sex, age_group]` = their combinations |
| `age_groups` | age ranges, both ends included | list of `[a, b]`, integers, 0 ≤ a ≤ b; only if `by` uses `age_group` |
| `min_group_size` | minimum number of patients **in each class** | integer ≥ 1 |
| `metrics` | metrics | see section 7 |
| `plots` | figures | `forest`; `[]` = none |

- A smaller subgroup is shown with its size, but without metrics.
- Patients without sex or age are not included in these subgroups; their number is shown.
- Patients outside all age ranges are not included either.
- Age is `anchor_age` from MIMIC-IV, not the age at the examination. Ages above 89 are recorded as 91, so the last range should end at 91.

### 6.4 `comparisons`

Tests differences between two groups. See section 8.

## 7. Metrics

| Metric | Meaning | Depends on threshold | Depends on prevalence |
|---|---|---|---|
| `auc` | area under the ROC curve | no | no |
| `pr_auc` | average precision | no | **yes** |
| `sensitivity` | TP / (TP + FN) | yes | no |
| `specificity` | TN / (TN + FP) | yes | no |
| `balanced_accuracy` | mean of sensitivity and specificity | yes | no |
| `youden_j` | sensitivity + specificity − 1 | yes | no |
| `accuracy` | share of correct decisions | yes | **yes** |
| `ppv` | TP / (TP + FP) | yes | **yes** |
| `npv` | TN / (TN + FN) | yes | **yes** |
| `f1` | harmonic mean of PPV and sensitivity | yes | **yes** |
| `mcc` | Matthews correlation coefficient | yes | **yes** |

**For comparisons between domains or subgroups use metrics that do not depend on prevalence.** Otherwise the difference may come only from a different share of positive cases.

There is no "all metrics" value: each metric is listed.

## 8. Comparisons and tests

```yaml
- name: comparisons
  correction: holm
  effect_size: rank_biserial_paired
  items:
    - {a: test_A, b: test_B, metric: auc, test: wilcoxon}
    - {a: test_A, b: test_B, metric: balanced_accuracy, test: wilcoxon}
```

| Parameter | Meaning | Allowed values |
|---|---|---|
| `correction` | correction for multiple comparisons, over all items of the section | `none`, `holm`, `bonferroni` |
| `effect_size` | effect size | depends on the report type, see below |
| `items[].a`, `items[].b` | groups to compare; the difference is a − b | two different names from `groups` |
| `items[].metric` | metric | see section 7 |
| `items[].test` | test | depends on the report type, see below |

| Report type | Test | Use | `effect_size` |
|---|---|---|---|
| `single_run` | `bootstrap_unpaired` | different patients (women and men, domains A and B) | `none` |
| | `bootstrap_paired` | the same images under two conditions | `none` |
| | `delong_unpaired`, `delong_paired` | the same two cases, only for `auc`; accounts for several images per patient | `none` |
| `experiment` | `wilcoxon` | values paired by run, no normality assumption | `none`, `rank_biserial_paired` |
| | `paired_t` | values paired by run | `none`, `rank_biserial_paired` |
| `comparison` | `mann_whitney` | runs of different experiments, unpaired | `none`, `cliffs_delta` |
| | `welch_t` | runs of different experiments, unpaired | `none`, `cliffs_delta` |

- A paired test on groups with different images is not computed; the report shows a message.
- Tests across runs need at least two runs with a defined metric.
- The raw and the corrected p-values are both shown.
- Both effect sizes range from −1 to 1; the sign shows which group has higher values.

> **P-values across runs are optimistic.** All splits are made from the same patients, so the runs are not independent. Treat these tests as descriptive.

## 9. Reports on finished experiments

A config with only a `report` block reads saved results. It has no `seeds` and no other blocks. Use it to change a report without retraining, or to compare experiments.

Differences from an ordinary report:

| Parameter | How it is written |
|---|---|
| `name` | a new name, not the name of a source experiment |
| `experiments` | short name → experiment name; one for `single_run` and `experiment`, two or more different ones for `comparison` |
| `groups.<name>.experiment` | short name of the source experiment, required |
| `threshold.chosen_on` | one validation group per experiment: `{x: x_val, y: y_val}` |

All runs of the source experiments must be finished. All of them are used; a part of the runs cannot be selected.

**New report on one experiment**

```yaml
name: a1_e1_pean_tiny_report_age
description: Experiment 1, additional report with other age groups.

report:
  block_name: png_binary_classification
  type: experiment
  experiments: {x: a1_e1_pean_tiny}
  groups:
    x_val:  {experiment: x, data: main, parts: [validation], where: {}}
    x_test: {experiment: x, data: main, parts: [test], where: {}}
  threshold: {rule: youden, chosen_on: {x: x_val}}
  ci: {n_resamples: 2000, level: 0.95}
  sections:
    - name: passport
    - name: subgroups
      groups: [x_test]
      by: [[age_group]]
      age_groups: [[18, 49], [50, 69], [70, 91]]
      min_group_size: 30
      metrics: [auc, balanced_accuracy]
      plots: [forest]
```

**Comparison of two experiments**

```yaml
name: a1_e2_effusion_compare_a_b
description: Pleural effusion. Model A on test A against model B on test B.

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

It is started like any other experiment (section 11 of [config_manual.md](config_manual.md)).

`comparison` is always unpaired. If the same images are compared under two conditions, put both datasets into one experiment and use a paired test there.

## 10. Where the files are

| Report | Folder |
|---|---|
| `single_run` | `<results>/<experiment>/<run>/report/` |
| `experiment` | `<results>/<experiment>/report/` |
| `experiment` or `comparison` on finished experiments | `<results>/<config name>/report/` |
| `single_run` on a finished experiment | `<results>/<config name>/<run>/report/` |

Contents for `experiment`:

```
report/
  report.pdf            summary of all runs
  tables/*.csv          tables of the summary
  figures/*.png
  runs/
    <run>.pdf           passport and overall metrics of one run
    tables/*.csv        tables of the individual runs
    figures/*.png
```

Main tables of the summary (each is written only if its section is in the report):

| File | Contents |
|---|---|
| `overall_runs.csv` | metrics of every run with intervals and counts |
| `overall_summary.csv` | mean, SD, minimum and maximum over runs |
| `subgroups_runs.csv`, `subgroups_summary.csv` | the same for subgroups |
| `subgroups_missing.csv` | patients without sex or age |
| `comparisons.csv` | tests |
| `passport_runs.csv`, `passport_demographics.csv` | thresholds, seeds, commits and hashes |

For `single_run` the folder has `report.pdf`, `figures/` and `tables/<run>_<table>.csv`.

When a report is rebuilt, files with the same names are replaced. `outputs.csv` is never changed.

## 11. How to read the report

- **Interval of one run** shows the uncertainty due to the patients in the test set. **SD over runs** shows how much the result varies between splits. They answer different questions, and no confidence interval over seeds is computed.
- In a summary `forest` plot, the bars are the minimum and maximum over runs, not a confidence interval.
- **AUC is stable, but sensitivity and specificity change on the other domain:** the ranking is preserved and the logits are shifted relative to the threshold. Look at `logit_histogram`.
- **A difference between domains is not only technical.** The patient populations differ too.
- A mark "model not trained" means that the training stub was used.
- A message instead of a number (one class, empty group, equal logits) explains why the value could not be computed.

## 12. Current limitations

- `race` in `by`, or in `where` with a value other than `any`, is accepted by the parser but stops the report with an error: the mapping of MIMIC-IV race values to categories is not defined.
- Metrics by label or by domain inside one dataset cannot be requested: `where` knows only `sex` and `race`.
- Two experiments that used the same images and seeds are still compared as unpaired.
- If `demographics.csv` was changed after the runs, the report stops with an error.
