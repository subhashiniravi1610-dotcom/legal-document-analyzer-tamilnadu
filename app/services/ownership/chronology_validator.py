"""
Ownership Chronology & Deterministic Validation Engine (Phase 6).
Constructs chronological timelines, links parent document references,
and runs deterministic validation checks for Tamil Nadu property ownership chains.
"""

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Set, Tuple

from app.services.ownership.event_extractor import normalize_date_str


TITLE_PREFIXES = re.compile(r"\b(?:mr|mrs|ms|smt|sri|shri|thiru|thirumathi|selvi|dr|late)\.?\s+", re.IGNORECASE)


def _clean_name_for_compare(name: str) -> str:
    s = TITLE_PREFIXES.sub("", name or "")
    s = re.sub(r"[^a-z0-9\s]", " ", s.lower())
    return " ".join(s.split()).strip()


def _name_similarity(a: str, b: str) -> float:
    ca, cb = _clean_name_for_compare(a), _clean_name_for_compare(b)
    if not ca or not cb:
        return 0.0
    if ca == cb:
        return 1.0
    return SequenceMatcher(None, ca, cb).ratio()


def _extract_survey_tokens(survey: Optional[str], subdiv: Optional[str] = None) -> Set[str]:
    tokens: Set[str] = set()
    if survey:
        # Match patterns like 174/34, 174/2, or standalone numbers 174
        for m in re.findall(r"\d+(?:/\d+[A-Za-z]*)?", survey):
            tokens.add(m.lower())
        for m in re.findall(r"\d+", survey):
            tokens.add(m)
    if subdiv:
        for m in re.findall(r"\d+[A-Za-z]*", subdiv):
            tokens.add(m.lower())
        if survey:
            base = re.findall(r"^\d+", survey.strip())
            if base:
                tokens.add(f"{base[0]}/{subdiv.strip().lower()}")
    return tokens


