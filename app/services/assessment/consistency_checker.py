"""
Cross-Document Consistency & Legal Documentation Checker.
Assesses seller ownership continuity, parent deed linkage, revenue-vs-deed alignment,
survey/subdivision consistency, extent/area reconciliation, duplicate/overlapping sales,
and required supporting document completeness, linking only Phase 7 VERIFIED_OFFICIAL law.
"""

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from app.services.assessment.constants import (
    CATEGORY_DOCUMENTATION_INCOMPLETE,
    CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
    CATEGORY_POTENTIAL_LEGAL_RISK,
    make_finding,
)
from app.services.assessment.document_inspector import _legal_provision_lookup
from app.services.ownership.chronology_validator import (
    _clean_name_for_compare,
    _extract_survey_tokens,
    _name_similarity,
)


SQFT_PER_SQM = 10.7639104
SQFT_PER_ARE = 1076.39104
SQFT_PER_HECTARE = 107639.104
SQFT_PER_CENT = 435.6
SQFT_PER_ACRE = 43560.0

STOP_NAME_NOISE = re.compile(
    r"(?:\b(?:s/o|d/o|w/o|c/o|son\s+of|daughter\s+of|wife\s+of|aged|residing|pan|aadhaar)\b|,|\().*$",
    re.IGNORECASE,
)


def _extract_primary_person_name(raw: Optional[str]) -> str:
    if not raw:
        return ""
    first = STOP_NAME_NOISE.sub("", raw.strip()).strip()
    return _clean_name_for_compare(first)


def _extract_subdiv_pairs(survey: Optional[str], subdiv: Optional[str] = None) -> Set[str]:
    """Return canonical base/subdiv identifiers (like '174/34') when explicit subdivision exists."""
    pairs: Set[str] = set()
    if survey:
        for m in re.findall(r"\d+/\d+[A-Za-z]*", survey):
            pairs.add(m.lower())
    if survey and subdiv:
        base_nums = re.findall(r"\d+", survey.split("/")[0])
        sub_nums = re.findall(r"\d+[A-Za-z]*", subdiv)
        if base_nums and sub_nums:
            pairs.add(f"{base_nums[0]}/{sub_nums[0].lower()}")
    return pairs


def parse_extent_sqft(extent_str: Optional[str], unit_str: Optional[str] = None) -> Tuple[Optional[float], Optional[str]]:
    """
    Convert common Tamil Nadu land area expressions into square feet for cross-document comparison.
    Distinguishes UDS ('out of X sq.ft') from standalone extent.
    Returns (sqft_value, description_label).
    """
    if not extent_str:
        return None, None
    raw = extent_str.strip()
    unit_low = (unit_str or "").lower()
    raw_low = raw.lower()

    # Check "out of 2400 sq.ft" -> use total plot extent for land comparison when UDS is present
    m_out_of = re.search(r"out\s+of\s+([\d,]+(?:\.\d+)?)\s*(sq\.?\s*ft|sqft|sq\.?\s*m|cents?|acres?)", raw_low)
    if m_out_of:
        num = float(m_out_of.group(1).replace(",", ""))
        u = m_out_of.group(2)
        if "m" in u:
            return round(num * SQFT_PER_SQM, 2), f"{num} sq.m total plot (from UDS clause)"
        if "cent" in u:
            return round(num * SQFT_PER_CENT, 2), f"{num} cents total plot (from UDS clause)"
        if "acre" in u:
            return round(num * SQFT_PER_ACRE, 2), f"{num} acres total plot (from UDS clause)"
        return round(num, 2), f"{num} sq.ft total plot (from UDS clause)"

    # Hectare - Are pattern like "0 - 2.00" with unit Hectare - Are
    m_ha_are = re.match(r"^\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*$", raw_low)
    if m_ha_are and ("hectare" in unit_low or "are" in unit_low):
        ha = float(m_ha_are.group(1))
        ares = float(m_ha_are.group(2))
        sqft = ha * SQFT_PER_HECTARE + ares * SQFT_PER_ARE
        return round(sqft, 2), f"{ha} Ha {ares} Ares ({round(sqft, 2)} sq.ft)"

    m_num = re.search(r"([\d,]+(?:\.\d+)?)", raw_low)
    if not m_num:
        return None, None
    val = float(m_num.group(1).replace(",", ""))

    combined = f"{raw_low} {unit_low}"
    if "acre" in combined:
        return round(val * SQFT_PER_ACRE, 2), f"{val} acres"
    if "cent" in combined:
        return round(val * SQFT_PER_CENT, 2), f"{val} cents"
    if "hectare" in combined and "are" not in combined:
        return round(val * SQFT_PER_HECTARE, 2), f"{val} hectares"
    if "are" in combined and "square" not in combined and "sq" not in combined:
        return round(val * SQFT_PER_ARE, 2), f"{val} ares"
    if "sq.m" in combined or "sqm" in combined or "square meter" in combined:
        return round(val * SQFT_PER_SQM, 2), f"{val} sq.m"
    if "sq.ft" in combined or "sqft" in combined or "square feet" in combined or "sq ft" in combined:
        return round(val, 2), f"{val} sq.ft"
    return None, None


