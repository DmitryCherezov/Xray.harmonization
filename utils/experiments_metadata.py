from dataclasses import dataclass


@dataclass
class DatasetReportMetadata: 
    title: str 
    task_description: str 
    labeling: str 
    positive_class_description: str 
    negative_class_description: str 
    inclusion_criteria: str 
    exclusion_criteria: str



def get_domain_detection_dataset_metadata() -> DatasetReportMetadata:
    return DatasetReportMetadata(
        title="Acquisition Parameter Detection Dataset",
        task_description=(
            "This dataset was created for a binary classification task "
            "that differentiates PA chest X-ray images acquired using two "
            "different acquisition configurations. The negative class "
            "contains images acquired with a direct detector at 110 kVp, "
            "whereas the positive class contains images acquired with a "
            "scintillator detector at 120 kVp. The dataset is intended for "
            "the development and evaluation of a deep learning model that "
            "can distinguish between these acquisition configurations."
        ),
        labeling=(
            "Class labels were assigned using acquisition parameters "
            "extracted from the DICOM metadata headers. Images acquired "
            "with a direct detector at 110 kVp were assigned label 0, "
            "whereas images acquired with a scintillator detector at "
            "120 kVp were assigned label 1."
        ),
        positive_class_description=(
            "PA chest X-ray images acquired with a scintillator detector "
            "at 120 kVp. These images were assigned label 1."
        ),
        negative_class_description=(
            "PA chest X-ray images acquired with a direct detector "
            "at 110 kVp. These images were assigned label 0."
        ),
        inclusion_criteria=(
            "Patients were required to satisfy the healthy clinical "
            "condition criteria. Only PA chest X-ray images with a known "
            "detector type, known tube voltage, and available exposure "
            "information were included. Eligible images were acquired "
            "either with a direct detector at 110 kVp or with a "
            "scintillator detector at 120 kVp. Exposure was required to "
            "be greater than 0 mAs and less than 6.9 mAs."
        ),
        exclusion_criteria=(
            "Images were excluded if the patient did not satisfy the "
            "healthy clinical condition criteria, the image view was not "
            "PA, or the required acquisition parameters were missing or "
            "unknown. Images were also excluded if the detector type or "
            "tube voltage did not match one of the two target acquisition "
            "configurations, or if the exposure value was outside the "
            "specified range. Unreadable or unsuccessfully converted "
            "DICOM images were excluded during dataset generation."
        ),
    )




def get_diagnosis_dataset_metadata(
    disease: str,
    positive_conditions,
    detector_type,
    kvp: float,
    view,
    mas_range,
    note: str | None = None,
) -> DatasetReportMetadata:
    """
    Passport metadata of one diagnostic cohort (one domain, one disease).

    Label 0: healthy images of the domain (all 12 CheXpert disease labels
    strictly 0). Label 1: images of the domain where at least one of
    positive_conditions equals 1 (other labels are not restricted); the
    cardiac class is cardiomegaly = 1 OR enlarged_cardiomediastinum = 1.
    note is added to the task description (for example, that d90 AP is
    used for testing only).
    """
    from utils.templates_split import ClinicalCondition

    conditions = [ClinicalCondition(condition) for condition in positive_conditions]

    if not conditions or ClinicalCondition.HEALTHY in conditions:
        raise ValueError(
            "positive_conditions must contain findings, not 'healthy'."
        )

    detector = getattr(detector_type, "value", str(detector_type))
    view_code = getattr(view, "value", str(view))
    kvp_text = f"{float(kvp):g} kVp"
    low, high = (float(value) for value in mas_range)
    domain = f"{view_code} chest X-ray images acquired with a {detector} detector at {kvp_text}"
    finding = " OR ".join(f"{condition.value} = 1" for condition in conditions)
    note_text = f" Note: {note}." if note else ""

    return DatasetReportMetadata(
        title=f"{disease.replace('_', ' ').capitalize()} Diagnosis Dataset ({view_code} {detector} {kvp_text})",
        task_description=(
            f"This dataset was created for a binary classification task "
            f"that differentiates healthy images from images with "
            f"{disease.replace('_', ' ')} within one acquisition domain: "
            f"{domain}. The dataset size is not equalized between domains."
            f"{note_text}"
        ),
        labeling=(
            "Class labels were assigned using the CheXpert labels of the "
            "study (MIMIC-CXR). Healthy images were assigned label 0, "
            f"images with {finding} were assigned label 1."
        ),
        positive_class_description=(
            f"{domain} with {finding} (other labels are not restricted). "
            "These images were assigned label 1."
        ),
        negative_class_description=(
            f"Healthy {domain}: all 12 CheXpert disease labels strictly 0 "
            "(-1 and missing values excluded). These images were assigned "
            "label 0."
        ),
        inclusion_criteria=(
            f"Only {domain} with available exposure information were "
            f"included. Exposure was required to be between {low:g} and "
            f"{high:g} mAs. Images were required to be either healthy "
            f"(label 0) or to have {finding} (label 1)."
        ),
        exclusion_criteria=(
            "Images with another view, detector type, or tube voltage, "
            "with missing acquisition parameters, or with exposure outside "
            "the specified range were excluded. Images that are neither "
            "healthy nor positive for the target finding (for example, "
            "uncertain labels -1) were excluded. Patients present in both "
            "classes were removed from the larger class. Unreadable or "
            "unsuccessfully converted DICOM images were excluded during "
            "dataset generation."
        ),
    )