class OwnershipChronologyValidator:
    """Sorts ownership events chronologically, links parent deeds, and flags validation issues."""

    @classmethod
    def analyze_chronology_and_validate(
        cls,
        events: List[Dict[str, Any]],
        property_info: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Execute chronological sorting, parent document linking, and deterministic validation.
        Returns structured chronology, parent_links, missing_links, conflicts, and validation_issues.
        """
        if not events:
            return {
                "chronology": [],
                "parent_links": [],
                "missing_links": [
                    {
                        "issue_type": "NO_OWNERSHIP_DOCUMENTS",
                        "severity": "HIGH",
                        "description": "No extracted ownership events found for this property.",
                        "source_document": None,
                        "source_page": None,
                    }
                ],
                "conflicts": [],
                "validation_issues": [],
                "name_variations": [],
                "record_classification": {"transfer_events": 0, "supporting_records": 0},
            }

        # 1. Sort chronologically: dated events first, then undated
        def sort_key(ev: Dict[str, Any]) -> Tuple[int, str, int]:
            tx_date = ev.get("transaction_date")
            if tx_date:
                return (0, tx_date, ev.get("document_id") or 0)
            return (1, "9999-99-99", ev.get("document_id") or 0)

        sorted_events = sorted(events, key=sort_key)

        # Index uploaded events by canonical registration number
        by_reg_no: Dict[str, Dict[str, Any]] = {}
        for ev in sorted_events:
            reg_no = ev.get("registration_number")
            if reg_no and ev.get("is_ownership_transfer"):
                by_reg_no[reg_no.strip().upper()] = ev

        parent_links: List[Dict[str, Any]] = []
        missing_links: List[Dict[str, Any]] = []
        conflicts: List[Dict[str, Any]] = []
        validation_issues: List[Dict[str, Any]] = []
        name_variations: List[Dict[str, Any]] = []

        # 2. Validate individual events & parent document references
        for idx, ev in enumerate(sorted_events):
            ev["chronology_order"] = idx + 1
            doc_name = ev.get("document_name", f"Doc #{ev.get('document_id')}")
            page_no = ev.get("source_page") or 1

            # Missing date check
            if not ev.get("transaction_date"):
                validation_issues.append({
                    "issue_type": "UNCONNECTED_UNDATED_DOCUMENT",
                    "severity": "MEDIUM",
                    "description": f"{doc_name} ({ev.get('transaction_type')}) has no parseable registration or execution date; cannot be placed confidently in chronological order.",
                    "document_id": ev.get("document_id"),
                    "source_document": doc_name,
                    "source_page": page_no,
                })

            # Registration date before execution date check
            exec_iso = normalize_date_str(ev.get("execution_date"))
            reg_iso = normalize_date_str(ev.get("registration_date"))
            if exec_iso and reg_iso and reg_iso < exec_iso:
                conflicts.append({
                    "issue_type": "REGISTRATION_BEFORE_EXECUTION",
                    "severity": "HIGH",
                    "description": f"{doc_name}: Registration date ({ev.get('registration_date')}) is earlier than execution date ({ev.get('execution_date')}).",
                    "document_id": ev.get("document_id"),
                    "source_document": doc_name,
                    "source_page": page_no,
                })

            # Insufficient evidence on transfer deeds
            if ev.get("is_ownership_transfer"):
                if not ev.get("transferor_names") or not ev.get("transferee_names"):
                    validation_issues.append({
                        "issue_type": "INSUFFICIENT_SUPPORTING_EVIDENCE",
                        "severity": "MEDIUM",
                        "description": f"{doc_name} ({ev.get('transaction_type')}) is missing clear transferor or transferee party details.",
                        "document_id": ev.get("document_id"),
                        "source_document": doc_name,
                        "source_page": page_no,
                    })

            # Parent document reference check
            parent_no = ev.get("parent_doc_number")
            if parent_no:
                key = parent_no.strip().upper()
                if key in by_reg_no:
                    parent_ev = by_reg_no[key]
                    parent_links.append({
                        "child_document_id": ev.get("document_id"),
                        "child_document_name": doc_name,
                        "child_reg_no": ev.get("registration_number"),
                        "parent_document_id": parent_ev.get("document_id"),
                        "parent_document_name": parent_ev.get("document_name"),
                        "parent_reg_no": parent_no,
                        "status": "CONNECTED",
                    })
                    # Check parent date <= child date
                    if parent_ev.get("transaction_date") and ev.get("transaction_date"):
                        if ev["transaction_date"] < parent_ev["transaction_date"]:
                            conflicts.append({
                                "issue_type": "CHRONOLOGY_DATE_CONFLICT",
                                "severity": "HIGH",
                                "description": f"{doc_name} ({ev['transaction_date']}) is dated earlier than its referenced Parent Deed {parent_no} ({parent_ev['transaction_date']}).",
                                "document_id": ev.get("document_id"),
                                "source_document": doc_name,
                                "source_page": page_no,
                            })
                else:
                    missing_links.append({
                        "issue_type": "MISSING_PARENT_DOCUMENT",
                        "severity": "HIGH",
                        "referenced_doc_number": parent_no,
                        "referenced_details": ev.get("parent_document_reference"),
                        "description": f"Parent document {parent_no} referenced in {doc_name} is not uploaded in the repository.",
                        "document_id": ev.get("document_id"),
                        "source_document": doc_name,
                        "source_page": page_no,
                    })

        # 3. Check consecutive ownership-transfer transitions & name variations
        transfer_events = [e for e in sorted_events if e.get("is_ownership_transfer")]
        for i in range(1, len(transfer_events)):
            prev_ev = transfer_events[i - 1]
            curr_ev = transfer_events[i]
            prev_transferees = prev_ev.get("transferee_names") or []
            curr_transferors = curr_ev.get("transferor_names") or []

            if prev_transferees and curr_transferors:
                best_sim = 0.0
                best_pair: Tuple[str, str] = ("", "")
                for pt in prev_transferees:
                    for ct in curr_transferors:
                        sim = _name_similarity(pt, ct)
                        if sim > best_sim:
                            best_sim = sim
                            best_pair = (pt, ct)

                if best_sim >= 0.99:
                    pass  # Exact match
                elif best_sim >= 0.78:
                    name_variations.append({
                        "issue_type": "NAME_VARIATION_REVIEW_REQUIRED",
                        "severity": "MEDIUM",
                        "previous_name": best_pair[0],
                        "current_name": best_pair[1],
                        "similarity": round(best_sim, 2),
                        "description": (
                            f"Possible spelling/transliteration variation between '{best_pair[0]}' "
                            f"({prev_ev.get('document_name')}) and '{best_pair[1]}' ({curr_ev.get('document_name')}). "
                            "Identities are NOT automatically merged; human review required."
                        ),
                        "source_document": curr_ev.get("document_name"),
                        "source_page": curr_ev.get("source_page") or 1,
                    })
                else:
                    missing_links.append({
                        "issue_type": "UNEXPLAINED_OWNERSHIP_TRANSITION",
                        "severity": "HIGH",
                        "description": (
                            f"Unexplained transition: {prev_ev.get('document_name')} transferred to "
                            f"{', '.join(prev_transferees)}, whereas {curr_ev.get('document_name')} "
                            f"was transferred by {', '.join(curr_transferors)}."
                        ),
                        "document_id": curr_ev.get("document_id"),
                        "source_document": curr_ev.get("document_name"),
                        "source_page": curr_ev.get("source_page") or 1,
                    })

        # 4. Overlapping transactions check (same transferor selling same survey parcel multiple times)
        seen_transfers: Dict[str, List[Dict[str, Any]]] = {}
        for ev in transfer_events:
            for t_name in ev.get("transferor_names") or []:
                c_name = _clean_name_for_compare(t_name)
                if not c_name:
                    continue
                seen_transfers.setdefault(c_name, []).append(ev)

        for t_name, t_evs in seen_transfers.items():
            if len(t_evs) > 1:
                doc_list = ", ".join(f"{e.get('document_name')} ({e.get('registration_number') or 'Unnumbered'})" for e in t_evs)
                conflicts.append({
                    "issue_type": "POTENTIAL_OVERLAPPING_TRANSACTION",
                    "severity": "HIGH",
                    "description": f"Transferor '{t_name}' appears in multiple transfer deeds ({doc_list}). Verify whether these cover separate portions/schedules or represent conflicting transfers.",
                    "document_id": t_evs[-1].get("document_id"),
                    "source_document": t_evs[-1].get("document_name"),
                    "source_page": t_evs[-1].get("source_page") or 1,
                })

        # 5. Property identifier consistency (Survey & Subdivision numbers across documents)
        if property_info and property_info.get("survey_number"):
            prop_tokens = _extract_survey_tokens(
                property_info.get("survey_number"),
                property_info.get("subdivision_number"),
            )
            for ev in sorted_events:
                ev_tokens = _extract_survey_tokens(ev.get("survey_number"), ev.get("subdivision_number"))
                if prop_tokens and ev_tokens and not prop_tokens.intersection(ev_tokens):
                    conflicts.append({
                        "issue_type": "INCONSISTENT_SURVEY_NUMBER",
                        "severity": "HIGH",
                        "description": (
                            f"Survey number mismatch: Property profile specifies '{property_info.get('survey_number')}', "
                            f"but {ev.get('document_name')} specifies '{ev.get('survey_number')}'."
                        ),
                        "document_id": ev.get("document_id"),
                        "source_document": ev.get("document_name"),
                        "source_page": ev.get("source_page") or 1,
                    })

        # 6. Check name variations between Patta/supporting revenue records and latest transfer deed
        if transfer_events:
            latest_transferees = transfer_events[-1].get("transferee_names") or []
            for ev in sorted_events:
                if not ev.get("is_ownership_transfer") and ev.get("transaction_type") in {"PATTA_REVENUE_RECORD", "CHITTA_REVENUE_RECORD"}:
                    rev_holders = ev.get("transferee_names") or []
                    for rh in rev_holders:
                        for lt in latest_transferees:
                            sim = _name_similarity(rh, lt)
                            if 0.78 <= sim < 0.99:
                                name_variations.append({
                                    "issue_type": "NAME_VARIATION_REVIEW_REQUIRED",
                                    "severity": "MEDIUM",
                                    "previous_name": rh,
                                    "current_name": lt,
                                    "similarity": round(sim, 2),
                                    "description": f"Name variation between revenue record '{rh}' and deed party '{lt}'.",
                                    "source_document": ev.get("document_name"),
                                    "source_page": ev.get("source_page") or 1,
                                })

        return {
            "chronology": sorted_events,
            "parent_links": parent_links,
            "missing_links": missing_links,
            "conflicts": conflicts,
            "validation_issues": validation_issues,
            "name_variations": name_variations,
            "record_classification": {
                "transfer_events": len(transfer_events),
                "supporting_records": len(sorted_events) - len(transfer_events),
            },
        }
