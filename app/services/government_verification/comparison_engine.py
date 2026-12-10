"""
Deterministic Cross-Verification & Comparison Engine (Phase 8).
All field comparisons, transliteration checks, unit conversions, survey/subdivision
matching, EC search-period validation, and schedule/duplicate detection run
deterministically in Python — NEVER delegated to LLM arithmetic or guessing.
"""

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Set, Tuple

from app.services.assessment.consistency_checker import parse_extent_sqft
from app.services.ownership.chronology_validator import (
    _clean_name_for_compare,
    _extract_survey_tokens,
)
from app.services.ownership.event_extractor import normalize_date_str


# Tamil Unicode -> Phonetic Latin table for deterministic Tamil/English comparison
_TAMIL_VOWELS = {
    "அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo",
    "எ": "e", "ஏ": "e", "ஐ": "ai", "ஒ": "o", "ஓ": "o", "ஔ": "au", "ஃ": "h",
}
_TAMIL_VOWEL_SIGNS = {
    "ா": "a", "ி": "i", "ீ": "ee", "ு": "u", "ூ": "oo",
    "ெ": "e", "ே": "e", "ை": "ai", "ொ": "o", "ோ": "o", "ௌ": "au",
}
_TAMIL_CONSONANTS = {
    "க": "k", "ங": "ng", "ச": "ch", "ஞ": "nj", "ட": "t", "ண": "n",
    "த": "th", "ந": "n", "ப": "p", "ம": "m", "ய": "y", "ர": "r",
    "ல": "l", "வ": "v", "ழ": "zh", "ள": "l", "ற": "r", "ன": "n",
    "ஜ": "j", "ஷ": "sh", "ஸ": "s", "ஹ": "h",
}
_PULLI = "்"

_PARTY_NOISE_TAIL = re.compile(
    r"(?:\b(?:s/o|d/o|w/o|c/o|son\s+of|daughter\s+of|wife\s+of|aged|residing|pan|aadhaar|aadhar)\b).*$",
    re.IGNORECASE,
)
_HONORIFICS = re.compile(
    r"\b(?:mr|mrs|ms|smt|sri|shri|thiru|thirumathi|selvi|dr|late|திரு|திருமதி|செல்வி)\b\.?\s*",
    re.IGNORECASE,
)


def transliterate_tamil_to_latin(text: str) -> str:
    """Deterministically transliterate Tamil Unicode script into phonetic Latin characters."""
    if not text:
        return ""
    out: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in _TAMIL_VOWELS:
            out.append(_TAMIL_VOWELS[ch])
            i += 1
        elif ch in _TAMIL_CONSONANTS:
            base = _TAMIL_CONSONANTS[ch]
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt == _PULLI:
                out.append(base)
                i += 2
            elif nxt in _TAMIL_VOWEL_SIGNS:
                out.append(base + _TAMIL_VOWEL_SIGNS[nxt])
                i += 2
            else:
                out.append(base + "a")
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def phonetic_canonical(name: str) -> str:
    """Normalize English/Tamil-transliterated names for spelling-variation detection."""
    lat = transliterate_tamil_to_latin(name or "")
    lat = _HONORIFICS.sub("", lat)
    cleaned = _clean_name_for_compare(lat)
    # Remove single-letter middle initials spacing differences ("j sampath" vs "j. sampath")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # Phonetic folding for South Indian English transliterations
    p = cleaned
    for src, dst in (
        ("ck", "k"), ("kk", "k"), ("ph", "f"), ("bh", "b"), ("dh", "d"),
        ("th", "t"), ("sh", "s"), ("zh", "l"), ("ch", "s"),
        ("ee", "i"), ("oo", "u"), ("aa", "a"),
    ):
        p = p.replace(src, dst)
    # Collapse repeated vowels/consonants
    p = re.sub(r"(.)\1+", r"\1", p)
    return p.strip()


