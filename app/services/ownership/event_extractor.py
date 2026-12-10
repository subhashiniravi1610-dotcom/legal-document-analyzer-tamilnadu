"""
Ownership Event Extractor (Phase 6).
Extracts structured ownership-related events and party relationships from:
- Phase 4 PropertyExtraction records
- Phase 2/3 ExtractedPage & Translation text (fallback/supplemental)

Strictly distinguishes ownership-transferring deeds from supporting revenue/search
records, encumbrances, PoAs, Wills, and succession certificates.
"""

import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.database.connection import get_db_session
from app.database.models import Document, ExtractedPage, PropertyExtraction, Translation
from app.config import logger


# Categories that represent actual inter-vivos / court-ordered ownership transfers
TRANSFER_CATEGORIES = {
    "sale deed",
    "parent deed",
    "gift deed",
    "settlement deed",
    "partition deed",
    "release deed",
    "exchange deed",
    "court order",
    "court orders",
    "conveyance",
}

# Categories that are supporting, encumbrance, agency, testamentary, or revenue records
NON_TRANSFER_CATEGORIES = {
    "patta",
    "chitta",
    "adangal",
    "a-register",
    "encumbrance certificate",
    "ec",
    "mortgage deed",
    "power of attorney",
    "will",
    "death certificate",
    "legal heir certificate",
    "fmb sketch",
}


def normalize_date_str(date_str: Optional[str]) -> Optional[str]:
    """Parse common Indian legal date formats into ISO YYYY-MM-DD for reliable sorting."""
    if not date_str:
        return None
    s = date_str.strip()
    if not s or s.lower() in {"not available", "n/a", "nil", "none"}:
        return None

    # Handle DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY
    m = re.search(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31 and 1900 <= y <= 2100:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    # Handle YYYY-MM-DD
    m_iso = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    # Handle textual month e.g. "03rd day of June 2022" or "03 June 2022"
    m_txt = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?([A-Za-z]+)[,\s]+(\d{4})\b",
        s,
        re.IGNORECASE,
    )
    if m_txt:
        d = int(m_txt.group(1))
        mon_str = m_txt.group(2).capitalize()
        y = int(m_txt.group(3))
        for fmt in ("%B", "%b"):
            try:
                mo = datetime.strptime(mon_str, fmt).month
                return f"{y:04d}-{mo:02d}-{d:02d}"
            except ValueError:
                continue

    return None


def extract_canonical_doc_number(text: Optional[str]) -> Optional[str]:
    """Extract canonical 'NNNN/YYYY' document number from a string or reference."""
    if not text:
        return None
    s = text.strip()
    # Match "8408/2022" or "6256 of 2021" or "Doc No. 6256/2021"
    m = re.search(r"\b(\d{1,6})\s*(?:/|of)\s*(\d{4})\b", s, re.IGNORECASE)
    if m:
        return f"{m.group(1)}/{m.group(2)}"
    return None


def split_party_names(raw_party_text: Optional[str]) -> List[str]:
    """
    Split a party description string into clean individual person/entity names
    without assuming equal shares or merging distinct identities.
    """
    if not raw_party_text:
        return []
    txt = raw_party_text.strip()
    if not txt or txt.lower() in {"not available", "n/a", "nil", "none"}:
        return []

    # If JSON list already
    if txt.startswith("["):
        try:
            loaded = json.loads(txt)
            if isinstance(loaded, list):
                return [str(x).strip() for x in loaded if str(x).strip()]
        except Exception:
            pass

    # Replace "(and ...)" or " and " or " & " or "/" or ";" or numbered list markers
    cleaned = re.sub(r"\(PAN:[^)]*\)", "", txt, flags=re.IGNORECASE)
    cleaned = re.sub(r"\(Aadhaar:[^)]*\)", "", cleaned, flags=re.IGNORECASE)
    # Remove trailing descriptive clauses like ", Son of ...", ", aged about ...", ", residing at ..."
    parts = re.split(r"\s*(?:\band\b|&|;|/|\n|\(\s*and\s+)\s*", cleaned, flags=re.IGNORECASE)

    names: List[str] = []
    for p in parts:
        p = re.sub(r"^\d+\.\s*", "", p).strip(" ()[].,;:-")
        if not p:
            continue
        # Cut off parentage/address clauses to isolate the person/entity name
        name_only = re.split(
            r",\s*(?:s/o|d/o|w/o|son\s+of|daughter\s+of|wife\s+of|aged|residing|hereinafter|represented)",
            p,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" .,;:-")
        if name_only and len(name_only) >= 2 and name_only.lower() not in {"not available", "n/a", "nil"}:
            names.append(name_only)

    # Deduplicate preserving order
    seen = set()
    unique: List[str] = []
    for n in names:
        if n not in seen:
            seen.add(n)
            unique.append(n)
    return unique


