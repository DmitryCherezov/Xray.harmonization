from dataclasses import dataclass
from typing import Dict, Any, Mapping
from pathlib import Path, PureWindowsPath
import yaml
import os
from config.settings_project import ProjectPaths


###############################################################################
#   CONSTANTS
###############################################################################

_config_instances: dict[str, "YamlConfigManager"] = {}

# Section of the YAML file with the base directories (roots).
ROOTS_KEY = "ROOTS"


    #DB_path: Path
    #sql_hosp_creation_script: Path
    
###############################################################################
#   DATA CLASSES
###############################################################################
@dataclass(frozen=True, slots=True)
class DataSetsSettings:
    MIMIC_IV_root: Path
    MIMIC_CXR_root: Path
    MIMIC_CXR_JPG_root: Path
    DB_name: Path
    SQL_script: Path
    
    domain_detection_config: Path
    domain_detection_data: Path
    domain_detection_version: str
    domain_detection_seed: tuple[int, ...]

    # Diagnostic cohorts: config and data folder of each cohort
    # (<COHORTS_ROOT>/<task>), common version and split seeds.
    diagnosis_version: str
    diagnosis_seed: tuple[int, ...]

    d90_atelectasis_diagnosing_dataset: Path
    d90_cardiomegaly_diagnosing_dataset: Path
    d90_pleural_effusion_diagnosing_dataset: Path

    d110_atelectasis_diagnosing_dataset: Path
    d110_cardiomegaly_diagnosing_dataset: Path
    d110_pleural_effusion_diagnosing_dataset: Path

    s120_atelectasis_diagnosing_dataset: Path
    s120_cardiomegaly_diagnosing_dataset: Path
    s120_pleural_effusion_diagnosing_dataset: Path

    @classmethod
    def build(
        cls,
        profile: str = 'default',
        roots: Mapping[str, str | Path] | None = None,
    ) -> "DataSetsSettings":
        """
        Build the settings from config/<profile>.yaml.

        Paths in the YAML file are stored relative to named base
        directories (roots), for example:

            MIMIC_IV_root: {root: datasets, path: MIMIC-IV.v3.1}

        The absolute paths of the roots are passed here, usually at the
        top of a notebook:

            settings = DataSetsSettings.build(
                "default",
                roots={"datasets": "E:/000.datasets", ...},
            )

        A root given here overrides the same root in the ROOTS section of
        the YAML file. A plain absolute path in the YAML file is still
        accepted; a plain relative path is resolved against the project
        root.
        """
        conf = _get_config(profile)
        all_roots = _merge_roots(conf.get(ROOTS_KEY), roots)

        def resolve(key: str) -> Path:
            return _resolve_path(conf.get(key), all_roots, key)

        return cls(
            MIMIC_IV_root = resolve('MIMIC_IV_root'),
            
            MIMIC_CXR_root = resolve('MIMIC_CXR_root'),
            
            MIMIC_CXR_JPG_root = resolve('MIMIC_CXR_JPG_root'),

            DB_name = resolve('DB_root') / conf.get('DB_name'),

            SQL_script = ProjectPaths.build().sql_scripts / \
                conf.get('SQL_script_name'),

            domain_detection_config = resolve('DOMAIN_DETECTION_CONFIG'),

            domain_detection_data = resolve('DOMAIN_DETECTION_DATA'),

            domain_detection_version = str(
                            conf.get('DOMAIN_DETECTION_VERSION')
            ),

            domain_detection_seed = _parse_seeds(
                conf.get('DOMAIN_DETECTION_SEED'),
                'DOMAIN_DETECTION_SEED',
            ),

            diagnosis_version = str(conf.get('DIAGNOSIS_VERSION')),

            diagnosis_seed = _parse_seeds(
                conf.get('DIAGNOSIS_SEED'),
                'DIAGNOSIS_SEED',
            ),

            d90_atelectasis_diagnosing_dataset = resolve('D90_ATELECTASIS_DIAGNOSING_DATASET'),
            d90_cardiomegaly_diagnosing_dataset = resolve('D90_CARDIOMEGALY_DIAGNOSING_DATASET'),
            d90_pleural_effusion_diagnosing_dataset = resolve('D90_PLEURAL_EFFUSION_DIAGNOSING_DATASET'),

            d110_atelectasis_diagnosing_dataset = resolve('D110_ATELECTASIS_DIAGNOSING_DATASET'),
            d110_cardiomegaly_diagnosing_dataset = resolve('D110_CARDIOMEGALY_DIAGNOSING_DATASET'),
            d110_pleural_effusion_diagnosing_dataset = resolve('D110_PLEURAL_EFFUSION_DIAGNOSING_DATASET'),

            s120_atelectasis_diagnosing_dataset = resolve('S120_ATELECTASIS_DIAGNOSING_DATASET'),
            s120_cardiomegaly_diagnosing_dataset = resolve('S120_CARDIOMEGALY_DIAGNOSING_DATASET'),

            s120_pleural_effusion_diagnosing_dataset = resolve('S120_PLEURAL_EFFUSION_DIAGNOSING_DATASET')

            
        )



