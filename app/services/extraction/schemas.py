"""
Schemas and Field Definitions for Document-Specific Extraction.
Covers all 14 supported Tamil Nadu property document types.
"""

from enum import Enum
from dataclasses import dataclass
from typing import List, Dict, Optional


class DocumentCategory(str, Enum):
    """Supported Tamil Nadu property document categories."""
    SALE_DEED = "Sale Deed"
    PARENT_DEED = "Parent Deed"
    PATTA = "Patta"
    ENCUMBRANCE_CERTIFICATE = "Encumbrance Certificate"
    GIFT_DEED = "Gift Deed"
    SETTLEMENT_DEED = "Settlement Deed"
    PARTITION_DEED = "Partition Deed"
    RELEASE_DEED = "Release Deed"
    MORTGAGE_DEED = "Mortgage Deed"
    CHITTA = "Chitta"
    ADANGAL = "Adangal"
    A_REGISTER = "A-Register"
    FMB_SKETCH = "FMB Sketch"
    OTHER = "Other Document"


class FieldCategory(str, Enum):
    """Logical grouping categories for extracted property fields."""
    ADMINISTRATIVE = "ADMINISTRATIVE"
    REGISTRATION = "REGISTRATION"
    PARTIES = "PARTIES"
    PROPERTY_SCHEDULE = "PROPERTY_SCHEDULE"
    BOUNDARIES = "BOUNDARIES"
    MEASUREMENTS = "MEASUREMENTS"
    FINANCIAL = "FINANCIAL"
    REFERENCE = "REFERENCE"


class ReviewStatus(str, Enum):
    """Review and verification status for extracted fields."""
    AI_EXTRACTED = "AI_EXTRACTED"
    MANUALLY_CORRECTED = "MANUALLY_CORRECTED"
    MANUALLY_VERIFIED = "MANUALLY_VERIFIED"
    UNCERTAIN = "UNCERTAIN"
    NOT_AVAILABLE = "NOT_AVAILABLE"


@dataclass
class FieldDefinition:
    """Specification of an extractable field."""
    field_name: str
    field_label: str
    field_category: FieldCategory
    description: str
    data_type: str = "string"  # string, number, currency, date, area
    is_required: bool = True
    default_value: Optional[str] = None


@dataclass
class ExtractedFieldResult:
    """Container for an extracted field value with evidence."""
    field_name: str
    field_label: str
    field_category: str
    original_value: Optional[str]
    english_value: Optional[str]
    extracted_value: Optional[str]
    page_number: Optional[int]
    source_text: Optional[str]
    confidence_score: float = 1.0
    extraction_method: str = "HYBRID"
    review_status: str = ReviewStatus.AI_EXTRACTED.value
    discrepancy_flag: bool = False
    discrepancy_details: Optional[str] = None


# -----------------------------------------------------------------------------
# 1. Patta / Chitta Schema
# -----------------------------------------------------------------------------
PATTA_SCHEMA: List[FieldDefinition] = [
    FieldDefinition("district", "District", FieldCategory.ADMINISTRATIVE, "District where the land is situated"),
    FieldDefinition("taluk", "Taluk", FieldCategory.ADMINISTRATIVE, "Taluk administrative subdivision"),
    FieldDefinition("village", "Revenue Village", FieldCategory.ADMINISTRATIVE, "Revenue Village name"),
    FieldDefinition("patta_number", "Patta Number", FieldCategory.ADMINISTRATIVE, "Unique Revenue Patta number", data_type="number"),
    FieldDefinition("owner_name", "Owner Name", FieldCategory.PARTIES, "Registered land titleholder name"),
    FieldDefinition("owner_relationship", "Owner Relationship Details", FieldCategory.PARTIES, "Parent or spouse relationship particulars"),
    FieldDefinition("survey_number", "Survey Number", FieldCategory.PROPERTY_SCHEDULE, "Revenue cadastral survey number"),
    FieldDefinition("subdivision_number", "Subdivision Number", FieldCategory.PROPERTY_SCHEDULE, "Land parcel subdivision number"),
    FieldDefinition("dry_land_classification", "Dry Land Classification", FieldCategory.PROPERTY_SCHEDULE, "Dry land (Punja) category and extent"),
    FieldDefinition("wet_land_classification", "Wet Land Classification", FieldCategory.PROPERTY_SCHEDULE, "Wet land (Nanja) category and extent"),
    FieldDefinition("other_land_classification", "Other Land Classification", FieldCategory.PROPERTY_SCHEDULE, "Manavari, Natham or other classification"),
    FieldDefinition("extent", "Property Extent", FieldCategory.MEASUREMENTS, "Total land area", data_type="area"),
    FieldDefinition("extent_unit", "Measurement Unit", FieldCategory.MEASUREMENTS, "Hectares - Ares, Cents, or Sq.Ft"),
    FieldDefinition("assessment", "Assessment (Tax)", FieldCategory.FINANCIAL, "Government land revenue tax assessment", data_type="currency"),
    FieldDefinition("remarks", "Remarks", FieldCategory.REFERENCE, "Revenue office notes and transaction tokens"),
    FieldDefinition("reference_number", "Reference Number", FieldCategory.REFERENCE, "e-Services verification reference code"),
]

