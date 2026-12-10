"""
Document Authenticity & Integrity Inspection Engine.
Extracts document-level registration & schedule summaries, checks file integrity,
detects missing/incomplete pages, flags suspicious alterations/inconsistent numbers/dates,
and tracks independent official registration verification status.
"""

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pymupdf

from app.services.file_integrity import FileIntegrityService
from app.services.ownership.event_extractor import TRANSFER_CATEGORIES, normalize_date_str
from app.services.assessment.constants import (
    CATEGORY_DOCUMENTATION_INCOMPLETE,
    CATEGORY_OFFICIAL_VERIFICATION_PENDING,
    CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
    CATEGORY_POTENTIAL_LEGAL_RISK,
    make_finding,
)


REGISTRATION_REQUIRED_KEYWORDS = (
    "sale deed",
    "parent deed",
    "gift deed",
    "settlement deed",
    "partition deed",
    "release deed",
    "exchange deed",
    "mortgage deed",
    "power of attorney",
    "conveyance",
)

ALTERATION_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("Overwritten / struck-off text indicator", re.compile(r"\b(?:overwritten|over-written|struck\s+off|scored\s+out|whitener|correction\s+fluid|interpolated|unattested\s+alteration|altered\s+entry)\b", re.IGNORECASE)),
    ("Seal / signature anomaly indicator", re.compile(r"\b(?:signature\s+missing|unsigned|no\s+signature|illegible\s+seal|missing\s+seal|thumb\s+impression\s+missing|forged|tampered)\b", re.IGNORECASE)),
    ("Redacted or obscured section marker", re.compile(r"\[(?:redacted|illegible|unclear|blank)[^\]]*\]", re.IGNORECASE)),
]

PAGE_OF_N_RE = re.compile(r"\bpage\s+(\d+)\s+of\s+(\d+)\b", re.IGNORECASE)
EXPLICIT_PAGE_NO_RE = re.compile(r"(?:^|\n)\s*page\s+(\d+)\b", re.IGNORECASE)
DOC_NO_INLINE_RE = re.compile(r"(?:document\s*no\.?|doc\.?\s*no\.?|பத்திர\s*எண்)\s*[:.\-]?\s*(\d{1,6}\s*/\s*\d{4})", re.IGNORECASE)


def _legal_provision_lookup(topic_query: str) -> str:
    """
    Lookup verified-only legal provisions from Phase 7 RAG.
    Never returns unverified sources as operative legal citations.
    """
    try:
        from app.services.legal_rag.vector_store import LegalVectorStore
        hits = LegalVectorStore.hybrid_search(
            query=topic_query,
            top_k=1,
            include_unverified=False,
            include_drafts=False,
        )
        if hits:
            h = hits[0]
            loc = h.get("section_number") or h.get("rule_number") or "Provision"
            pg = h.get("page_number")
            pg_str = f"p.{pg}" if pg is not None else "Summary (no PDF page)"
            return f"{h.get('act_name')} — {loc} ({pg_str}, VERIFIED_OFFICIAL: {h.get('source_url') or 'N/A'})"
    except Exception:
        pass
    return "Pending human verification in Legal Source Registry (no VERIFIED_OFFICIAL provision approved for this topic yet)"


