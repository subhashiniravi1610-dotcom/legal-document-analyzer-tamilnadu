"""
Phase 9 Constants: Risk Assessment Categories, Configurable Factor Weights,
Transparent Scoring Methodology Metadata, and Non-Negotiable Legal Safeguards.
"""

from typing import Dict, List


# Exact 8 Risk Assessment Categories required in Section 3
RISK_CRITICAL = "CRITICAL RISK"
RISK_HIGH = "HIGH RISK"
RISK_MEDIUM = "MEDIUM RISK"
RISK_LOW = "LOW RISK"
RISK_DOC_INCOMPLETE = "DOCUMENTATION INCOMPLETE"
RISK_VERIFICATION_PENDING = "VERIFICATION PENDING"
RISK_NO_MATERIAL_DISCREPANCY = "NO MATERIAL DISCREPANCY DETECTED IN AVAILABLE RECORDS"
RISK_INSUFFICIENT_INFO = "INSUFFICIENT INFORMATION"

ALL_RISK_CATEGORIES = (
    RISK_CRITICAL,
    RISK_HIGH,
    RISK_MEDIUM,
    RISK_LOW,
    RISK_DOC_INCOMPLETE,
    RISK_VERIFICATION_PENDING,
    RISK_NO_MATERIAL_DISCREPANCY,
    RISK_INSUFFICIENT_INFO,
)


# Configurable, transparent deterministic risk scoring weights (0 - 100 capped index)
DEFAULT_RISK_WEIGHTS: Dict[str, Dict[str, object]] = {
    "potential_competing_transaction": {
        "label": "Potential Duplicate Sale / Overlapping Transaction",
        "weight": 28.0,
        "default_category": RISK_CRITICAL,
        "description": "Same seller or document number appears across conflicting deeds or EC reveals overlapping alienation/attachment.",
    },
    "official_record_mismatch": {
        "label": "Official Government Record Mismatch",
        "weight": 25.0,
        "default_category": RISK_CRITICAL,
        "description": "Authorised or uploaded government record (TNREGINET/Patta/EC) materially conflicts with supplied deeds.",
    },
    "suspicious_alteration_indicator": {
        "label": "Suspicious Alteration / Integrity / Date Anomaly",
        "weight": 22.0,
        "default_category": RISK_HIGH,
        "description": "Detected overwritten text, missing seal/signature cues, page gaps, checksum mismatch, or registration date before execution date.",
    },
    "ownership_chain_discontinuity": {
        "label": "Ownership Chain Discontinuity / Unrelated Owner",
        "weight": 20.0,
        "default_category": RISK_HIGH,
        "description": "Unexplained transition between prior owner/Patta holder and seller without recorded connecting title deeds.",
    },
    "conflicting_survey_identifiers": {
        "label": "Conflicting Survey / Subdivision Identifiers",
        "weight": 18.0,
        "default_category": RISK_HIGH,
        "description": "Survey or subdivision numbers conflict across deeds, Patta, EC, or property schedule.",
    },
    "missing_parent_deed": {
        "label": "Missing Parent Title Deed",
        "weight": 15.0,
        "default_category": RISK_DOCUMENTATION_PENDING if False else RISK_DOC_INCOMPLETE,
        "description": "Prior title deed referenced in conveyance is absent from uploaded records.",
    },
    "extent_mismatch": {
        "label": "Property Extent / Area Discrepancy",
        "weight": 12.0,
        "default_category": RISK_MEDIUM,
        "description": "Normalized land area differs materially across deeds and revenue records.",
    },
    "location_or_boundary_mismatch": {
        "label": "Village / Taluk / District / Boundary Mismatch",
        "weight": 12.0,
        "default_category": RISK_MEDIUM,
        "description": "Administrative location or four-boundary particulars conflict across records.",
    },
    "registration_verification_unavailable": {
        "label": "Official Registration Verification Pending / Unavailable",
        "weight": 8.0,
        "default_category": RISK_VERIFICATION_PENDING,
        "description": "Registration particulars have not yet been independently confirmed on TNREGINET / Tamil Nilam.",
    },
    "missing_supporting_record": {
        "label": "Missing Core Supporting Record (EC / FMB / Layout / Tax)",
        "weight": 7.0,
        "default_category": RISK_DOC_INCOMPLETE,
        "description": "Core supporting due-diligence records (EC, FMB Sketch, Layout/Planning approval, or tax records) are missing.",
    },
    "legal_applicability_uncertainty": {
        "label": "Legal Provision Verification / Applicability Uncertainty",
        "weight": 5.0,
        "default_category": RISK_VERIFICATION_PENDING,
        "description": "Relevant statutory source in Legal Knowledge Base is awaiting human verification or transaction-date check.",
    },
    "name_transliteration_variation": {
        "label": "Party Name / Transliteration Variation Requiring Review",
        "weight": 4.0,
        "default_category": RISK_LOW,
        "description": "Spelling/transliteration difference detected between Tamil/English records; requires human identity check.",
    },
}


SCORING_METHODOLOGY_DOC: Dict[str, object] = {
    "formula": "Capped Sum of Triggered Factor Weights: score = min(100.0, sum(factor_weight for each unique triggered finding instance with cap per category))",
    "thresholds": {
        "CRITICAL RISK": "score >= 60 OR any CRITICAL RISK finding (e.g., official mismatch, duplicate/competing transaction)",
        "HIGH RISK": "score >= 35 OR any HIGH RISK finding (e.g., ownership discontinuity, survey conflict, alteration cue)",
        "MEDIUM RISK": "score >= 15 OR any MEDIUM RISK finding (e.g., extent/boundary mismatch)",
        "LOW RISK": "score > 0 with only LOW RISK findings",
        "DOCUMENTATION INCOMPLETE": "No discrepancy risks, but missing core parent/supporting records",
        "VERIFICATION PENDING": "No discrepancies or missing docs, but official portal verification pending",
        "NO MATERIAL DISCREPANCY DETECTED IN AVAILABLE RECORDS": "Consistent records, complete baseline docs, and zero detected discrepancies",
        "INSUFFICIENT INFORMATION": "Zero uploaded documents or zero readable extracted fields",
    },
    "evidence_requirements": "Every scored finding must reference at least one Phase 4-8 document, page, extraction, or official verification record.",
    "limitations": (
        "This score is a deterministic due-diligence prioritization index ONLY. "
        "It is NOT a statistical probability of fraud, does NOT certify marketable title, "
        "and cannot replace independent inspection by a qualified Tamil Nadu property lawyer or Sub-Registrar Office."
    ),
}


PHASE9_LEGAL_SAFEGUARDS: List[str] = [
    "Preliminary Due-Diligence Assistance Only: All unresolved risks require independent verification by a qualified Tamil Nadu property lawyer and relevant registration/revenue authorities.",
    "No Title Certification: Never certifies clear, absolute, or marketable title.",
    "No Purchase Safety Guarantee: Never guarantees that a property transaction is legally safe to purchase.",
    "No Conclusive Forgery Declaration: Never declares a document forged solely from OCR mismatches, signature appearance, or record inconsistencies.",
    "Patta Is Not Conclusive Proof: Revenue records (Patta/Chitta/A-Register) carry prima facie evidentiary weight only and never conclusively establish civil title.",
    "Encumbrance Certificate (EC) Limitation: An EC reflects registered entries for the searched period only and is NOT proof that no other claims, unregistered charges, or disputes exist.",
    "Strict Official Verification Boundary: Never claims official government verification occurred when only uploaded documents or AI comparisons were evaluated.",
    "No Automatic Approval: Never automatically approves a property transaction or marks a property legally valid.",
]
