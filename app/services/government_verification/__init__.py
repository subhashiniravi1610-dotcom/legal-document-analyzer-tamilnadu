"""Phase 8: Government Record Verification & Property Authenticity Agent."""

from app.services.government_verification.constants import (
    ALL_VERIFICATION_STATUSES,
    AUTHENTICATION_NOT_CONFIRMED,
    DOCUMENT_COMPARISON_ONLY,
    GOVERNMENT_PORTAL_CATALOG,
    HUMAN_REVIEW_REQUIRED,
    INSUFFICIENT_INFORMATION,
    OFFICIAL_SOURCE_UNAVAILABLE,
    OFFICIAL_VERIFIED_MATCH,
    OFFICIAL_VERIFIED_MISMATCH,
    PHASE8_LEGAL_SAFEGUARDS,
    UPLOADED_OFFICIAL_RECORD_MATCH,
    UPLOADED_OFFICIAL_RECORD_MISMATCH,
    VERIFICATION_PENDING,
)
from app.services.government_verification.portal_gateway import OfficialPortalGateway
from app.services.government_verification.verification_agent import GovernmentRecordVerificationAgent
from app.services.government_verification.verification_service import GovernmentVerificationService

__all__ = [
    "ALL_VERIFICATION_STATUSES",
    "AUTHENTICATION_NOT_CONFIRMED",
    "DOCUMENT_COMPARISON_ONLY",
    "GOVERNMENT_PORTAL_CATALOG",
    "HUMAN_REVIEW_REQUIRED",
    "INSUFFICIENT_INFORMATION",
    "OFFICIAL_SOURCE_UNAVAILABLE",
    "OFFICIAL_VERIFIED_MATCH",
    "OFFICIAL_VERIFIED_MISMATCH",
    "PHASE8_LEGAL_SAFEGUARDS",
    "UPLOADED_OFFICIAL_RECORD_MATCH",
    "UPLOADED_OFFICIAL_RECORD_MISMATCH",
    "VERIFICATION_PENDING",
    "OfficialPortalGateway",
    "GovernmentRecordVerificationAgent",
    "GovernmentVerificationService",
]
