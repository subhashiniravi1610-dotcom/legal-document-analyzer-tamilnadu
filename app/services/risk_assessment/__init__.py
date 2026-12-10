"""Phase 9: Property Legal Risk Assessment & Fraud Detection Agent."""

from app.services.risk_assessment.constants import (
    ALL_RISK_CATEGORIES,
    DEFAULT_RISK_WEIGHTS,
    PHASE9_LEGAL_SAFEGUARDS,
    RISK_CRITICAL,
    RISK_DOC_INCOMPLETE,
    RISK_HIGH,
    RISK_INSUFFICIENT_INFO,
    RISK_LOW,
    RISK_MEDIUM,
    RISK_NO_MATERIAL_DISCREPANCY,
    RISK_VERIFICATION_PENDING,
    SCORING_METHODOLOGY_DOC,
)
from app.services.risk_assessment.risk_agent import PropertyLegalRiskAgent
from app.services.risk_assessment.risk_service import PropertyRiskAssessmentService

__all__ = [
    "ALL_RISK_CATEGORIES",
    "DEFAULT_RISK_WEIGHTS",
    "PHASE9_LEGAL_SAFEGUARDS",
    "RISK_CRITICAL",
    "RISK_HIGH",
    "RISK_MEDIUM",
    "RISK_LOW",
    "RISK_DOC_INCOMPLETE",
    "RISK_VERIFICATION_PENDING",
    "RISK_NO_MATERIAL_DISCREPANCY",
    "RISK_INSUFFICIENT_INFO",
    "SCORING_METHODOLOGY_DOC",
    "PropertyLegalRiskAgent",
    "PropertyRiskAssessmentService",
]