def split_party_names(raw: Optional[str]) -> List[str]:
    """Split multi-owner / multi-party strings into clean individual names without merging identities."""
    if not raw:
        return []
    text = raw.strip()
    # Handle "(and Smt. X)" -> ", Smt. X"
    text = re.sub(r"\(\s*and\s+", ", ", text, flags=re.IGNORECASE)
    text = text.replace(")", " ")
    # Split on numbered prefixes, &, ';', newlines, or standalone ' and '
    parts = re.split(r"(?:\s*[;&\n]\s*|\s+\band\b\s+|,\s*(?=(?:mr|mrs|ms|smt|sri|shri|thiru|thirumathi|selvi|\d+\.)\b))", text, flags=re.IGNORECASE)
    names: List[str] = []
    for part in parts:
        cleaned = _PARTY_NOISE_TAIL.sub("", part).strip(" ,.-1234567890")
        cleaned = _HONORIFICS.sub("", cleaned).strip(" ,.")
        if cleaned and len(cleaned) >= 2:
            names.append(cleaned)
    return names if names else ([_PARTY_NOISE_TAIL.sub("", text).strip()] if text else [])


def compare_person_names(doc_raw: Optional[str], off_raw: Optional[str]) -> Dict[str, Any]:
    """
    Compare two person/owner fields (supports multi-owners, Tamil/English, transliteration).
    Never merges identities automatically; flags TRANSLITERATION_VARIATION_REVIEW on near matches.
    """
    doc_names = split_party_names(doc_raw)
    off_names = split_party_names(off_raw)
    if not doc_names and not off_names:
        return {"result": "NOT_AVAILABLE", "reason": "No owner/party names present in either record.", "needs_review": False}
    if not doc_names:
        return {"result": "MISSING_IN_DOCUMENT", "reason": "Owner/party name missing in uploaded document.", "needs_review": True}
    if not off_names:
        return {"result": "MISSING_IN_OFFICIAL_RECORD", "reason": "Owner/party name missing in comparison record.", "needs_review": True}

    matched_exact = 0
    translit_pairs: List[Tuple[str, str, float]] = []
    unmatched_doc: List[str] = []

    for dn in doc_names:
        dn_clean = _clean_name_for_compare(transliterate_tamil_to_latin(dn))
        dn_phon = phonetic_canonical(dn)
        best_res = "MISMATCH"
        best_target = ""
        best_sim = 0.0

        for on in off_names:
            on_clean = _clean_name_for_compare(transliterate_tamil_to_latin(on))
            on_phon = phonetic_canonical(on)
            if dn_clean and dn_clean == on_clean:
                best_res = "EXACT_MATCH"
                best_target = on
                best_sim = 1.0
                break
            sim_raw = SequenceMatcher(None, dn_clean, on_clean).ratio()
            sim_phon = SequenceMatcher(None, dn_phon, on_phon).ratio()
            # Also compare surname + initial tolerance ("j sampath" vs "sampath j")
            tok_d = set(dn_clean.split())
            tok_o = set(on_clean.split())
            tok_overlap = len(tok_d & tok_o) / max(1, len(tok_d | tok_o))
            score = max(sim_raw, sim_phon, tok_overlap)
            if score > best_sim:
                best_sim = score
                best_target = on

        if best_res == "EXACT_MATCH":
            matched_exact += 1
        elif best_sim >= 0.78:
            translit_pairs.append((dn, best_target, round(best_sim, 2)))
        else:
            unmatched_doc.append(dn)

    if matched_exact == len(doc_names) == len(off_names) and not translit_pairs:
        return {"result": "EXACT_MATCH", "reason": "Exact owner/party match.", "needs_review": False}
    if not unmatched_doc and (matched_exact + len(translit_pairs) == len(doc_names)) and len(doc_names) == len(off_names):
        pair_desc = "; ".join(f"'{a}' vs '{b}' (sim={s})" for a, b, s in translit_pairs)
        return {
            "result": "TRANSLITERATION_VARIATION_REVIEW",
            "reason": f"Possible spelling/Tamil-English transliteration variation ({pair_desc}); identities NOT automatically merged — human confirmation required.",
            "needs_review": True,
        }
    return {
        "result": "MISMATCH",
        "reason": f"Party/owner mismatch: document={doc_names} vs comparison={off_names}.",
        "needs_review": True,
    }


