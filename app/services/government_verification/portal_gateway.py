"""
Official Government Portal Gateway & Guided Manual Retrieval (Phase 8).
Investigates and enforces legitimate access rules for Tamil Nadu portals
(TNREGINET, TN e-Services/Tamil Nilam, TNRERA, TN Gazette, CMDA/DTCP).

Strictly prohibits:
- CAPTCHA bypass or automated scraping
- Circumventing login/OTP controls
- Simulating or fabricating official portal verification responses
"""

from typing import Any, Callable, Dict, Optional

from app.services.government_verification.constants import (
    AUTHENTICATION_NOT_CONFIRMED,
    GOVERNMENT_PORTAL_CATALOG,
    OFFICIAL_SOURCE_UNAVAILABLE,
)
from app.services.legal_rag.ingestion_pipeline import verify_official_url


def map_record_type_to_portal_key(record_type: str) -> str:
    rt = (record_type or "").lower()
    if any(k in rt for k in ("sale deed", "parent deed", "encumbrance", "ec", "mortgage", "gift", "settlement", "partition", "release", "registration")):
        return "TNREGINET"
    if any(k in rt for k in ("patta", "chitta", "adangal", "a-register", "fmb", "tslr", "revenue", "survey")):
        return "TN_ESERVICES"
    if "rera" in rt:
        return "TNRERA"
    if "gazette" in rt:
        return "TN_GAZETTE"
    if any(k in rt for k in ("layout", "building", "planning", "cmda", "dtcp")):
        return "PLANNING_AUTHORITY"
    return "TNREGINET"


class OfficialPortalGateway:
    """Handles legitimate official portal routing, URL checks, and guided manual retrieval."""

    @classmethod
    def get_portal_info(cls, record_type: str) -> Dict[str, Any]:
        key = map_record_type_to_portal_key(record_type)
        info = dict(GOVERNMENT_PORTAL_CATALOG[key])
        info["portal_key"] = key
        return info

    @classmethod
    def validate_supplied_portal_url(cls, source_url: Optional[str]) -> Dict[str, Any]:
        """Validate whether a user-supplied official URL points to a legitimate Tamil Nadu/Govt domain."""
        if not source_url or not source_url.strip():
            return {
                "valid_official_domain": False,
                "url_check_status": "UNVERIFIED",
                "reason": "No official portal source URL provided; record authentication cannot be confirmed.",
            }
        status = verify_official_url(source_url)
        if status == "UNOFFICIAL_REJECTED":
            return {
                "valid_official_domain": False,
                "url_check_status": status,
                "reason": f"Supplied URL '{source_url}' is not an authorised Tamil Nadu or Government of India official domain.",
            }
        return {
            "valid_official_domain": True,
            "url_check_status": status,
            "reason": f"Official government domain recognised ({status}); user-uploaded file still requires independent portal verification.",
        }

    @classmethod
    def attempt_authorised_retrieval(
        cls,
        record_type: str,
        query_params: Dict[str, Any],
        authorised_connector: Optional[Callable[[str, Dict[str, Any]], Optional[Dict[str, Any]]]] = None,
    ) -> Dict[str, Any]:
        """
        Attempt retrieval ONLY through an explicitly authorised official connector.
        Because TNREGINET, Tamil Nadu e-Services/Tamil Nilam, and CMDA/DTCP require
        portal login, CAPTCHA, and/or OTP and offer no public unauthenticated open API,
        unconfigured calls return OFFICIAL_SOURCE_UNAVAILABLE with manual guidance.
        """
        portal = cls.get_portal_info(record_type)

        if authorised_connector is not None:
            try:
                payload = authorised_connector(portal["portal_key"], query_params)
                if payload and payload.get("available"):
                    return {
                        "available": True,
                        "status": "AUTHORISED_RECORD_RETRIEVED",
                        "source_name": payload.get("source_name") or portal["source_name"],
                        "source_url": payload.get("source_url") or portal["source_url"],
                        "verification_method": "DIRECT_AUTHORISED_API",
                        "record_data": payload.get("record_data") or {},
                        "official_record_reference": payload.get("official_record_reference"),
                        "search_period_start": payload.get("search_period_start"),
                        "search_period_end": payload.get("search_period_end"),
                    }
                return {
                    "available": False,
                    "status": OFFICIAL_SOURCE_UNAVAILABLE,
                    "source_name": portal["source_name"],
                    "source_url": portal["source_url"],
                    "verification_method": "DIRECT_AUTHORISED_API",
                    "reason": (payload or {}).get("reason") or "Authorised official connector returned no record or is unavailable.",
                    "manual_steps": portal["manual_steps"],
                    "auth_requirements": portal["auth_requirements"],
                }
            except Exception as exc:
                return {
                    "available": False,
                    "status": OFFICIAL_SOURCE_UNAVAILABLE,
                    "source_name": portal["source_name"],
                    "source_url": portal["source_url"],
                    "verification_method": "DIRECT_AUTHORISED_API",
                    "reason": f"Authorised official connector error: {exc}",
                    "manual_steps": portal["manual_steps"],
                    "auth_requirements": portal["auth_requirements"],
                }

        # Honest default: no unauthenticated open API / CAPTCHA-gated portal
        return {
            "available": False,
            "status": OFFICIAL_SOURCE_UNAVAILABLE,
            "source_name": portal["source_name"],
            "source_url": portal["source_url"],
            "verification_method": "GUIDED_MANUAL_PORTAL_UPLOAD",
            "reason": (
                f"Direct automated verification is unavailable for {portal['source_name']}. "
                f"Access requires {portal['auth_requirements']}. No CAPTCHA bypass or scraping is permitted."
            ),
            "manual_steps": portal["manual_steps"],
            "auth_requirements": portal["auth_requirements"],
            "fallback_status": AUTHENTICATION_NOT_CONFIRMED,
        }