def classify_extent_record(
    extent_str: Optional[str],
    unit_str: Optional[str],
    doc_category: str,
) -> Dict[str, Any]:
    """
    Distinguish UDS, Total Plot/Land Extent, Built-up Area, Survey Extent,
    and Individual Plot Extent so apples-to-apples validation is performed.
    """
    raw = (extent_str or "").strip()
    raw_low = raw.lower()
    cat_low = (doc_category or "").lower()

    uds_sqft: Optional[float] = None
    total_plot_sqft: Optional[float] = None
    built_up_sqft: Optional[float] = None
    survey_sqft: Optional[float] = None
    extent_kind = "Individual Plot Extent"

    # Extract explicit UDS if present (e.g., "801 sq.ft UDS (out of 2400 sq.ft)")
    m_uds = re.search(r"([\d,]+(?:\.\d+)?)\s*(sq\.?\s*ft|sqft|sq\.?\s*m)?\s*uds", raw_low)
    if m_uds:
        u_num = float(m_uds.group(1).replace(",", ""))
        u_unit = m_uds.group(2) or (unit_str or "sq.ft").lower()
        uds_sqft = round(u_num * SQFT_PER_SQM, 2) if "m" in u_unit else round(u_num, 2)
        extent_kind = "Undivided Share (UDS) + Total Plot Extent" if "out of" in raw_low else "Undivided Share (UDS)"

    if "built-up" in raw_low or "built up" in raw_low or "plinth" in raw_low:
        parsed_bu, lbl = parse_extent_sqft(extent_str, unit_str)
        built_up_sqft = parsed_bu
        extent_kind = "Built-up Area"
        return {
            "extent_kind": extent_kind,
            "uds_sqft": uds_sqft,
            "total_plot_sqft": None,
            "built_up_sqft": built_up_sqft,
            "survey_sqft": None,
            "comparable_land_sqft": None,
            "label": lbl or raw,
        }

    land_sqft, lbl = parse_extent_sqft(extent_str, unit_str)
    if any(k in cat_low for k in ("patta", "chitta", "adangal", "a-register", "fmb")):
        extent_kind = "Survey Extent"
        survey_sqft = land_sqft
    elif uds_sqft is not None and "out of" not in raw_low:
        # Standalone UDS cannot be compared against total plot/survey extent as a mismatch
        return {
            "extent_kind": "Undivided Share (UDS)",
            "uds_sqft": uds_sqft,
            "total_plot_sqft": None,
            "built_up_sqft": None,
            "survey_sqft": None,
            "comparable_land_sqft": None,
            "label": f"{uds_sqft} sq.ft UDS",
        }
    else:
        total_plot_sqft = land_sqft
        if uds_sqft is None:
            extent_kind = "Total Plot / Land Extent"

    return {
        "extent_kind": extent_kind,
        "uds_sqft": uds_sqft,
        "total_plot_sqft": total_plot_sqft,
        "built_up_sqft": built_up_sqft,
        "survey_sqft": survey_sqft,
        "comparable_land_sqft": survey_sqft if survey_sqft is not None else total_plot_sqft,
        "label": lbl or raw,
    }