def parse_survey_and_subdivisions(survey_str: Optional[str], subdiv_str: Optional[str] = None) -> Dict[str, Set[str]]:
    """Extract normalized full 'base/subdiv' pairs and base survey numbers across multiple schedules."""
    pairs: Set[str] = set()
    bases: Set[str] = set()
    if survey_str:
        for m in re.findall(r"\d+/\d+[A-Za-z]*", survey_str):
            pairs.add(m.lower())
            bases.add(m.split("/")[0])
        for m in re.findall(r"\b\d+\b", survey_str):
            # Avoid capturing single-letter/small subdivision-only numbers when paired with /
            bases.add(m)
    if subdiv_str:
        subs = re.findall(r"\d+[A-Za-z]*", subdiv_str)
        # Apply to all bases if single base, or pair sensibly
        if len(bases) == 1:
            b = next(iter(bases))
            for sub in subs:
                pairs.add(f"{b}/{sub.lower()}")
        elif survey_str:
            first_base = re.findall(r"\d+", survey_str)
            if first_base:
                for sub in subs:
                    pairs.add(f"{first_base[0]}/{sub.lower()}")
    tokens = _extract_survey_tokens(survey_str, subdiv_str)
    return {"pairs": pairs, "bases": bases, "tokens": tokens}


def compare_survey_identifiers(
    doc_survey: Optional[str],
    doc_subdiv: Optional[str],
    off_survey: Optional[str],
    off_subdiv: Optional[str],
) -> Dict[str, Any]:
    """Compare single or multiple survey/subdivision identifiers deterministically."""
    d_info = parse_survey_and_subdivisions(doc_survey, doc_subdiv)
    o_info = parse_survey_and_subdivisions(off_survey, off_subdiv)
    if not d_info["tokens"] or not o_info["tokens"]:
        return {
            "result": "MISSING_IN_OFFICIAL_RECORD" if d_info["tokens"] else "MISSING_IN_DOCUMENT",
            "reason": "Survey/subdivision missing in one of the records.",
            "needs_review": True,
        }
    if d_info["pairs"] and o_info["pairs"]:
        if d_info["pairs"] == o_info["pairs"]:
            return {"result": "EXACT_MATCH", "reason": f"Survey/subdivision exact match ({sorted(d_info['pairs'])}).", "needs_review": False}
        if d_info["pairs"].intersection(o_info["pairs"]):
            return {
                "result": "NORMALIZED_MATCH",
                "reason": f"Matched subdivision(s) {sorted(d_info['pairs'] & o_info['pairs'])}; note Old/New or multi-schedule items {sorted(d_info['pairs'] ^ o_info['pairs'])}.",
                "needs_review": bool(d_info["pairs"] ^ o_info["pairs"]),
            }
        return {
            "result": "MISMATCH",
            "reason": f"Conflicting survey subdivisions: {sorted(d_info['pairs'])} vs {sorted(o_info['pairs'])}.",
            "needs_review": True,
        }
    if d_info["bases"].intersection(o_info["bases"]):
        return {
            "result": "NORMALIZED_MATCH",
            "reason": f"Base survey number matches ({sorted(d_info['bases'] & o_info['bases'])}); subdivision confirmation recommended.",
            "needs_review": True,
        }
    return {
        "result": "MISMATCH",
        "reason": f"Survey numbers do not match: {sorted(d_info['tokens'])} vs {sorted(o_info['tokens'])}.",
        "needs_review": True,
    }