# -----------------------------------------------------------------------------
# 2. Sale Deed / Parent Deed / Conveyance Schema
# -----------------------------------------------------------------------------
SALE_DEED_SCHEMA: List[FieldDefinition] = [
    FieldDefinition("document_number", "Document Number", FieldCategory.REGISTRATION, "Official registration document number (e.g. 8408/2022)"),
    FieldDefinition("registration_year", "Registration Year", FieldCategory.REGISTRATION, "Year of registration", data_type="number"),
    FieldDefinition("registration_office", "Registration Office", FieldCategory.REGISTRATION, "Sub-Registrar Office (SRO) name"),
    FieldDefinition("execution_date", "Execution Date", FieldCategory.REGISTRATION, "Date of signing and execution", data_type="date"),
    FieldDefinition("registration_date", "Registration Date", FieldCategory.REGISTRATION, "Date of official SRO registration", data_type="date"),
    FieldDefinition("seller_details", "Seller / Vendor Details", FieldCategory.PARTIES, "Name, parentage, age, PAN, Aadhaar and address of Seller"),
    FieldDefinition("purchaser_details", "Purchaser Details", FieldCategory.PARTIES, "Name, parentage, age, PAN, Aadhaar and address of Purchaser"),
    FieldDefinition("previous_owner_details", "Previous Owner Details", FieldCategory.PARTIES, "Prior titleholder details mentioned in title recitals"),
    FieldDefinition("parent_document_reference", "Parent Document References", FieldCategory.REFERENCE, "Prior title deed registration details"),
    FieldDefinition("district", "Property District", FieldCategory.ADMINISTRATIVE, "District where the property is located"),
    FieldDefinition("taluk", "Taluk", FieldCategory.ADMINISTRATIVE, "Taluk administrative subdivision"),
    FieldDefinition("village", "Village", FieldCategory.ADMINISTRATIVE, "Revenue village or municipal locality"),
    FieldDefinition("survey_number", "Survey Number", FieldCategory.PROPERTY_SCHEDULE, "Cadastral survey number (Old and New)"),
    FieldDefinition("subdivision_number", "Subdivision Number", FieldCategory.PROPERTY_SCHEDULE, "Subdivision number"),
    FieldDefinition("property_extent", "Property Extent", FieldCategory.MEASUREMENTS, "Plot area or undivided share (UDS)", data_type="area"),
    FieldDefinition("measurement_unit", "Measurement Unit", FieldCategory.MEASUREMENTS, "Sq.Ft, Sq.Meters, Grounds, or Cents"),
    FieldDefinition("north_boundary", "North Boundary", FieldCategory.BOUNDARIES, "Northern adjoining property or road"),
    FieldDefinition("south_boundary", "South Boundary", FieldCategory.BOUNDARIES, "Southern adjoining property or road"),
    FieldDefinition("east_boundary", "East Boundary", FieldCategory.BOUNDARIES, "Eastern adjoining property or road"),
    FieldDefinition("west_boundary", "West Boundary", FieldCategory.BOUNDARIES, "Western adjoining property or road"),
    FieldDefinition("sale_consideration", "Sale Consideration", FieldCategory.FINANCIAL, "Agreed purchase price / value", data_type="currency"),
    FieldDefinition("property_description", "Property Description", FieldCategory.PROPERTY_SCHEDULE, "Full schedule description of the property"),
    FieldDefinition("registration_particulars", "Registration Particulars", FieldCategory.REGISTRATION, "Stamp duty, registration fees and certificate details"),
]