@dataclass(frozen=True, slots=True)
class CSVSettings:
    admission_csv: Path
    d_hcpcs_csv: Path
    d_icd_diagnoses_csv: Path
    d_icd_procedures_csv: Path
    d_labitems_csv: Path
    diagnoses_icd_csv: Path
    drgcodes_csv: Path
    emar_csv: Path
    emar_detail_csv: Path
    hcpcsevents_csv: Path
    labevents_csv: Path
    microbiologyevents_csv: Path
    omr_csv: Path
    patients_csv: Path
    pharmacy_csv: Path
    poe_csv: Path
    poe_detail_csv: Path
    prescriptions_csv: Path
    procedures_icd_csv: Path
    provider_csv: Path
    services_csv: Path
    transfers_csv: Path
    caregiver_csv: Path
    chartevents_csv: Path
    d_items_csv: Path
    datetimeevents_csv: Path
    icustays_csv: Path
    ingredientevents_csv: Path
    inputevents_csv: Path
    outputevents_csv: Path
    procedureevents_csv: Path
    studies_csv: Path
    images_csv: Path
    image_acquisition_csv: Path
    source_chexpert_diagnosis_csv: Path
    formated_chexpert_diagnosis_csv: Path
    missing_cxr_pid_csv: Path


class YamlConfigManager:
    def __init__(self, yaml_path: Path):
        self.yaml_path = yaml_path
        self._data: dict[str, Any] = {}
        self.reload()

    @classmethod
    def from_profile(cls, yaml_profile: str = "default") -> "YamlConfigManager":
        paths = ProjectPaths.build()
        yaml_path = paths.config / f"{yaml_profile}.yaml"
        return cls(yaml_path)

    def reload(self) -> None:
        if not self.yaml_path.exists():
            self._data = {}
            return

        with self.yaml_path.open("r", encoding="utf-8") as f:
            self._data = yaml.safe_load(f) or {}

    def save(self) -> None:
        with self.yaml_path.open("w", encoding="utf-8") as f:
            yaml.safe_dump(self._data, f, sort_keys=False, allow_unicode=True)

    def get(self, param_name: str, default: Any = None) -> Any:
        return self._data.get(param_name, default)

    def set(self, param_name: str, value: Any, autosave: bool = True) -> None:
        self._data[param_name] = value
        if autosave:
            self.save()

    def set_path(
        self,
        param_name: str,
        absolute_path: str | Path,
        root_name: str,
        root_path: str | Path,
        autosave: bool = True,
    ) -> None:
        """
        Store an absolute path in the YAML file relative to a root.

        Example:
            manager.set_path(
                "MIMIC_IV_root",
                "E:/000.datasets/MIMIC-IV.v3.1",
                root_name="datasets",
                root_path="E:/000.datasets",
            )
        writes
            MIMIC_IV_root: {root: datasets, path: MIMIC-IV.v3.1}

        Only the root name is saved; the absolute root path is not.
        """
        relative_path = to_relative_path(absolute_path, root_path)
        self.set(
            param_name,
            {"root": root_name, "path": relative_path},
            autosave=autosave,
        )

###############################################################################
#   UTIL FUNCTIONS
###############################################################################
'''
def _load_yaml(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)
'''