class OwnershipEventExtractor:
    """Extracts structured OwnershipEvent & party relationship dicts for a property."""

    @classmethod
    def classify_transaction_type(cls, document_category: str, text_sample: str = "") -> Tuple[str, bool]:
        """
        Determine canonical transaction type and whether it represents an ownership transfer.
        Returns (transaction_type, is_ownership_transfer).
        """
        cat = (document_category or "").strip().lower()
        sample = (text_sample or "").lower()

        if "sale" in cat or "sale deed" in cat:
            return "SALE_DEED", True
        if "parent" in cat:
            return "PARENT_DEED", True
        if "gift" in cat:
            return "GIFT_DEED", True
        if "settlement" in cat:
            return "SETTLEMENT_DEED", True
        if "partition" in cat:
            return "PARTITION_DEED", True
        if "release" in cat:
            return "RELEASE_DEED", True
        if "exchange" in cat:
            return "EXCHANGE_DEED", True
        if "mortgage" in cat:
            return "MORTGAGE_DEED", False
        if "power of attorney" in cat or "poa" in cat:
            return "POWER_OF_ATTORNEY", False
        if "will" in cat or "testament" in cat:
            # A Will does not automatically establish completed ownership transfer
            return "WILL", False
        if "death" in cat:
            return "DEATH_CERTIFICATE", False
        if "legal heir" in cat:
            return "LEGAL_HEIR_CERTIFICATE", False
        if "court" in cat:
            # Court orders may vest/partition or merely stay/injunct; check text
            is_transfer = any(k in sample for k in ["decree", "partition", "vested", "allotted", "convey"])
            return "COURT_ORDER", is_transfer
        if "other" in cat:
            if "testator" in sample or "last will" in sample or "will" in sample:
                return "WILL", False
            if "exchange" in sample:
                return "EXCHANGE_DEED", True
            if "court" in sample or "decree" in sample:
                is_transfer = any(k in sample for k in ["decree", "partition", "vested", "allotted", "convey"])
                return "COURT_ORDER", is_transfer
        if "patta" in cat:
            return "PATTA_REVENUE_RECORD", False
        if "chitta" in cat:
            return "CHITTA_REVENUE_RECORD", False
        if "adangal" in cat:
            return "ADANGAL_REVENUE_RECORD", False
        if "a-register" in cat:
            return "A_REGISTER_RECORD", False
        if "encumbrance" in cat or cat == "ec":
            return "EC_SEARCH_RECORD", False
        if "fmb" in cat:
            return "FMB_SKETCH", False

        return (document_category or "OTHER").upper().replace(" ", "_"), False

    @classmethod
    def extract_events_for_property(cls, property_id: int) -> List[Dict[str, Any]]:
        """
        Inspect all uploaded documents for `property_id`, combining Phase 4 PropertyExtraction
        records with Phase 2/3 page text to produce chronological-ready ownership events.
        """
        events: List[Dict[str, Any]] = []

        with get_db_session() as session:
            docs = (
                session.query(Document)
                .filter_by(property_id=property_id)
                .order_by(Document.document_id.asc())
                .all()
            )
            if not docs:
                return []

            for doc in docs:
                extractions = (
                    session.query(PropertyExtraction)
                    .filter_by(document_id=doc.document_id)
                    .all()
                )
                ext_map = {e.field_name: e for e in extractions}

                pages = (
                    session.query(ExtractedPage)
                    .filter_by(document_id=doc.document_id)
                    .order_by(ExtractedPage.page_number.asc())
                    .all()
                )
                translations = {
                    t.page_id: t.translated_text
                    for t in session.query(Translation).filter_by(document_id=doc.document_id).all()
                }
                combined_text = "\n".join(
                    (translations.get(p.page_id) or p.reviewed_text or p.extracted_text or "")
                    for p in pages
                )

                tx_type, is_transfer = cls.classify_transaction_type(doc.document_category, combined_text)

                def val(key: str) -> Optional[str]:
                    rec = ext_map.get(key)
                    if not rec or not rec.extracted_value:
                        return None
                    v = rec.extracted_value.strip()
                    if v.lower() in {"not available", "n/a", "nil / not applicable"}:
                        return None
                    return v

                def page_of(key: str) -> Optional[int]:
                    rec = ext_map.get(key)
                    return rec.page_number if rec and rec.page_number else 1

                def src_of(key: str) -> Optional[str]:
                    rec = ext_map.get(key)
                    return rec.source_text if rec else None

                # Registration & dates
                reg_no = extract_canonical_doc_number(val("document_number") or val("reference_number") or combined_text)
                if not reg_no and val("patta_number"):
                    reg_no = f"Patta {val('patta_number')}"

                reg_year_str = val("registration_year")
                reg_year: Optional[int] = None
                if reg_year_str and reg_year_str.isdigit():
                    reg_year = int(reg_year_str)
                elif reg_no and "/" in reg_no:
                    tail = reg_no.split("/")[-1]
                    if tail.isdigit() and len(tail) == 4:
                        reg_year = int(tail)

                exec_date = val("execution_date")
                reg_date = val("registration_date")
                norm_tx_date = normalize_date_str(reg_date) or normalize_date_str(exec_date)

                # Fallback date extraction from text (e.g., Patta digital date or Deed text)
                if not norm_tx_date:
                    m_date = re.search(r"\b(\d{2}[/.\-]\d{2}[/.\-]\d{4})\b", val("remarks") or combined_text)
                    if m_date:
                        norm_tx_date = normalize_date_str(m_date.group(1))
                        if not reg_date:
                            reg_date = m_date.group(1)

                if not norm_tx_date and reg_year:
                    norm_tx_date = f"{reg_year:04d}-01-01"

                # Parties based on document type
                transferor, transferee, other_parties = cls._resolve_parties(
                    tx_type, val, combined_text
                )

                # Property schedule identifiers
                survey_no = val("survey_number")
                subdiv_no = val("subdivision_number")
                village = val("village")
                extent = val("property_extent") or val("extent")
                extent_unit = val("measurement_unit") or val("extent_unit")
                parent_ref = val("parent_document_reference")

                # Supporting text & source page
                primary_page = page_of("document_number") if val("document_number") else (
                    page_of("seller_details") if val("seller_details") else (
                        page_of("patta_number") if val("patta_number") else 1
                    )
                )
                supporting_snippets = [
                    s for s in [
                        src_of("document_number"),
                        src_of("seller_details"),
                        src_of("purchaser_details"),
                        src_of("parent_document_reference"),
                        src_of("survey_number"),
                        src_of("patta_number"),
                    ] if s
                ]
                supporting_text = " | ".join(supporting_snippets[:4]) if supporting_snippets else (combined_text[:300] if combined_text else None)

                # Check if document has explicit share specification
                share_note = cls._detect_explicit_shares(combined_text)

                events.append({
                    "property_id": property_id,
                    "document_id": doc.document_id,
                    "document_name": doc.original_filename,
                    "document_category": doc.document_category,
                    "transaction_type": tx_type,
                    "is_ownership_transfer": is_transfer,
                    "transaction_date": norm_tx_date,
                    "execution_date": exec_date,
                    "registration_date": reg_date,
                    "registration_number": reg_no,
                    "registration_year": reg_year,
                    "registration_office": val("registration_office") or val("sro_office"),
                    "transferor_details": transferor,
                    "transferee_details": transferee,
                    "other_parties": other_parties,
                    "transferor_names": split_party_names(transferor),
                    "transferee_names": split_party_names(transferee),
                    "other_party_names": split_party_names(other_parties),
                    "survey_number": survey_no,
                    "subdivision_number": subdiv_no,
                    "village": village,
                    "extent": extent,
                    "extent_unit": extent_unit,
                    "parent_document_reference": parent_ref,
                    "parent_doc_number": extract_canonical_doc_number(parent_ref),
                    "source_page": primary_page,
                    "supporting_text": supporting_text,
                    "share_details": share_note,
                    "verification_status": "AI_EXTRACTED",
                })

        return events

    @classmethod
    def _resolve_parties(
        cls,
        tx_type: str,
        val_fn,
        combined_text: str,
    ) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """Map extracted fields and fallback regex patterns to transferor, transferee, and other parties."""
        transferor = val_fn("seller_details") or val_fn("donor_details") or val_fn("settlor_details") or val_fn("releasor_details")
        transferee = val_fn("purchaser_details") or val_fn("donee_details") or val_fn("settlee_details") or val_fn("releasee_details")
        other_parties = val_fn("previous_owner_details")

        if tx_type in {"PATTA_REVENUE_RECORD", "CHITTA_REVENUE_RECORD", "ADANGAL_REVENUE_RECORD", "A_REGISTER_RECORD"}:
            owner = val_fn("owner_name")
            rel = val_fn("owner_relationship")
            transferee = f"{owner} ({rel})" if owner and rel else owner
            transferor = None
        elif tx_type == "GIFT_DEED":
            transferor = transferor or cls._regex_party(combined_text, r"(?:DONOR|GIVER)[:\s]+([^\n;]+)")
            transferee = transferee or cls._regex_party(combined_text, r"(?:DONEE|RECEIVER)[:\s]+([^\n;]+)")
        elif tx_type == "SETTLEMENT_DEED":
            transferor = transferor or cls._regex_party(combined_text, r"(?:SETTLOR)[:\s]+([^\n;]+)")
            transferee = transferee or cls._regex_party(combined_text, r"(?:SETTLEE)[:\s]+([^\n;]+)")
        elif tx_type == "RELEASE_DEED":
            transferor = transferor or cls._regex_party(combined_text, r"(?:RELEASOR)[:\s]+([^\n;]+)")
            transferee = transferee or cls._regex_party(combined_text, r"(?:RELEASEE)[:\s]+([^\n;]+)")
        elif tx_type == "PARTITION_DEED":
            p_match = cls._regex_party(combined_text, r"(?:PARTIES|CO-OWNERS|SHARERS)[:\s]+([^\n]+)")
            other_parties = other_parties or p_match or transferor or transferee
        elif tx_type == "MORTGAGE_DEED":
            transferor = transferor or cls._regex_party(combined_text, r"(?:MORTGAGOR)[:\s]+([^\n;]+)")
            transferee = transferee or cls._regex_party(combined_text, r"(?:MORTGAGEE)[:\s]+([^\n;]+)")
        elif tx_type == "POWER_OF_ATTORNEY":
            transferor = transferor or cls._regex_party(combined_text, r"(?:PRINCIPAL)[:\s]+([^\n;]+)")
            transferee = transferee or cls._regex_party(combined_text, r"(?:ATTORNEY|AGENT)[:\s]+([^\n;]+)")
        elif tx_type == "WILL":
            transferor = transferor or cls._regex_party(combined_text, r"(?:TESTATOR|TESTATRIX)[:\s]+([^\n;]+)")
            transferee = transferee or cls._regex_party(combined_text, r"(?:BENEFICIARY|LEGATEE)[:\s]+([^\n;]+)")
        elif tx_type == "DEATH_CERTIFICATE":
            transferor = transferor or cls._regex_party(combined_text, r"(?:NAME\s+OF\s+DECEASED|DECEASED)[:\s]+([^\n;]+)")
        elif tx_type == "LEGAL_HEIR_CERTIFICATE":
            transferor = transferor or cls._regex_party(combined_text, r"(?:DECEASED)[:\s]+([^\n;]+)")
            transferee = transferee or cls._regex_party(combined_text, r"(?:LEGAL\s+HEIRS?|HEIRS)[:\s]+([^\n]+)")

        return transferor, transferee, other_parties

    @staticmethod
    def _regex_party(text: str, pattern: str) -> Optional[str]:
        m = re.search(pattern, text or "", re.IGNORECASE)
        return m.group(1).strip() if m else None

    @staticmethod
    def _detect_explicit_shares(text: str) -> str:
        """Detect explicit ownership share statements; never assume equal shares."""
        if not text:
            return "Not Specified"
        m = re.search(r"(\d+(?:\.\d+)?%\s*(?:share|undivided\s+share)|equal\s+shares?|1/\d+\s+share)", text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
        return "Not Specified (Do not assume equal shares)"
