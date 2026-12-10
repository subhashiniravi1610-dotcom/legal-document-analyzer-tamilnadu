"""Application constants and domain-specific reference data for Tamil Nadu Legaltech."""

# 16 Document Categories required for Tamil Nadu property due diligence
DOCUMENT_CATEGORIES: list[str] = [
    "Sale Deed",
    "Parent Deed",
    "Encumbrance Certificate (EC)",
    "Patta",
    "FMB Sketch",
    "Gift Deed",
    "Settlement Deed",
    "Partition Deed",
    "Release Deed",
    "Mortgage Deed",
    "Power of Attorney",
    "Legal Heir Certificate",
    "Death Certificate",
    "Building Approval",
    "Layout Approval",
    "Other Documents",
]

# Bilingual (English - Tamil) metadata for document categories
DOCUMENT_CATEGORY_DETAILS: dict[str, dict[str, str]] = {
    "Sale Deed": {
        "tamil": "கிரய பத்திரம் (Kiraya Pathiram)",
        "desc": "Primary title conveyance deed transferring ownership from seller to buyer.",
    },
    "Parent Deed": {
        "tamil": "தாய் பத்திரம் (Thaai Pathiram)",
        "desc": "Prior chain of title deeds establishing historical ownership continuity.",
    },
    "Encumbrance Certificate (EC)": {
        "tamil": "வில்லங்கச் சான்றிதழ் (Villanga Saandrithazh)",
        "desc": "Inspector General of Registration (TNREGINET) certificate of registered encumbrances.",
    },
    "Patta": {
        "tamil": "பட்டா (Patta / Chitta / TSLR)",
        "desc": "Revenue record of landholding issued by the Tahsildar (e-Services Tamil Nadu).",
    },
    "FMB Sketch": {
        "tamil": "புல வரைபடம் (Field Measurement Book)",
        "desc": "Survey department sketch showing exact boundaries, dimensions, and sub-divisions.",
    },
    "Gift Deed": {
        "tamil": "தான பத்திரம் (Thaana Pathiram)",
        "desc": "Voluntary transfer of property without monetary consideration.",
    },
    "Settlement Deed": {
        "tamil": "செட்டில்மெண்ட் பத்திரம்",
        "desc": "Settlement of property usually executed among family members.",
    },
    "Partition Deed": {
        "tamil": "பாகப்பிரிவினை பத்திரம்",
        "desc": "Division of jointly held family property among co-owners/legal heirs.",
    },
    "Release Deed": {
        "tamil": "விடுதலை பத்திரம்",
        "desc": "Relinquishment of co-ownership or coparcenary claim in an undivided property.",
    },
    "Mortgage Deed": {
        "tamil": "அடமான பத்திரம்",
        "desc": "Creation of legal mortgage/charge in favor of a lender or individual.",
    },
    "Power of Attorney": {
        "tamil": "பொது அதிகார பத்திரம் (PoA)",
        "desc": "Document delegating authority to represent or sell on behalf of the owner.",
    },
    "Legal Heir Certificate": {
        "tamil": "வாரிசு சான்றிதழ் (Varisu Saandrithazh)",
        "desc": "Revenue or court-issued certificate identifying lawful legal heirs of deceased owner.",
    },
    "Death Certificate": {
        "tamil": "இறப்புச் சான்றிதழ்",
        "desc": "Official municipal or panchayat record certifying date and fact of death.",
    },
    "Building Approval": {
        "tamil": "கட்டட அனுமதி வரைபடம்",
        "desc": "Sanctioned building plan from CMDA, DTCP, or Local Planning Authority.",
    },
    "Layout Approval": {
        "tamil": "மனைப்பிரிவு அனுமதி (DTCP / CMDA)",
        "desc": "Sanctioned layout approval for plotted developments in Tamil Nadu.",
    },
    "Other Documents": {
        "tamil": "பிற ஆவணங்கள்",
        "desc": "Property tax receipts, EB receipts, water tax, or supplementary legal notices.",
    },
}

# 38 Revenue Districts of Tamil Nadu
TAMIL_NADU_DISTRICTS: list[str] = [
    "Ariyalur",
    "Chengalpattu",
    "Chennai",
    "Coimbatore",
    "Cuddalore",
    "Dharmapuri",
    "Dindigul",
    "Erode",
    "Kallakurichi",
    "Kanchipuram",
    "Kanyakumari",
    "Karur",
    "Krishnagiri",
    "Madurai",
    "Mayiladuthurai",
    "Nagapattinam",
    "Namakkal",
    "Nilgiris",
    "Perambalur",
    "Pudukkottai",
    "Ramanathapuram",
    "Ranipet",
    "Salem",
    "Sivaganga",
    "Tenkasi",
    "Thanjavur",
    "Theni",
    "Thoothukudi",
    "Tiruchirappalli",
    "Tirunelveli",
    "Tirupathur",
    "Tiruppur",
    "Tiruvallur",
    "Tiruvannamalai",
    "Tiruvarur",
    "Vellore",
    "Viluppuram",
    "Virudhunagar",
]

# Standard extent units used in Tamil Nadu land administration
EXTENT_UNITS: list[str] = [
    "Sq. Ft",
    "Grounds (2400 sq.ft)",
    "Cents (435.6 sq.ft)",
    "Acres",
    "Sq. Meters",
    "Hectares",
]

# Standard Property Types in Tamil Nadu
PROPERTY_TYPES: list[str] = [
    "Residential Vacant Plot",
    "Residential Independent House / Villa",
    "Residential Apartment / Flat",
    "Commercial Land",
    "Commercial Complex / Office",
    "Agricultural Wet Land (நஞ்சை)",
    "Agricultural Dry Land (புஞ்சை)",
    "Industrial Land / Shed",
    "Mixed Use",
    "Other",
]

# User Roles (Phase 12 RBAC)
USER_ROLES: list[str] = [
    "Administrator",
    "Legal Reviewer",
    "Property Analyst",
    "Standard User",
]

# Audit Action Types
class AuditAction:
    SYSTEM_INIT = "SYSTEM_INIT"
    PROPERTY_CREATE = "PROPERTY_CREATE"
    PROPERTY_UPDATE = "PROPERTY_UPDATE"
    PROPERTY_DELETE = "PROPERTY_DELETE"
    DOCUMENT_UPLOAD = "DOCUMENT_UPLOAD"
    DOCUMENT_DELETE = "DOCUMENT_DELETE"
    INTEGRITY_VERIFY = "INTEGRITY_VERIFY"
    USER_CREATE = "USER_CREATE"
    USER_LOGIN = "USER_LOGIN"
    USER_LOGIN_FAILED = "USER_LOGIN_FAILED"
    USER_LOGOUT = "USER_LOGOUT"
    USER_ROLE_CHANGE = "USER_ROLE_CHANGE"
    USER_PASSWORD_CHANGE = "USER_PASSWORD_CHANGE"
    ACCESS_DENIED = "ACCESS_DENIED"
