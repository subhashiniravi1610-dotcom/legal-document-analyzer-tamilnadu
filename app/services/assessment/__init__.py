"""Property Legal Validity & Document Authenticity Assessment Engine."""

from app.services.assessment.constants import (
    ALL_ASSESSMENT_CATEGORIES,
    ASSESSMENT_SAFEGUARDS,
    CATEGORY_DOCUMENTATION_INCOMPLETE,
    CATEGORY_DOCUMENTS_CONSISTENT,
    CATEGORY_OFFICIAL_VERIFICATION_PENDING,
    CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
    CATEGORY_POTENTIAL_LEGAL_RISK,
    CATEGORY_UNABLE_TO_ASSESS,
)
from app.services.assessment.assessment_agent import PropertyAssessmentAgent
from app.services.assessment.assessment_service import PropertyAssessmentService

__all__ = [
    "ALL_ASSESSMENT_CATEGORIES",
    "ASSESSMENT_SAFEGUARDS",
    "CATEGORY_DOCUMENTS_CONSISTENT",
    "CATEGORY_DOCUMENTATION_INCOMPLETE",
    "CATEGORY_POTENTIAL_LEGAL_RISK",
    "CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN",
    "CATEGORY_OFFICIAL_VERIFICATION_PENDING",
    "CATEGORY_UNABLE_TO_ASSESS",
    "PropertyAssessmentAgent",
    "PropertyAssessmentService",
]
