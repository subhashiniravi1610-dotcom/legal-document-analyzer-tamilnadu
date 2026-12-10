"""
Constants, Assessment Categories, Finding Schema, and Legal Safeguards
for the Property Legal Validity & Document Authenticity Assessment Agent.
"""

from typing import Any, Dict, List, Optional


# Official Assessment Result Categories (never use PASS/FAIL to certify title)
CATEGORY_DOCUMENTS_CONSISTENT = "DOCUMENTS CONSISTENT"
CATEGORY_DOCUMENTATION_INCOMPLETE = "DOCUMENTATION INCOMPLETE"
CATEGORY_POTENTIAL_LEGAL_RISK = "POTENTIAL LEGAL RISK"
CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN = "POTENTIAL AUTHENTICITY CONCERN"
CATEGORY_OFFICIAL_VERIFICATION_PENDING = "OFFICIAL VERIFICATION PENDING"
CATEGORY_UNABLE_TO_ASSESS = "UNABLE TO ASSESS"

ALL_ASSESSMENT_CATEGORIES = (
    CATEGORY_DOCUMENTS_CONSISTENT,
    CATEGORY_DOCUMENTATION_INCOMPLETE,
    CATEGORY_POTENTIAL_LEGAL_RISK,
    CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
    CATEGORY_OFFICIAL_VERIFICATION_PENDING,
    CATEGORY_UNABLE_TO_ASSESS,
)

ASSESSMENT_SAFEGUARDS: List[str] = [
    "No Title Certification: AI analysis NEVER certifies clear, valid, or marketable title.",
    "No Purchase Guarantee: AI analysis NEVER guarantees that a property is legally safe to purchase.",
    "No Conclusive Forgery Declaration: Suspected alterations or anomalies are flagged for independent forensic/SRO verification and NEVER declare a document forged conclusively.",
    "Patta Is Not Conclusive Ownership Proof: Under the TN Patta Pass Book Act, 1983, Patta is a revenue record (prima facie / rebuttable) and NOT conclusive proof of title.",
    "Encumbrance Certificate (EC) Limitation: An EC reflects registered entries only for the searched period and is NOT proof that no unregistered claims, pending suits, or prior defects exist.",
    "Official Verification Boundary: Registration is marked officially verified ONLY when confirmed through an authorised official record (e.g., TNREGINET / Tamil Nilam); AI extraction alone is NEVER official verification.",
    "No Automatic Property Approval: Even when supplied documents appear consistent, formal review by a qualified Tamil Nadu property lawyer and official SRO/revenue verification remain mandatory.",
]


def make_finding(
    finding: str,
    risk_category: str,
    document_name: str,
    page_number: Optional[int],
    extracted_details: str,
    conflicting_record: str,
    verified_legal_provision: str,
    reason_for_concern: str,
    verification_required: str,
    human_review_status: str = "AI_GENERATED_PENDING_COUNSEL_REVIEW",
    severity: str = "MEDIUM",
) -> Dict[str, Any]:
    """Construct a standardized evidence-based finding with all 9 required display fields."""
    if risk_category not in ALL_ASSESSMENT_CATEGORIES:
        raise ValueError(f"Invalid assessment category '{risk_category}'.")
    return {
        "finding": finding,
        "risk_category": risk_category,
        "severity": severity,
        "document_name": document_name or "Property Portfolio",
        "page_number": page_number if page_number is not None else "N/A",
        "extracted_details": extracted_details or "Not extracted",
        "conflicting_record": conflicting_record or "None",
        "verified_legal_provision": verified_legal_provision,
        "reason_for_concern": reason_for_concern,
        "verification_required": verification_required,
        "human_review_status": human_review_status,
    }