def _get_config(profile: str = "default") -> "YamlConfigManager":
    """
    Return the config manager of a profile (one cached instance per
    profile). Raises FileNotFoundError if config/<profile>.yaml is missing.
    """
    if profile not in _config_instances:
        paths = ProjectPaths.build()
        yaml_path = paths.config / f"{profile}.yaml"
        if not yaml_path.exists():
            raise FileNotFoundError(f"Config profile not found: {yaml_path}")
        _config_instances[profile] = YamlConfigManager(yaml_path)

    return _config_instances[profile]


def _is_absolute(path: str | Path) -> bool:
    """
    True for absolute paths of the current OS and for Windows paths with
    a drive letter (E:/...), also when they are checked on Linux.
    """
    return Path(path).is_absolute() or bool(PureWindowsPath(str(path)).drive)


def _merge_roots(
    yaml_roots: Mapping[str, Any] | None,
    roots: Mapping[str, str | Path] | None,
) -> dict[str, Path]:
    """
    Combine the roots from the YAML file with the roots passed in code.
    Roots passed in code win. Empty roots are ignored. Every root must be
    an absolute path.
    """
    merged: dict[str, Path] = {}

    for source in (yaml_roots or {}, roots or {}):
        for name, value in source.items():
            if value is None or str(value).strip() == "":
                continue
            root = Path(value).expanduser()
            if not _is_absolute(root):
                raise ValueError(
                    f"Root '{name}' must be an absolute path. "
                    f"Received: {value}"
                )
            merged[str(name)] = root

    return merged


def _resolve_path(
    value: Any,
    roots: Mapping[str, Path],
    field_name: str,
) -> Path:
    """
    Turn a path value from the YAML file into an absolute Path.

    Accepted forms:
        {root: <root name>, path: <relative path>}  -> roots[name] / path
        "<absolute path>"                          -> used as is
        "<relative path>"                          -> project root / path
    """
    if value is None:
        raise ValueError(f"{field_name} is missing in the config.")

    if isinstance(value, Mapping):
        root_name = value.get("root")
        relative = value.get("path") or "."

        if root_name not in roots:
            raise ValueError(
                f"{field_name} uses root '{root_name}', but this root was "
                f"not given. Pass it to DataSetsSettings.build("
                f"roots={{'{root_name}': <absolute path>}}). "
                f"Known roots: {sorted(roots) or 'none'}"
            )

        if _is_absolute(str(relative)):
            raise ValueError(
                f"{field_name}: 'path' must be relative to root "
                f"'{root_name}'. Received: {relative}"
            )

        return roots[root_name] / Path(str(relative))

    path = Path(str(value)).expanduser()
    if _is_absolute(path):
        return path

    return ProjectPaths.build().root / path


def to_relative_path(
    absolute_path: str | Path,
    root_path: str | Path,
) -> str:
    """
    Express an absolute path relative to a root, with '/' separators,
    so that the result works on Windows and Linux.
    Raises ValueError if the path is not inside the root.
    """
    absolute_path = Path(absolute_path).expanduser()
    root_path = Path(root_path).expanduser()

    if not _is_absolute(absolute_path) or not _is_absolute(root_path):
        raise ValueError(
            "Both paths must be absolute. "
            f"Received: {absolute_path}, {root_path}"
        )

    try:
        relative = absolute_path.relative_to(root_path)
    except ValueError:
        raise ValueError(
            f"Path {absolute_path} is not inside root {root_path}."
        ) from None

    return relative.as_posix() or "."


def _parse_seeds(value: Any, field_name: str) -> tuple[int, ...]:
    """
    Convert a seed value from the YAML config into a tuple of integers.

    Accepts a single integer (DOMAIN_DETECTION_SEED: 1) or a list of integers
    (DOMAIN_DETECTION_SEED: [1, 2, 3]). A missing value gives an empty tuple.
    Duplicate seeds are removed; the original order is kept.
    """
    if value is None:
        return ()

    values = value if isinstance(value, (list, tuple)) else [value]

    seeds: list[int] = []
    for item in values:
        if isinstance(item, bool) or not isinstance(item, int):
            raise ValueError(
                f"{field_name} must contain integers only. "
                f"Received: {item!r}"
            )
        if item < 0:
            raise ValueError(
                f"{field_name} must contain non-negative integers. "
                f"Received: {item}"
            )
        if item not in seeds:
            seeds.append(item)

    return tuple(seeds)