def compare_extents(
    doc_extent: Optional[str],
    doc_unit: Optional[str],
    off_extent: Optional[str],
    off_unit: Optional[str],
    tolerance_ratio: float = 0.10,
) -> Dict[str, Any]:
    """Compare property extents after unit normalization to square feet."""
    s1, l1 = parse_extent_sqft(doc_extent, doc_unit)
    s2, l2 = parse_extent_sqft(off_extent, off_unit)
    if s1 is None or s2 is None:
        return {
            "result": "NOT_VERIFIED",
            "reason": f"Unable to parse numeric extent from one or both records ({doc_extent!r} vs {off_extent!r}).",
            "needs_review": True,
        }
    diff = abs(s1 - s2) / max(s1, s2, 1.0)
    if diff <= 0.01:
        return {"result": "EXACT_MATCH", "reason": f"Normalized extent matches (~{s1} sq.ft vs ~{s2} sq.ft).", "needs_review": False}
    if diff <= tolerance_ratio:
        return {"result": "NORMALIZED_MATCH", "reason": f"Extent within {round(diff*100, 1)}% tolerance (~{s1} sq.ft vs ~{s2} sq.ft).", "needs_review": False}
    return {
        "result": "MISMATCH",
        "reason": f"Extent discrepancy of {round(diff*100, 1)}%: {l1 or doc_extent} (~{s1} sq.ft) vs {l2 or off_extent} (~{s2} sq.ft).",
        "needs_review": True,
    }


def normalize_reg_number(raw: Optional[str]) -> str:
    """Normalize 'Doc No. 6256 of 2021' or '6256 / 2021' to '6256/2021'."""
    if not raw:
        return ""
    m = re.search(r"(\d{1,6})\s*(?:/|of)\s*(\d{4})", raw, re.IGNORECASE)
    if m:
        return f"{int(m.group(1))}/{m.group(2)}"
    return re.sub(r"\s+", "", raw).upper()


def normalize_sro(raw: Optional[str]) -> str:
    if not raw:
        return ""
    s = re.sub(r"\b(?:s\.?\s*r\.?\s*o\.?|sub[\s\-]*registrar\s*office(?:\s*at)?)\b", "", raw, flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]", "", s.lower())


def compare_registration_numbers(doc_no: Optional[str], off_no: Optional[str]) -> Dict[str, Any]:
    n1 = normalize_reg_number(doc_no)
    n2 = normalize_reg_number(off_no)
    if not n1 or not n2:
        return {"result": "MISSING_IN_OFFICIAL_RECORD" if n1 else "MISSING_IN_DOCUMENT", "reason": "Missing registration number.", "needs_review": True}
    if n1 == n2:
        return {"result": "EXACT_MATCH", "reason": f"Registration number matches ({n1}).", "needs_review": False}
    return {"result": "MISMATCH", "reason": f"Registration number mismatch: {n1} vs {n2}.", "needs_review": True}


def compare_dates(doc_date: Optional[str], off_date: Optional[str], label: str = "Date") -> Dict[str, Any]:
    i1 = normalize_date_str(doc_date)
    i2 = normalize_date_str(off_date)
    if not i1 or not i2:
        return {"result": "NOT_VERIFIED", "reason": f"{label} missing or unparseable ({doc_date!r} vs {off_date!r}).", "needs_review": True}
    if i1 == i2:
        return {"result": "EXACT_MATCH", "reason": f"{label} matches ({i1}).", "needs_review": False}
    return {"result": "MISMATCH", "reason": f"{label} conflict: {i1} vs {i2}.", "needs_review": True}