class CrossDocumentConsistencyChecker:
    """Performs cross-document legal & factual consistency checks."""

    @classmethod
    def check_property_consistency(
        cls,
        property_info: Dict[str, Any],
        inventory: List[Dict[str, Any]],
        ownership_analysis: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Compare all supplied documents against each other, the property master record,
        and Phase 6 ownership chain analysis findings.
        """
        findings: List[Dict[str, Any]] = []
        missing_documents: List[str] = []
        consistency_checks: List[Dict[str, Any]] = []

        if not inventory:
            return {
                "consistency_findings": [],
                "missing_documents": ["No documents uploaded for assessment"],
                "consistency_results": [],
                "unresolved_discrepancies": [],
            }

        cats_present = {i["document_category"].lower() for i in inventory}
        has_sale_deed = any("sale deed" in c for c in cats_present)
        has_parent_deed = any("parent deed" in c for c in cats_present)
        has_patta_or_rev = any(k in c for c in cats_present for k in ("patta", "chitta", "adangal", "a-register"))
        has_ec = any("encumbrance" in c or c == "ec" for c in cats_present)
        has_fmb = any("fmb" in c or "sketch" in c for c in cats_present)
        has_layout = any("layout" in c or "building approval" in c for c in cats_present)
        has_tax_or_other = any("tax" in c or "other" in c or "possession" in c for c in cats_present)

        # 1. Supporting Document Inventory & Missing Documentation
        missing_checklist = [
            ("Sale Deed", has_sale_deed, "Primary conveyance instrument transferring title to buyer.", "HIGH"),
            ("Parent Deed / Prior Title Deeds", has_parent_deed, "Prior title deed(s) establishing seller's right to convey.", "HIGH"),
            ("Encumbrance Certificate (EC)", has_ec, "TNREGINET EC covering at least 13-30 years to trace registered encumbrances/transfers.", "HIGH"),
            ("Patta / Chitta / Adangal / A-Register", has_patta_or_rev, "Tamil Nadu revenue record showing holding & mutation particulars.", "MEDIUM"),
            ("FMB Sketch (Field Measurement Book)", has_fmb, "Survey department sketch confirming dimensions and subdivisions.", "MEDIUM"),
            ("Layout / Building Approval (DTCP / CMDA / Local Body)", has_layout, "Planning approval verifying plot/building legality.", "MEDIUM"),
            ("Tax / Possession Records (Property Tax / EB Receipts)", has_tax_or_other, "Supporting municipal tax and possession evidence.", "LOW"),
        ]
        for label, present, rationale, sev in missing_checklist:
            if not present:
                missing_documents.append(label)
                # Only emit separate missing-doc finding for critical/medium core legal records
                if sev in {"HIGH", "MEDIUM"}:
                    findings.append(make_finding(
                        finding=f"Missing Supporting Record: {label}",
                        risk_category=CATEGORY_DOCUMENTATION_INCOMPLETE,
                        document_name="Property Portfolio",
                        page_number=None,
                        extracted_details=f"Not found among uploaded documents ({[i['document_name'] for i in inventory]})",
                        conflicting_record="Due Diligence Document Checklist",
                        verified_legal_provision=_legal_provision_lookup(label),
                        reason_for_concern=rationale,
                        verification_required=f"Obtain and upload {label} from the seller or relevant government portal.",
                        severity=sev,
                    ))

        # Check explicit Parent Document References in deeds
        uploaded_doc_nos = {
            re.sub(r"\s+", "", i["document_number"]).upper(): i["document_name"]
            for i in inventory
            if i.get("document_number")
        }
        for i in inventory:
            pref = i.get("parent_document_reference")
            if pref:
                m_pno = re.search(r"(\d{1,6}\s*(?:/|of)\s*\d{4})", pref, re.IGNORECASE)
                pno_norm = re.sub(r"\s*(?:of|/)\s*", "/", m_pno.group(1)).upper() if m_pno else None
                if pno_norm and pno_norm not in uploaded_doc_nos:
                    missing_desc = f"Referenced Parent Deed ({pno_norm}) cited in {i['document_name']}"
                    if missing_desc not in missing_documents:
                        missing_documents.append(missing_desc)
                    findings.append(make_finding(
                        finding="Referenced Parent Title Deed Not Uploaded",
                        risk_category=CATEGORY_DOCUMENTATION_INCOMPLETE,
                        document_name=i["document_name"],
                        page_number=3,
                        extracted_details=f"Parent reference: {pref}",
                        conflicting_record=f"Missing Parent Deed {pno_norm}",
                        verified_legal_provision=_legal_provision_lookup("Transfer of Property Act Section 8 Section 54 Sale"),
                        reason_for_concern=f"{i['document_name']} relies on prior deed {pno_norm}, which is missing from the supplied records, so continuity of title cannot be verified.",
                        verification_required=f"Obtain certified/original copy of Parent Deed No. {pno_norm} and run ownership chain analysis.",
                        severity="HIGH",
                    ))

        # 2. Survey & Subdivision Cross-Check
        survey_items: List[Tuple[Dict[str, Any], Set[str], Set[str]]] = []
        for i in inventory:
            toks = _extract_survey_tokens(i.get("survey_number"), i.get("subdivision_number"))
            pairs = _extract_subdiv_pairs(i.get("survey_number"), i.get("subdivision_number"))
            if toks:
                survey_items.append((i, toks, pairs))

        survey_conflict = False
        for idx in range(len(survey_items)):
            for jdx in range(idx + 1, len(survey_items)):
                d1, t1, p1 = survey_items[idx]
                d2, t2, p2 = survey_items[jdx]
                if not t1.intersection(t2) or (p1 and p2 and not p1.intersection(p2)):
                    survey_conflict = True
                    findings.append(make_finding(
                        finding="Conflicting Survey / Subdivision Numbers Across Documents",
                        risk_category=CATEGORY_POTENTIAL_LEGAL_RISK,
                        document_name=d1["document_name"],
                        page_number=1,
                        extracted_details=f"{d1['document_name']}: Survey '{d1.get('survey_number')}', Subdiv '{d1.get('subdivision_number')}'",
                        conflicting_record=f"{d2['document_name']}: Survey '{d2.get('survey_number')}', Subdiv '{d2.get('subdivision_number')}'",
                        verified_legal_provision=_legal_provision_lookup("Registration Act Section 21 description of property"),
                        reason_for_concern="Conflicting survey or subdivision numbers raise risk that documents describe different parcels or contain transcription errors.",
                        verification_required="Verify correlation of old/new survey numbers with Tamil Nadu A-Register and FMB sketch.",
                        severity="HIGH",
                    ))
        consistency_checks.append({
            "check": "Survey & Subdivision Identifiers",
            "status": "CONFLICT_DETECTED" if survey_conflict else ("CONSISTENT" if len(survey_items) >= 2 else "SINGLE_OR_NONE"),
        })

        # 3. Administrative Jurisdiction (District / Taluk / Village) Cross-Check
        loc_conflict = False
        for loc_field in ("district", "taluk", "village"):
            vals = [(i["document_name"], i.get(loc_field)) for i in inventory if i.get(loc_field)]
            norm_map: Dict[str, List[str]] = {}
            for dname, val in vals:
                key = re.sub(r"[^a-z0-9]", "", val.lower())
                norm_map.setdefault(key, []).append(f"{dname} ({val})")
            if len(norm_map) > 1:
                loc_conflict = True
                groups = list(norm_map.values())
                findings.append(make_finding(
                    finding=f"Conflicting {loc_field.title()} Across Documents",
                    risk_category=CATEGORY_POTENTIAL_LEGAL_RISK,
                    document_name=vals[0][0],
                    page_number=1,
                    extracted_details="; ".join(groups[0]),
                    conflicting_record="; ".join(groups[1]),
                    verified_legal_provision="N/A (Schedule Location Cross-Check)",
                    reason_for_concern=f"Documents state different {loc_field} names, requiring verification of revenue village boundaries or possible misdescription.",
                    verification_required=f"Confirm official {loc_field} name against A-Register / Tamil Nilam.",
                    severity="HIGH",
                ))
        consistency_checks.append({
            "check": "District / Taluk / Village Alignment",
            "status": "CONFLICT_DETECTED" if loc_conflict else "CONSISTENT",
        })

        # 4. Property Extent Reconciliation (distinguishing UDS, Total Plot, Built-up, and Survey Extent)
        extents: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        for i in inventory:
            cls_ext = classify_extent_record(i.get("extent"), i.get("extent_unit"), i["document_category"])
            # Check logical UDS <= Total Plot invariant when both appear in same deed
            if cls_ext.get("uds_sqft") and cls_ext.get("total_plot_sqft"):
                if cls_ext["uds_sqft"] > cls_ext["total_plot_sqft"]:
                    findings.append(make_finding(
                        finding="Invalid Undivided Share (UDS) Exceeding Total Plot Extent",
                        risk_category=CATEGORY_POTENTIAL_LEGAL_RISK,
                        document_name=i["document_name"],
                        page_number=7,
                        extracted_details=f"UDS ({cls_ext['uds_sqft']} sq.ft) exceeds total plot extent ({cls_ext['total_plot_sqft']} sq.ft).",
                        conflicting_record=i["document_name"],
                        verified_legal_provision=_legal_provision_lookup("Transfer of Property Act Section 8"),
                        reason_for_concern="An undivided share cannot legally exceed the total plot extent.",
                        verification_required="Verify UDS schedule and total plot extent in registered deed.",
                        severity="HIGH",
                    ))
            if cls_ext.get("comparable_land_sqft") and cls_ext["comparable_land_sqft"] > 0:
                extents.append((i, cls_ext))

        extent_conflict = False
        extent_rounding_note = False
        for idx in range(len(extents)):
            for jdx in range(idx + 1, len(extents)):
                d1, e1 = extents[idx]
                d2, e2 = extents[jdx]
                s1 = e1["comparable_land_sqft"]
                s2 = e2["comparable_land_sqft"]
                ratio_diff = abs(s1 - s2) / max(s1, s2)
                both_deeds = (e1["extent_kind"] != "Survey Extent" and e2["extent_kind"] != "Survey Extent")
                # For Tamil Nadu Hectare-Are revenue records, allow 0.5 Are (~538 sq.ft) rounding tolerance up to 15%
                is_minor_rev_rounding = (
                    not both_deeds
                    and ratio_diff <= 0.15
                    and abs(s1 - s2) <= 550.0
                )
                if is_minor_rev_rounding and ratio_diff > 0.01:
                    extent_rounding_note = True
                    continue
                if ratio_diff > 0.10:
                    extent_conflict = True
                    findings.append(make_finding(
                        finding="Property Extent Discrepancy Across Documents",
                        risk_category=CATEGORY_POTENTIAL_LEGAL_RISK,
                        document_name=d1["document_name"],
                        page_number=1,
                        extracted_details=f"{e1['extent_kind']} ({d1['document_name']}): {d1.get('extent')} {d1.get('extent_unit') or ''} (~{s1} sq.ft)",
                        conflicting_record=f"{e2['extent_kind']} ({d2['document_name']}): {d2.get('extent')} {d2.get('extent_unit') or ''} (~{s2} sq.ft)",
                        verified_legal_provision=_legal_provision_lookup("Transfer of Property Act Section 8 Registration Act Section 21"),
                        reason_for_concern=f"Comparable land extent differs by {round(ratio_diff * 100, 1)}% ({e1['extent_kind']} ~{s1} sq.ft vs {e2['extent_kind']} ~{s2} sq.ft).",
                        verification_required="Verify FMB measurements, Patta subdivision extent, and whether Patta covers a larger parent/joint holding.",
                        severity="MEDIUM",
                    ))
        consistency_checks.append({
            "check": "Property Extent Reconciliation",
            "status": (
                "DISCREPANCY_FLAGGED" if extent_conflict
                else ("REVENUE_ARE_ROUNDING_NOTE" if extent_rounding_note
                      else ("CONSISTENT" if len(extents) >= 2 else "INSUFFICIENT_DATA"))
            ),
        })

        # 5. Seller / Owner / Revenue Record Continuity Check
        deeds = [i for i in inventory if i.get("is_transfer_deed")]
        revs = [i for i in inventory if any(k in i["document_category"].lower() for k in ("patta", "chitta", "adangal", "a-register"))]
        owner_conflict = False

        for rev in revs:
            rev_owner_raw = rev.get("owner_name")
            rev_owner = _extract_primary_person_name(rev_owner_raw)
            if not rev_owner or not deeds:
                continue
            # Compare current revenue record holder against the latest conveyance deed (not historical parent deeds)
            dated_deeds = sorted(
                deeds,
                key=lambda d: (d.get("registration_date_iso") or d.get("execution_date_iso") or ""),
            )
            latest_deed = dated_deeds[-1]
            seller = _extract_primary_person_name(latest_deed.get("seller_details"))
            purchaser = _extract_primary_person_name(latest_deed.get("purchaser_details"))
            sim_seller = _name_similarity(rev_owner, seller)
            sim_purchaser = _name_similarity(rev_owner, purchaser)
            if sim_seller < 0.78 and sim_purchaser < 0.78:
                owner_conflict = True
                findings.append(make_finding(
                    finding="Revenue Record Owner Differs From Deed Seller & Purchaser",
                    risk_category=CATEGORY_POTENTIAL_LEGAL_RISK,
                    document_name=rev["document_name"],
                    page_number=1,
                    extracted_details=f"{rev['document_category']} No. {rev.get('patta_number') or 'N/A'} Owner: '{rev_owner_raw}'",
                    conflicting_record=f"{latest_deed['document_name']} Seller: '{latest_deed.get('seller_details') or 'N/A'}' | Purchaser: '{latest_deed.get('purchaser_details') or 'N/A'}'",
                    verified_legal_provision=_legal_provision_lookup("Tamil Nadu Patta Pass Book Act Section 6 Section 10 mutation"),
                    reason_for_concern=(
                        f"Revenue record stands in the name of '{rev_owner_raw}' rather than the latest deed seller or purchaser. "
                        "Patta is prima facie (rebuttable) evidence of title and not conclusive proof, but un-mutated Patta indicates missing link transfers or pending revenue mutation."
                    ),
                    verification_required="Trace how title passed from the Patta holder to the Seller via Parent Deeds and obtain updated/mutated Patta.",
                    severity="HIGH",
                ))

        # 6. Duplicate Sale / Overlapping Transaction Detection Across Uploaded Deeds
        doc_no_seen: Dict[str, Dict[str, Any]] = {}
        for deed in deeds:
            dno = (deed.get("document_number") or "").strip().upper()
            if dno:
                if dno in doc_no_seen:
                    prev_d = doc_no_seen[dno]
                    findings.append(make_finding(
                        finding="Duplicate Registration Document Number Across Multiple Uploaded Deeds",
                        risk_category=CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
                        document_name=deed["document_name"],
                        page_number=1,
                        extracted_details=f"Document No. {dno} (SRO: {deed.get('registration_office') or 'N/A'})",
                        conflicting_record=f"{prev_d['document_name']} (Document No. {dno})",
                        verified_legal_provision=_legal_provision_lookup("Registration Act"),
                        reason_for_concern="Two separate uploaded deeds share the same registration document number; indicates duplicate upload or potential document irregularity.",
                        verification_required="Compare both files and verify the genuine registered instrument at the SRO.",
                        severity="HIGH",
                    ))
                else:
                    doc_no_seen[dno] = deed

        # Overlapping transfers by same seller on matching survey
        for idx in range(len(deeds)):
            for jdx in range(idx + 1, len(deeds)):
                d1, d2 = deeds[idx], deeds[jdx]
                s1 = _extract_primary_person_name(d1.get("seller_details"))
                s2 = _extract_primary_person_name(d2.get("seller_details"))
                if s1 and s2 and _name_similarity(s1, s2) >= 0.85:
                    t1 = _extract_survey_tokens(d1.get("survey_number"), d1.get("subdivision_number"))
                    t2 = _extract_survey_tokens(d2.get("survey_number"), d2.get("subdivision_number"))
                    if not t1 or not t2 or t1.intersection(t2):
                        owner_conflict = True
                        findings.append(make_finding(
                            finding="Potential Duplicate Sale / Overlapping Transfer by Same Seller",
                            risk_category=CATEGORY_POTENTIAL_LEGAL_RISK,
                            document_name=d2["document_name"],
                            page_number=1,
                            extracted_details=f"Seller '{d2.get('seller_details')}' in {d2.get('document_number') or d2['document_name']} (Survey {d2.get('survey_number') or 'N/A'})",
                            conflicting_record=f"Earlier/parallel deed {d1['document_name']} ({d1.get('document_number') or 'N/A'}) by '{d1.get('seller_details')}'",
                            verified_legal_provision=_legal_provision_lookup("Transfer of Property Act Section 48 priority of rights Section 54"),
                            reason_for_concern="The same seller appears to transfer the same or overlapping survey property in multiple deeds; raises risk of double alienation unless separate plot/UDS shares are proven.",
                            verification_required="Check Encumbrance Certificate (EC) and verify plot numbers / UDS allocation across both deeds.",
                            severity="HIGH",
                        ))

        # 7. Integrate Phase 6 Ownership Chain Findings (avoid duplicates, surface unexplained transitions)
        if ownership_analysis:
            for c in ownership_analysis.get("conflicts") or []:
                itype = c.get("issue_type", "OWNERSHIP_CONFLICT")
                if itype == "SURVEY_IDENTIFIER_CONFLICT" and survey_conflict:
                    continue
                if itype == "POTENTIAL_OVERLAPPING_TRANSACTION":
                    continue
                if itype == "REGISTRATION_BEFORE_EXECUTION":
                    continue
                if itype == "UNCONNECTED_UNDATED_DOCUMENT":
                    desc_up = (c.get("description") or "").upper()
                    if any(k in desc_up for k in ("PATTA", "FMB", "LAYOUT", "EC", "ENCUMBRANCE", "OTHER_DOCUMENTS", "TAX", "APPROVAL")):
                        continue
                findings.append(make_finding(
                    finding=f"Ownership Chain Issue: {itype.replace('_', ' ').title()}",
                    risk_category=CATEGORY_POTENTIAL_LEGAL_RISK,
                    document_name=c.get("source_document") or "Ownership Chain",
                    page_number=c.get("source_page") or 1,
                    extracted_details=c.get("description") or itype,
                    conflicting_record="Phase 6 Ownership Chronology",
                    verified_legal_provision=_legal_provision_lookup("Transfer of Property Act Section 8 Section 54"),
                    reason_for_concern=c.get("description") or "Ownership chain continuity requires resolution.",
                    verification_required="Verify intermediate conveyances, rectification deeds, or legal identity records.",
                    severity=c.get("severity", "HIGH"),
                ))
            for m in ownership_analysis.get("missing_links") or []:
                itype = m.get("issue_type", "")
                if itype in {"MISSING_PARENT_DOCUMENT", "NO_OWNERSHIP_DOCUMENTS"}:
                    continue
                findings.append(make_finding(
                    finding=f"Ownership Chain Gap: {itype.replace('_', ' ').title()}",
                    risk_category=CATEGORY_POTENTIAL_LEGAL_RISK,
                    document_name=m.get("source_document") or "Ownership Chain",
                    page_number=m.get("source_page") or 1,
                    extracted_details=m.get("description") or itype,
                    conflicting_record="Chain of Title Continuity",
                    verified_legal_provision=_legal_provision_lookup("Transfer of Property Act Section 8"),
                    reason_for_concern=m.get("description") or "Unexplained ownership transition detected.",
                    verification_required="Obtain connecting conveyance, settlement, legal heir, or court order documents.",
                    severity=m.get("severity", "HIGH"),
                ))

        consistency_checks.append({
            "check": "Ownership & Revenue Record Continuity",
            "status": "RISK_IDENTIFIED" if owner_conflict else ("CONSISTENT" if deeds and revs else "PARTIAL"),
        })

        unresolved = [f for f in findings if f["risk_category"] in {CATEGORY_POTENTIAL_LEGAL_RISK, CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN}]
        return {
            "consistency_findings": findings,
            "missing_documents": missing_documents,
            "consistency_results": consistency_checks,
            "unresolved_discrepancies": unresolved,
        }
