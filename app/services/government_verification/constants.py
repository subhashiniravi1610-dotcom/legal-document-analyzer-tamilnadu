"""
Phase 8 Constants: Official Verification Status Categories, Authorised Tamil Nadu
Government Portal Registry (with actual availability & access rules), and Safeguards.
"""

from typing import Dict, List


# Exact 10 Verification Status Categories required for Phase 8
OFFICIAL_VERIFIED_MATCH = "OFFICIAL_VERIFIED_MATCH"
OFFICIAL_VERIFIED_MISMATCH = "OFFICIAL_VERIFIED_MISMATCH"
UPLOADED_OFFICIAL_RECORD_MATCH = "UPLOADED_OFFICIAL_RECORD_MATCH"
UPLOADED_OFFICIAL_RECORD_MISMATCH = "UPLOADED_OFFICIAL_RECORD_MISMATCH"
DOCUMENT_COMPARISON_ONLY = "DOCUMENT_COMPARISON_ONLY"
VERIFICATION_PENDING = "VERIFICATION_PENDING"
OFFICIAL_SOURCE_UNAVAILABLE = "OFFICIAL_SOURCE_UNAVAILABLE"
AUTHENTICATION_NOT_CONFIRMED = "AUTHENTICATION_NOT_CONFIRMED"
INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"
HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"

ALL_VERIFICATION_STATUSES = (
    OFFICIAL_VERIFIED_MATCH,
    OFFICIAL_VERIFIED_MISMATCH,
    UPLOADED_OFFICIAL_RECORD_MATCH,
    UPLOADED_OFFICIAL_RECORD_MISMATCH,
    DOCUMENT_COMPARISON_ONLY,
    VERIFICATION_PENDING,
    OFFICIAL_SOURCE_UNAVAILABLE,
    AUTHENTICATION_NOT_CONFIRMED,
    INSUFFICIENT_INFORMATION,
    HUMAN_REVIEW_REQUIRED,
)