# -----------------------------------------------------------------------------
# 3. Encumbrance Certificate (EC) Schema
# -----------------------------------------------------------------------------
EC_SCHEMA: List[FieldDefinition] = [
    FieldDefinition("application_number", "Application Number", FieldCategory.REGISTRATION, "EC application or search number"),
    FieldDefinition("ec_period_start", "Search Period From", FieldCategory.REGISTRATION, "Start date of search period", data_type="date"),
    FieldDefinition("ec_period_end", "Search Period To", FieldCategory.REGISTRATION, "End date of search period", data_type="date"),
    FieldDefinition("sro_office", "Sub-Registrar Office", FieldCategory.REGISTRATION, "Sub-Registrar jurisdiction"),
    FieldDefinition("village", "Village", FieldCategory.ADMINISTRATIVE, "Village covered in search"),
    FieldDefinition("survey_number", "Survey Number", FieldCategory.PROPERTY_SCHEDULE, "Survey number inspected"),
    FieldDefinition("encumbrance_status", "Encumbrance Status", FieldCategory.PROPERTY_SCHEDULE, "Nil Encumbrance or Transactions Found"),
    FieldDefinition("transaction_entries", "Registered Transactions Count", FieldCategory.FINANCIAL, "Total number of recorded deeds in period", data_type="number"),
]

# -----------------------------------------------------------------------------
# 4. General / Adangal / A-Register / FMB Schema
# -----------------------------------------------------------------------------
GENERAL_SCHEMA: List[FieldDefinition] = [
    FieldDefinition("district", "District", FieldCategory.ADMINISTRATIVE, "District name"),
    FieldDefinition("taluk", "Taluk", FieldCategory.ADMINISTRATIVE, "Taluk name"),
    FieldDefinition("village", "Village", FieldCategory.ADMINISTRATIVE, "Village name"),
    FieldDefinition("survey_number", "Survey Number", FieldCategory.PROPERTY_SCHEDULE, "Survey number"),
    FieldDefinition("subdivision_number", "Subdivision Number", FieldCategory.PROPERTY_SCHEDULE, "Subdivision number"),
    FieldDefinition("owner_or_occupant", "Owner / Pattadar / Occupant", FieldCategory.PARTIES, "Person named in record"),
    FieldDefinition("land_classification", "Land Classification", FieldCategory.PROPERTY_SCHEDULE, "Classification (Wet/Dry/Poramboke/Natham)"),
    FieldDefinition("extent", "Extent", FieldCategory.MEASUREMENTS, "Total area recorded", data_type="area"),
    FieldDefinition("remarks", "Remarks & Notes", FieldCategory.REFERENCE, "Official annotations and inspection remarks"),
]


DOCUMENT_SCHEMAS: Dict[str, List[FieldDefinition]] = {
    DocumentCategory.PATTA.value: PATTA_SCHEMA,
    DocumentCategory.CHITTA.value: PATTA_SCHEMA,
    DocumentCategory.SALE_DEED.value: SALE_DEED_SCHEMA,
    DocumentCategory.PARENT_DEED.value: SALE_DEED_SCHEMA,
    DocumentCategory.GIFT_DEED.value: SALE_DEED_SCHEMA,
    DocumentCategory.SETTLEMENT_DEED.value: SALE_DEED_SCHEMA,
    DocumentCategory.PARTITION_DEED.value: SALE_DEED_SCHEMA,
    DocumentCategory.RELEASE_DEED.value: SALE_DEED_SCHEMA,
    DocumentCategory.MORTGAGE_DEED.value: SALE_DEED_SCHEMA,
    DocumentCategory.ENCUMBRANCE_CERTIFICATE.value: EC_SCHEMA,
    DocumentCategory.ADANGAL.value: GENERAL_SCHEMA,
    DocumentCategory.A_REGISTER.value: GENERAL_SCHEMA,
    DocumentCategory.FMB_SKETCH.value: GENERAL_SCHEMA,
    DocumentCategory.OTHER.value: GENERAL_SCHEMA,
}


def get_schema_for_category(category: str) -> List[FieldDefinition]:
    """Retrieve field definitions for a document category with case-insensitive matching."""
    if not category:
        return GENERAL_SCHEMA

    cat_lower = category.lower().strip()
    if "patta" in cat_lower or "chitta" in cat_lower:
        return PATTA_SCHEMA
    if any(k in cat_lower for k in ["deed", "conveyance", "sale", "mortgage", "partition", "settlement", "gift", "release"]):
        return SALE_DEED_SCHEMA
    if "encumbrance" in cat_lower or " ec" in cat_lower or cat_lower == "ec":
        return EC_SCHEMA
    if any(k in cat_lower for k in ["adangal", "a-register", "register", "fmb", "sketch"]):
        return GENERAL_SCHEMA

    return DOCUMENT_SCHEMAS.get(category, GENERAL_SCHEMA)