def compare_location_fields(doc_data: Dict[str, Any], off_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Compare district, taluk, and village deterministically."""
    results = []
    for fld in ("district", "taluk", "village"):
        v1 = (doc_data.get(fld) or "").strip()
        v2 = (off_data.get(fld) or "").strip()
        if not v1 and not v2:
            continue
        if not v1 or not v2:
            results.append({
                "field_name": fld,
                "document_value": v1 or "Missing",
                "government_record_value": v2 or "Missing",
                "comparison_result": "MISSING_IN_OFFICIAL_RECORD" if v1 else "MISSING_IN_DOCUMENT",
                "evidence_text": f"{fld.title()} missing in {'official record' if v1 else 'uploaded document'}.",
            })
            continue
        k1 = phonetic_canonical(v1)
        k2 = phonetic_canonical(v2)
        if re.sub(r"[^a-z0-9]", "", v1.lower()) == re.sub(r"[^a-z0-9]", "", v2.lower()):
            res_code = "EXACT_MATCH"
            ev = f"{fld.title()} matches ({v1})."
        elif SequenceMatcher(None, k1, k2).ratio() >= 0.80:
            res_code = "TRANSLITERATION_VARIATION_REVIEW"
            ev = f"{fld.title()} spelling/transliteration variation: '{v1}' vs '{v2}'."
        else:
            res_code = "MISMATCH"
            ev = f"Conflicting {fld}: '{v1}' vs '{v2}'."
        results.append({
            "field_name": fld,
            "document_value": v1,
            "government_record_value": v2,
            "comparison_result": res_code,
            "evidence_text": ev,
        })
    return results


def evaluate_ec_coverage(
    ec_data: Dict[str, Any],
    deed_records: List[Dict[str, Any]],
    search_start: Optional[str] = None,
    search_end: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluate Encumbrance Certificate (EC) search period limitations, missing deed entries,
    and duplicate/overlapping transaction signals.
    """
    issues: List[Dict[str, Any]] = []
    s_start = normalize_date_str(search_start or ec_data.get("search_period_start"))
    s_end = normalize_date_str(search_end or ec_data.get("search_period_end"))

    # Search period gap check
    if not s_start or not s_end:
        issues.append({
            "type": "EC_SEARCH_PERIOD_LIMITATION",
            "severity": "MEDIUM",
            "description": "EC search start/end dates not fully specified. Note: An EC covers only registered entries within its search period and is NOT proof of absence of other claims.",
        })
    else:
        try:
            yr_start = int(s_start[:4])
            yr_end = int(s_end[:4])
            if (yr_end - yr_start) < 13:
                issues.append({
                    "type": "EC_SEARCH_PERIOD_LIMITATION",
                    "severity": "MEDIUM",
                    "description": f"EC search period ({s_start} to {s_end}) spans only {yr_end - yr_start} year(s); standard Tamil Nadu due diligence requires at least 13-30 years.",
                })
        except Exception:
            pass

        for deed in deed_records:
            d_iso = normalize_date_str(deed.get("registration_date") or deed.get("execution_date"))
            if d_iso and (d_iso < s_start or d_iso > s_end):
                issues.append({
                    "type": "EC_SEARCH_PERIOD_LIMITATION",
                    "severity": "HIGH",
                    "description": f"Deed {deed.get('document_number') or deed.get('document_name')} ({d_iso}) falls outside EC search period ({s_start} to {s_end}).",
                })

    # Check whether expected deed numbers appear in EC text/entries
    ec_blob = (ec_data.get("raw_text") or "") + " " + " ".join(str(x) for x in (ec_data.get("document_numbers") or []))
    ec_doc_nos = {normalize_reg_number(m) for m in re.findall(r"\d{1,6}\s*(?:/|of)\s*\d{4}", ec_blob, re.IGNORECASE)}

    for deed in deed_records:
        dno = normalize_reg_number(deed.get("document_number"))
        if dno and dno not in ec_doc_nos:
            issues.append({
                "type": "MISSING_EC_ENTRY",
                "severity": "HIGH",
                "description": f"Registered deed {dno} ({deed.get('document_name')}) was not found among EC entries ({sorted(ec_doc_nos) or 'None parsed'}). Verify SRO/book/search period.",
            })

    # Check if EC entries mention mortgages / charges / duplicate transfers
    ec_low = ec_blob.lower()
    if any(k in ec_low for k in ("mortgage", "hypothecation", "attachment", "lis pendens", "அடமான")):
        issues.append({
            "type": "EC_ENCUMBRANCE_DETECTED",
            "severity": "HIGH",
            "description": "EC text references a mortgage/charge/attachment entry. Obtain registered discharge/release receipt and verify at SRO.",
        })

    return {
        "search_period_start": s_start,
        "search_period_end": s_end,
        "ec_doc_numbers_found": sorted(ec_doc_nos),
        "issues": issues,
    }