class DocumentAuthenticityInspector:
    """Inspects uploaded documents for completeness, registration particulars, and authenticity concerns."""

    @classmethod
    def inspect_documents(
        cls,
        documents: List[Dict[str, Any]],
        pages_by_doc: Dict[int, List[Dict[str, Any]]],
        extractions_by_doc: Dict[int, List[Dict[str, Any]]],
        official_verifs_by_doc: Dict[int, List[Dict[str, Any]]],
    ) -> Dict[str, Any]:
        """
        Inspect all documents for a property.
        Returns:
          - inventory: structured summary per document
          - authenticity_findings: list of 9-field evidence findings
          - registration_verification_summary: aggregate official verification status
        """
        inventory: List[Dict[str, Any]] = []
        findings: List[Dict[str, Any]] = []
        any_official_verified = False
        any_official_pending = False
        any_official_mismatch = False

        for doc in documents:
            doc_id = doc["document_id"]
            doc_name = doc.get("original_filename") or f"Document #{doc_id}"
            doc_cat = doc.get("document_category") or "Other Document"
            cat_lower = doc_cat.lower()

            doc_pages = sorted(pages_by_doc.get(doc_id, []), key=lambda p: p.get("page_number") or 0)
            doc_exts = extractions_by_doc.get(doc_id, [])
            doc_verifs = official_verifs_by_doc.get(doc_id, [])

            ext_map: Dict[str, Dict[str, Any]] = {}
            for e in doc_exts:
                fname = e.get("field_name")
                if fname and (fname not in ext_map or (e.get("extracted_value") and not ext_map[fname].get("extracted_value"))):
                    ext_map[fname] = e

            def val(field_name: str) -> Optional[str]:
                return (ext_map.get(field_name) or {}).get("extracted_value")

            def pg_of(field_name: str, default: int = 1) -> int:
                return (ext_map.get(field_name) or {}).get("page_number") or default

            # Check official verification status for this document
            latest_verif = doc_verifs[-1] if doc_verifs else None
            if latest_verif and latest_verif.get("verification_status") == "OFFICIAL_VERIFIED":
                reg_verif_status = "OFFICIAL_VERIFIED"
                any_official_verified = True
            elif latest_verif and latest_verif.get("verification_status") == "OFFICIAL_MISMATCH":
                reg_verif_status = "OFFICIAL_MISMATCH"
                any_official_mismatch = True
                findings.append(make_finding(
                    finding="Official Registration Verification Mismatch",
                    risk_category=CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
                    document_name=doc_name,
                    page_number=pg_of("document_number"),
                    extracted_details=f"Document No: {val('document_number') or 'N/A'}, SRO: {val('registration_office') or 'N/A'}",
                    conflicting_record=f"{latest_verif.get('official_source_name')} (Ref: {latest_verif.get('official_reference_number') or 'N/A'})",
                    verified_legal_provision=_legal_provision_lookup("Registration Act Section 17 registered instrument"),
                    reason_for_concern=latest_verif.get("verification_notes") or "Official portal record did not match supplied document particulars.",
                    verification_required="Obtain certified copy directly from the Sub-Registrar Office (SRO) and verify original thumb impressions/endorsements.",
                    severity="HIGH",
                ))
            else:
                reg_verif_status = CATEGORY_OFFICIAL_VERIFICATION_PENDING
                any_official_pending = True

            # Check physical file integrity & PDF page completeness
            file_path = doc.get("file_path")
            file_hash = doc.get("file_hash")
            physical_pages: Optional[int] = None
            file_integrity_status = "NOT_CHECKED"

            if file_path:
                fp = Path(file_path)
                if not fp.is_file():
                    file_integrity_status = "FILE_MISSING"
                    findings.append(make_finding(
                        finding="Original Document File Missing From Storage",
                        risk_category=CATEGORY_DOCUMENTATION_INCOMPLETE,
                        document_name=doc_name,
                        page_number=1,
                        extracted_details=f"Recorded path: {file_path}",
                        conflicting_record="Disk Storage",
                        verified_legal_provision="N/A (File Custody Check)",
                        reason_for_concern="The archived original file could not be located on disk for cryptographic or visual verification.",
                        verification_required="Re-upload the complete original document and verify SHA-256 integrity.",
                        severity="HIGH",
                    ))
                else:
                    if file_hash:
                        chk = FileIntegrityService.verify_file_integrity(fp, file_hash)
                        file_integrity_status = "VERIFIED_MATCH" if chk.get("verified") else "HASH_MISMATCH"
                        if not chk.get("verified"):
                            findings.append(make_finding(
                                finding="Stored File SHA-256 Checksum Mismatch",
                                risk_category=CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
                                document_name=doc_name,
                                page_number=1,
                                extracted_details=f"Expected {file_hash}, Computed {chk.get('computed_hash')}",
                                conflicting_record="SHA-256 Integrity Ledger",
                                verified_legal_provision="N/A (Cryptographic File Integrity Check)",
                                reason_for_concern="The stored file bytes do not match the original SHA-256 checksum captured at upload.",
                                verification_required="Compare against the physical original deed and re-verify document authenticity.",
                                severity="HIGH",
                            ))
                    else:
                        file_integrity_status = "PRESENT_NO_HASH"

                    if fp.suffix.lower() == ".pdf":
                        try:
                            pdf_doc = pymupdf.open(str(fp))
                            physical_pages = len(pdf_doc)
                            pdf_doc.close()
                        except Exception:
                            physical_pages = None

            # Page completeness checks
            extracted_count = len(doc_pages)
            if physical_pages is not None and extracted_count > 0 and extracted_count < physical_pages:
                findings.append(make_finding(
                    finding="Incomplete Extracted Pages Compared to PDF Length",
                    risk_category=CATEGORY_DOCUMENTATION_INCOMPLETE,
                    document_name=doc_name,
                    page_number=extracted_count,
                    extracted_details=f"Extracted pages: {extracted_count}; PDF page count: {physical_pages}",
                    conflicting_record=f"{doc_name} (Physical PDF: {physical_pages} pages)",
                    verified_legal_provision="N/A (Document Completeness Check)",
                    reason_for_concern="Not all pages of the PDF were extracted/processed; execution signatures, SRO endorsements, or schedules on trailing pages may be missing.",
                    verification_required="Re-run OCR/extraction on all PDF pages and verify the final endorsement/schedule pages.",
                    severity="HIGH",
                ))

            # Inspect page-level text for missing/blank pages, declared "Page X of N" gaps, alterations, conflicting doc numbers
            declared_totals: List[Tuple[int, int, int]] = []
            seen_explicit_pages: List[int] = []
            inline_doc_nos: Dict[str, int] = {}
            blank_pages: List[int] = []
            low_conf_pages: List[int] = []

            for pg in doc_pages:
                pnum = pg.get("page_number") or 1
                txt = (pg.get("reviewed_text") or pg.get("translated_text") or pg.get("extracted_text") or "").strip()
                conf = pg.get("confidence_score")

                if len(txt) < 20:
                    blank_pages.append(pnum)
                if conf is not None and conf < 45.0:
                    low_conf_pages.append(pnum)

                for desc, pat in ALTERATION_PATTERNS:
                    m = pat.search(txt)
                    if m:
                        findings.append(make_finding(
                            finding=f"Suspicious Document Text / Formatting Cue ({desc})",
                            risk_category=CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
                            document_name=doc_name,
                            page_number=pnum,
                            extracted_details=f"Matched cue: '{m.group(0)}' in excerpt: {txt[max(0, m.start()-40):m.end()+60]!r}",
                            conflicting_record="Document Visual/Text Integrity",
                            verified_legal_provision=_legal_provision_lookup("Registration Act Section 17"),
                            reason_for_concern="Detected textual marker suggesting possible alteration, unattested correction, missing seal/signature, or redaction. This does NOT prove forgery.",
                            verification_required="Inspect the physical original document and verify certified SRO copy / endorsements.",
                            severity="HIGH",
                        ))

                for m_tot in PAGE_OF_N_RE.finditer(txt):
                    declared_totals.append((pnum, int(m_tot.group(1)), int(m_tot.group(2))))

                for m_ep in EXPLICIT_PAGE_NO_RE.finditer(txt):
                    seen_explicit_pages.append(int(m_ep.group(1)))

                for m_dn in DOC_NO_INLINE_RE.finditer(txt):
                    norm_dn = re.sub(r"\s+", "", m_dn.group(1))
                    if norm_dn not in inline_doc_nos:
                        inline_doc_nos[norm_dn] = pnum

            if blank_pages:
                findings.append(make_finding(
                    finding="Blank or Unreadable Page(s) Detected",
                    risk_category=CATEGORY_DOCUMENTATION_INCOMPLETE,
                    document_name=doc_name,
                    page_number=blank_pages[0],
                    extracted_details=f"Blank/nearly empty pages: {blank_pages}",
                    conflicting_record=f"{doc_name} Page Content",
                    verified_legal_provision="N/A (Page Completeness Check)",
                    reason_for_concern="One or more pages contain little or no readable text, which may hide critical endorsements, schedules, or missing scan content.",
                    verification_required="Inspect original pages visually and perform high-DPI OCR or re-scan.",
                    severity="MEDIUM",
                ))

            if low_conf_pages:
                findings.append(make_finding(
                    finding="Low Scan / OCR Legibility on Document Page(s)",
                    risk_category=CATEGORY_DOCUMENTATION_INCOMPLETE,
                    document_name=doc_name,
                    page_number=low_conf_pages[0],
                    extracted_details=f"Pages with low OCR confidence (< 45%): {low_conf_pages}",
                    conflicting_record="OCR Quality Control",
                    verified_legal_provision="N/A (OCR Legibility Check)",
                    reason_for_concern="Lower scan legibility on stamped/signature/annexure pages limits automated text reading; manual visual verification is needed.",
                    verification_required="Manually review the original scanned page(s) in Document Processing Quality Control.",
                    severity="LOW",
                ))

            effective_page_count = physical_pages if physical_pages is not None else extracted_count
            if declared_totals:
                max_declared = max(tot for _, _, tot in declared_totals)
                if effective_page_count and effective_page_count < max_declared:
                    sample_pnum, x_p, n_tot = max(declared_totals, key=lambda t: t[2])
                    findings.append(make_finding(
                        finding="Incomplete Document Pages (Declared Total Exceeds Uploaded Pages)",
                        risk_category=CATEGORY_DOCUMENTATION_INCOMPLETE,
                        document_name=doc_name,
                        page_number=sample_pnum,
                        extracted_details=f"Page marker states 'Page {x_p} of {n_tot}', but only {effective_page_count} page(s) supplied.",
                        conflicting_record=f"{doc_name} Declared Pagination ({n_tot} pages)",
                        verified_legal_provision="N/A (Document Completeness Check)",
                        reason_for_concern="Trailing pages (often containing SRO registration endorsement, property schedule, or witness signatures) appear to be missing.",
                        verification_required=f"Obtain and upload all {n_tot} pages of {doc_name}.",
                        severity="HIGH",
                    ))

            if seen_explicit_pages:
                unique_sorted = sorted(set(seen_explicit_pages))
                if len(unique_sorted) >= 2:
                    expected_seq = list(range(unique_sorted[0], unique_sorted[-1] + 1))
                    missing_seq = [n for n in expected_seq if n not in unique_sorted]
                    if missing_seq:
                        findings.append(make_finding(
                            finding="Gap in Document Page Numbering Sequence",
                            risk_category=CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
                            document_name=doc_name,
                            page_number=unique_sorted[0],
                            extracted_details=f"Found explicit page labels {unique_sorted}; missing page number(s): {missing_seq}.",
                            conflicting_record=f"{doc_name} Internal Pagination",
                            verified_legal_provision="N/A (Pagination Continuity Check)",
                            reason_for_concern=(
                                "Missing intermediate pages may omit covenants, conditions, or boundary schedules. "
                                "This pagination irregularity requires verification and does NOT prove forgery."
                            ),
                            verification_required=f"Supply missing page(s) {missing_seq} and compare with certified SRO copy.",
                            severity="HIGH",
                        ))

            # Registration particulars & date consistency checks
            doc_no = val("document_number")
            reg_year = val("registration_year")
            sro = val("registration_office")
            exec_date_raw = val("execution_date")
            reg_date_raw = val("registration_date")
            exec_iso = normalize_date_str(exec_date_raw)
            reg_iso = normalize_date_str(reg_date_raw)

            is_reg_deed = any(k in cat_lower for k in REGISTRATION_REQUIRED_KEYWORDS)
            if is_reg_deed:
                missing_reg_fields = []
                if not doc_no:
                    missing_reg_fields.append("Document Number")
                if not sro:
                    missing_reg_fields.append("Sub-Registrar Office (SRO)")
                if not reg_date_raw and not exec_date_raw:
                    missing_reg_fields.append("Execution/Registration Date")
                if missing_reg_fields:
                    findings.append(make_finding(
                        finding="Missing Registration Particulars on Conveyance/Legal Deed",
                        risk_category=CATEGORY_DOCUMENTATION_INCOMPLETE,
                        document_name=doc_name,
                        page_number=1,
                        extracted_details=f"Missing fields: {', '.join(missing_reg_fields)}",
                        conflicting_record="Registration Particulars Checklist",
                        verified_legal_provision=_legal_provision_lookup("Section 17 Registration Act compulsory registration Section 54 Sale"),
                        reason_for_concern="Without registration number, SRO, and registration date, it cannot be verified whether the deed was duly registered as required by law.",
                        verification_required="Upload the SRO endorsement page(s) and verify registration details through TNREGINET / SRO.",
                        severity="HIGH",
                    ))

            # Conflicting document numbers inside same document (excluding parent deed cross-refs when labeled differently)
            if doc_no and len(inline_doc_nos) > 1:
                norm_primary = re.sub(r"\s+", "", doc_no)
                parent_ref = (val("parent_document_reference") or "").replace(" ", "")
                unexpected = [
                    (dn, p) for dn, p in inline_doc_nos.items()
                    if dn != norm_primary and dn not in parent_ref
                ]
                if unexpected and is_reg_deed:
                    findings.append(make_finding(
                        finding="Multiple / Potentially Conflicting Document Numbers Cited Within Deed",
                        risk_category=CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
                        document_name=doc_name,
                        page_number=unexpected[0][1],
                        extracted_details=f"Primary Doc No: {doc_no}; additional Document No(s) detected: {[u[0] for u in unexpected]}",
                        conflicting_record=f"{doc_name} Page {unexpected[0][1]}",
                        verified_legal_provision=_legal_provision_lookup("Registration Act Section 17"),
                        reason_for_concern="Unexplained extra document numbers on a deed (outside the stated parent deed reference) could reflect linked construction agreements, prior deeds, or inconsistent numbering.",
                        verification_required="Verify whether the additional number refers to a companion agreement (e.g., Construction Agreement) or an inconsistent endorsement.",
                        severity="LOW",
                    ))

            if exec_iso and reg_iso and reg_iso < exec_iso:
                findings.append(make_finding(
                    finding="Registration Date Earlier Than Execution Date",
                    risk_category=CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
                    document_name=doc_name,
                    page_number=pg_of("registration_date"),
                    extracted_details=f"Execution Date: {exec_date_raw} ({exec_iso}); Registration Date: {reg_date_raw} ({reg_iso})",
                    conflicting_record=f"{doc_name} Execution vs Registration Clause",
                    verified_legal_provision=_legal_provision_lookup("Registration Act Section 17 Section 23 time for presenting"),
                    reason_for_concern="A deed cannot legally be registered before it was executed; indicates OCR misread, clerical error, or potential document irregularity.",
                    verification_required="Verify exact execution and SRO presentation/registration dates on the certified deed copy.",
                    severity="HIGH",
                ))

            if reg_iso and reg_year and reg_year.isdigit() and reg_iso[:4] != reg_year:
                findings.append(make_finding(
                    finding="Registration Year Mismatch With Registration Date",
                    risk_category=CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
                    document_name=doc_name,
                    page_number=pg_of("registration_year"),
                    extracted_details=f"Registration Year: {reg_year}; Registration Date: {reg_date_raw} ({reg_iso})",
                    conflicting_record=f"{doc_name} Registration Particulars",
                    verified_legal_provision=_legal_provision_lookup("Registration Act"),
                    reason_for_concern="Extracted registration year disagrees with the year in the registration date.",
                    verification_required="Verify Book 1 registration year and document number against SRO endorsement.",
                    severity="MEDIUM",
                ))

            inventory.append({
                "document_id": doc_id,
                "document_name": doc_name,
                "document_category": doc_cat,
                "is_transfer_deed": cat_lower in TRANSFER_CATEGORIES or is_reg_deed,
                "page_count": effective_page_count,
                "extracted_pages_count": extracted_count,
                "file_integrity": file_integrity_status,
                "document_number": doc_no,
                "registration_year": reg_year,
                "registration_office": sro,
                "execution_date": exec_date_raw,
                "execution_date_iso": exec_iso,
                "registration_date": reg_date_raw,
                "registration_date_iso": reg_iso,
                "seller_details": val("seller_details"),
                "purchaser_details": val("purchaser_details"),
                "previous_owner_details": val("previous_owner_details"),
                "owner_name": val("owner_name"),
                "patta_number": val("patta_number"),
                "survey_number": val("survey_number"),
                "subdivision_number": val("subdivision_number"),
                "extent": val("property_extent") or val("extent"),
                "extent_unit": val("measurement_unit") or val("extent_unit"),
                "boundaries": {
                    "north": val("north_boundary"),
                    "south": val("south_boundary"),
                    "east": val("east_boundary"),
                    "west": val("west_boundary"),
                },
                "property_description": val("property_description"),
                "parent_document_reference": val("parent_document_reference"),
                "district": val("district"),
                "taluk": val("taluk"),
                "village": val("village"),
                "registration_verification_status": reg_verif_status,
            })

        if any_official_mismatch:
            overall_reg_status = "OFFICIAL VERIFICATION MISMATCH"
        elif any_official_verified and not any_official_pending:
            overall_reg_status = "OFFICIALLY VERIFIED (ALL SUPPLIED DOCUMENTS)"
        elif any_official_verified and any_official_pending:
            overall_reg_status = "PARTIAL — OFFICIAL VERIFICATION PENDING FOR SOME DOCUMENTS"
        else:
            overall_reg_status = CATEGORY_OFFICIAL_VERIFICATION_PENDING

        if any_official_pending and documents:
            pending_names = [i["document_name"] for i in inventory if i["registration_verification_status"] == CATEGORY_OFFICIAL_VERIFICATION_PENDING]
            findings.append(make_finding(
                finding="Independent Official Registration / Revenue Verification Not Yet Performed",
                risk_category=CATEGORY_OFFICIAL_VERIFICATION_PENDING,
                document_name=", ".join(pending_names[:3]) + ("..." if len(pending_names) > 3 else ""),
                page_number=1,
                extracted_details=f"No authorised official portal check (TNREGINET / Tamil Nilam / e-Services) recorded for {len(pending_names)} document(s).",
                conflicting_record="Official Verification Ledger",
                verified_legal_provision=_legal_provision_lookup("Registration Act Section 17 TN Patta Pass Book Act Section 6"),
                reason_for_concern="AI analysis of uploaded PDFs cannot confirm whether the registration numbers, stamps, or Patta entries genuinely exist in Government records.",
                verification_required="Obtain official Encumbrance Certificate & certified copies from TNREGINET (tnreginet.gov.in) and verify Patta/FMB on eservices.tn.gov.in.",
                severity="MEDIUM",
            ))

        return {
            "inventory": inventory,
            "authenticity_findings": findings,
            "registration_verification_status": overall_reg_status,
        }