# Investigated Tamil Nadu Official Government Portals & Access Rules
GOVERNMENT_PORTAL_CATALOG: Dict[str, Dict[str, object]] = {
    "TNREGINET": {
        "source_name": "TNREGINET – Tamil Nadu Registration Department",
        "source_url": "https://tnreginet.gov.in",
        "records_covered": [
            "Encumbrance Certificate (EC)",
            "Certified Copy of Sale Deed / Parent Deed",
            "Guideline Value & SRO Index",
        ],
        "direct_api_available": False,
        "auth_requirements": "Portal Login + CAPTCHA + Mobile/Email OTP for certified copies & e-services; CAPTCHA for free EC viewing.",
        "permitted_use": "Citizen/counsel manual lookup and certified PDF download via official portal or TNREGINET mobile app. Automated scraping and CAPTCHA bypass are prohibited.",
        "manual_steps": [
            "Open https://tnreginet.gov.in and log in with registered credentials (or use E-Services -> View EC).",
            "Enter Zone, District, Sub-Registrar Office (SRO), Village, Survey Number, Subdivision Number, and Search Period (e.g. 13-30 years).",
            "Complete the CAPTCHA / OTP challenge manually and download the official EC PDF or Certified Deed Copy.",
            "Upload the downloaded official PDF below with the exact search period for deterministic comparison.",
        ],
    },
    "TN_ESERVICES": {
        "source_name": "Tamil Nadu e-Services / Tamil Nilam (Land Records)",
        "source_url": "https://eservices.tn.gov.in",
        "records_covered": [
            "Patta / Chitta Extract",
            "FMB Sketch (Field Measurement Book)",
            "A-Register Extract",
            "Town Survey Land Register (TSLR)",
        ],
        "direct_api_available": False,
        "auth_requirements": "CAPTCHA and/or Mobile OTP + District, Taluk, Village, Patta No. / Survey & Subdivision No.",
        "permitted_use": "Manual citizen verification and QR-coded Patta/Chitta/FMB PDF download; no public unauthenticated open API.",
        "manual_steps": [
            "Open https://eservices.tn.gov.in (Land Records / View Patta & FMB / Chitta).",
            "Select District, Taluk, Village and enter Patta Number or Survey/Subdivision Number.",
            "Complete the CAPTCHA / OTP verification manually and save the official PDF extract.",
            "Verify the QR code / reference number on the portal and upload the downloaded PDF below.",
        ],
    },
    "TNRERA": {
        "source_name": "TNRERA – Tamil Nadu Real Estate Regulatory Authority",
        "source_url": "https://rera.tn.gov.in",
        "records_covered": [
            "RERA Project Registration",
            "Approved Layout / Building Filings (for qualifying projects)",
        ],
        "direct_api_available": False,
        "auth_requirements": "Public web directory lookup by project name/registration number; no open transactional verification API.",
        "permitted_use": "Manual lookup of qualifying real-estate projects (>500 sq.m or >8 units) on https://rera.tn.gov.in.",
        "manual_steps": [
            "Visit https://rera.tn.gov.in -> Registered Projects (Tamil Nadu / Puducherry).",
            "Search by promoter name, layout/project name, or TNRERA registration number.",
            "Download the project registration details / layout approval record and upload below if applicable.",
        ],
    },
    "TN_GAZETTE": {
        "source_name": "Tamil Nadu Government Gazette & Stationery Printing",
        "source_url": "https://www.stationeryprinting.tn.gov.in",
        "records_covered": [
            "Tamil Nadu Gazette Notifications",
            "Government Orders & Statutory Rules",
        ],
        "direct_api_available": False,
        "auth_requirements": "Static public PDF publications; not a parcel-level ownership registry.",
        "permitted_use": "Reference statutory notifications and amendments.",
        "manual_steps": [
            "Search Gazette publications at https://www.stationeryprinting.tn.gov.in for applicable GOs or acquisition notifications.",
        ],
    },
    "PLANNING_AUTHORITY": {
        "source_name": "CMDA / DTCP / Local Planning Authority",
        "source_url": "https://www.cmdachennai.gov.in",
        "records_covered": [
            "Layout Approval",
            "Building Approval",
        ],
        "direct_api_available": False,
        "auth_requirements": "Portal lookup / RTI / local planning office verification with sanctioned layout file number.",
        "permitted_use": "Verify layout sanction numbers, road gift deeds, and OSR compliance.",
        "manual_steps": [
            "Check sanctioned layout/building permit lists on CMDA (cmdachennai.gov.in) or DTCP / Municipality records.",
            "Upload the sanctioned layout/building approval PDF below for cross-verification.",
        ],
    },
}


PHASE8_LEGAL_SAFEGUARDS: List[str] = [
    "No Title Certification: Never certifies clear, absolute, or marketable title.",
    "No Purchase Guarantee: Never guarantees that a property is legally safe to purchase.",
    "No Conclusive Forgery Declaration: Never declares a document forged solely from an inconsistency; flags concerns for independent SRO/forensic investigation.",
    "Patta Is Not Conclusive Ownership Proof: Revenue-record consistency (Patta/Chitta/A-Register) carries statutory prima facie weight only and does NOT conclusively establish civil title.",
    "Encumbrance Certificate (EC) Limitation: An EC reflects registered entries only for the searched period and does NOT prove the property is free of all claims, unregistered leases, mortgages by deposit of title deeds, or pending litigation.",
    "Strict Official Verification Boundary: Never labels uploaded-document comparisons or user-supplied extracts as OFFICIAL_VERIFIED_MATCH unless an authorised official portal/adapter actually returned the verified record.",
    "No Automatic Property Approval: Never automatically marks a property legally valid or approves a purchase.",
    "Original Document Preservation: Original uploaded property documents are strictly read-only and never modified.",
]
