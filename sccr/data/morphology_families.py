"""SCCR analytical families derived from Vet-ICD-O-Canine-1 morphology groups."""

VERSION = "sccr-vet-icd-o-canine-1-v1.0"
SOURCE = "https://doi.org/10.3390/cancers14061529"
REGISTRY_SOURCE = "https://doi.org/10.5281/zenodo.8282940"

# Exact codes reviewed against the registry morphology groups and the
# classification. Ambiguous NOS and nonstandard suffixes remain unmapped.
FAMILY_CODES = {
    "Lymphomas": ("9591/3", "9591.1/3", "9591.2/3", "9673/3", "9700/3", "9702.1/3"),
    "Carcinomas": (
        "8010/3", "8032/3", "8050/3", "8070/3", "8090/3", "8120/3",
        "8140/3", "8170/3", "8211/3", "8260/3", "8263/3", "8265/3",
        "8312/3", "8314/3", "8401/3", "8401.2/3", "8410/3", "8410.2/3",
        "8420/3", "8440/3", "8480/3", "8490/3", "8500/3", "8501/3",
        "8560/3", "8940/3", "8983.1/3",
    ),
    "Melanomas": ("8720/3", "8730/3"),
    "Soft tissue sarcomas": (
        "8800/3", "8801/3", "8810/3", "8840/3", "8850/3", "8890/3", "8900/3", "8910/3",
    ),
    "Vascular tumours": ("9120/3",),
    "Bone and cartilage tumours": ("9180/3", "9181/3", "9220/3"),
    "Histiocytic tumours": ("9755/3",),
    "Mast cell tumours": ("9740/3",),
    "Leukaemias": ("9835/3", "9860/3"),
    "Plasma cell tumours": ("9732/3",),
    "Nervous system tumours": (
        "9390/3", "9400/3", "9400.0/3", "9440/3", "9450/3", "9473/3", "9530/3", "9540.2/3",
    ),
    "Gonadal stromal tumours": ("8620/3",),
    "Thymic epithelial tumours": ("8580/3",),
    "Myeloproliferative neoplasms": ("9961/3",),
}
FAMILY_BY_CODE = {code: family for family, codes in FAMILY_CODES.items() for code in codes}