###############################################################################
#   MAIN INTERFACE FUNCTIONS
###############################################################################


def load_csv_settings(
    yaml_profile: str = "default",
    roots: Mapping[str, str | Path] | None = None,
) -> CSVSettings:
    paths = DataSetsSettings.build(yaml_profile, roots=roots)

    hosp_root = Path( os.path.join(
        paths.MIMIC_IV_root,
        'physionet.org',
        'files',
        'mimiciv',
        '3.1',
        'hosp'
        ))
    
    ICU_root = Path( os.path.join(
        paths.MIMIC_IV_root,
        'physionet.org',
        'files',
        'mimiciv',
        '3.1',
        'icu'
        ))
    
    mimic_cxr_jpg_root = Path( os.path.join(
        paths.MIMIC_CXR_JPG_root,
        'physionet.org',
        'files',
        'mimic-cxr-jpg',
        '2.1.0'
        ))

    result = CSVSettings(
        # Database paths
        #DB_path = Path(os.path.join( ROOT, 'databases', yaml_settings['DB_name'])),
        # HOSP
        admission_csv = hosp_root / 'admissions.csv',
        d_hcpcs_csv = hosp_root / 'd_hcpcs.csv',
        d_icd_diagnoses_csv = hosp_root / 'd_icd_diagnoses.csv',
        d_icd_procedures_csv = hosp_root / 'd_icd_procedures.csv',
        d_labitems_csv = hosp_root / 'd_labitems.csv',
        diagnoses_icd_csv = hosp_root / 'diagnoses_icd.csv',
        drgcodes_csv = hosp_root / 'drgcodes.csv',
        emar_csv = hosp_root / 'emar.csv',
        emar_detail_csv = hosp_root / 'emar_detail.csv',
        hcpcsevents_csv = hosp_root / 'hcpcsevents.csv',
        labevents_csv = hosp_root / 'labevents.csv',
        microbiologyevents_csv = hosp_root / 'microbiologyevents.csv',
        omr_csv = hosp_root / 'omr.csv',
        patients_csv = hosp_root / 'patients.csv',
        pharmacy_csv = hosp_root / 'pharmacy.csv',
        poe_csv = hosp_root / 'poe.csv',
        poe_detail_csv = hosp_root / 'poe_detail.csv',
        prescriptions_csv = hosp_root / 'prescriptions.csv',
        procedures_icd_csv = hosp_root / 'procedures_icd.csv',
        provider_csv = hosp_root / 'provider.csv',
        services_csv = hosp_root / 'services.csv',
        transfers_csv = hosp_root / 'transfers.csv',
        
        # ICU
        caregiver_csv = ICU_root / 'caregiver.csv',
        chartevents_csv = ICU_root / 'chartevents.csv',
        d_items_csv = ICU_root / 'd_items.csv',
        datetimeevents_csv = ICU_root / 'datetimeevents.csv',
        icustays_csv = ICU_root / 'icustays.csv',
        ingredientevents_csv = ICU_root / 'ingredientevents.csv',
        inputevents_csv = ICU_root / 'inputevents.csv',
        outputevents_csv = ICU_root / 'outputevents.csv',
        procedureevents_csv = ICU_root / 'procedureevents.csv',
        
        # MIMIC-CXR / generated CSVs
        studies_csv = hosp_root / "studies.csv",
        images_csv = hosp_root / "images.csv",
        image_acquisition_csv = hosp_root / "image_acquisition.csv",

        # CheXpert diagnosis
        source_chexpert_diagnosis_csv = mimic_cxr_jpg_root / 'mimic-cxr-2.0.0-chexpert.csv',
        formated_chexpert_diagnosis_csv = mimic_cxr_jpg_root / 'mimic_chexpert_disease_labels.csv',
        missing_cxr_pid_csv = mimic_cxr_jpg_root / 'mimic_IV_missed_PID_list.csv'

    )

    return result

