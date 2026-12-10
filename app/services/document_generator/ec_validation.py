"""
Phase 3 EC Translation Quality Validation & Provenance Reporter.

Validates complete Encumbrance Certificate translation and layout reconstruction:
- Page count parity (source vs translated)
- Table & row count parity
- Retention of Document Numbers, Dates, Monetary Amounts & Survey Numbers
- Detection of remaining untranslated Tamil text blocks
- Detection of overlapping text boxes, out-of-bounds text, and font-shrink overflows
- Reporting of [UNREADABLE IN SOURCE] & low-confidence OCR blocks
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
import fitz  # PyMuPDF


_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]+")
_DOC_NO_RE = re.compile(r"\b\d{1,6}\s*/\s*(?:19|20)\d{2}\b")
_DATE_RE = re.compile(
    r"\b\d{1,2}\s*[-/\.]\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|\d{1,2})\s*[-/\.]\s*\d{2,4}\b",
    re.IGNORECASE,
)
_AMOUNT_RE = re.compile(r"\b\d{4,}(?:,\d{2,3})*\s*/-")
_SURVEY_RE = re.compile(r"\b\d{1,4}/\d{1,4}[A-Za-z0-9]*\b")


def _norm_token(val: str) -> str:
    return re.sub(r"\s+", "", val.strip()).upper()


def _extract_identifiers(text: str) -> Dict[str, List[str]]:
    doc_nos = sorted({_norm_token(m) for m in _DOC_NO_RE.findall(text or "")})
    dates = sorted({_norm_token(m) for m in _DATE_RE.findall(text or "")})
    amounts = sorted({_norm_token(m) for m in _AMOUNT_RE.findall(text or "")})
    # Exclude doc_nos (YYYY year suffix) from survey list
    doc_set = set(doc_nos)
    surveys = sorted({_norm_token(m) for m in _SURVEY_RE.findall(text or "") if _norm_token(m) not in doc_set})
    return {
        "doc_numbers": doc_nos,
        "dates": dates,
        "amounts": amounts,
        "survey_numbers": surveys,
    }


def _rect_overlap_area(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    return (ix1 - ix0) * (iy1 - iy0)


class ECTranslationValidator:
    """Validates EC English PDF fidelity, completeness, and geometric fit."""

    @staticmethod
    def validate(
        original_pdf_path: Optional[str],
        output_pdf_path: str,
        page_metrics: List[Dict[str, Any]],
        confidence_threshold: float = 75.0,
    ) -> Dict[str, Any]:
        """Run full page-by-page validation comparing source EC PDF against translated output PDF."""
        src_doc = fitz.open(original_pdf_path) if (original_pdf_path and fitz) else None
        out_doc = fitz.open(output_pdf_path)

        try:
            src_pages_cnt = len(src_doc) if src_doc else len(page_metrics)
            out_pages_cnt = len(out_doc)
            page_count_match = src_pages_cnt == out_pages_cnt

            metrics_by_page = {int(m["page_number"]): m for m in page_metrics if "page_number" in m}
            per_page_reports: List[Dict[str, Any]] = []
            all_unreadable_blocks: List[Dict[str, Any]] = []
            warnings: List[str] = []

            if not page_count_match:
                warnings.append(
                    f"Page count mismatch: source has {src_pages_cnt} page(s), translated PDF has {out_pages_cnt}."
                )

            for idx in range(out_pages_cnt):
                pno = idx + 1
                out_page = out_doc[idx]
                out_text = out_page.get_text("text") or ""
                out_ids = _extract_identifiers(out_text)

                meta = metrics_by_page.get(pno, {})
                src_text = meta.get("source_text", "")
                if src_doc and idx < len(src_doc):
                    digital_src = (src_doc[idx].get_text("text") or "").strip()
                    if len(digital_src) >= 20:
                        src_text = digital_src

                src_ids = _extract_identifiers(src_text)

                missing_docs = [x for x in src_ids["doc_numbers"] if x not in out_ids["doc_numbers"]]
                missing_dates = [x for x in src_ids["dates"] if x not in out_ids["dates"]]
                missing_amounts = [x for x in src_ids["amounts"] if x not in out_ids["amounts"]]
                missing_surveys = [x for x in src_ids["survey_numbers"] if x not in out_ids["survey_numbers"]]

                # Table row count check
                src_table_rows = 0
                src_table_count = 0
                if src_doc and idx < len(src_doc):
                    try:
                        stabs = src_doc[idx].find_tables()
                        src_table_count = len(stabs.tables)
                        src_table_rows = sum(len(tb.extract()) for tb in stabs.tables)
                    except Exception:
                        pass

                out_table_rows = 0
                out_table_count = 0
                try:
                    otabs = out_page.find_tables()
                    out_table_count = len(otabs.tables)
                    out_table_rows = sum(len(tb.extract()) for tb in otabs.tables)
                except Exception:
                    pass

                row_count_match = (src_table_rows == 0) or (out_table_rows >= src_table_rows)

                # Remaining untranslated Tamil blocks in output PDF
                rem_tamil_blocks = []
                for b in out_page.get_text("blocks"):
                    bt = (b[4] or "").strip()
                    if bt and _TAMIL_RE.search(bt):
                        rem_tamil_blocks.append(bt[:80])

                # Pairwise overlap & page bounds checks on inserted rects
                inserted_boxes: List[Dict[str, Any]] = meta.get("inserted_boxes", [])
                overlapping_blocks: List[Dict[str, Any]] = []
                out_of_bounds_blocks: List[Dict[str, Any]] = []
                overflow_blocks: List[Dict[str, Any]] = []

                pw, ph = out_page.rect.width, out_page.rect.height
                for bi, box in enumerate(inserted_boxes):
                    r = box.get("rect")
                    if not r:
                        continue
                    if r[0] < 0 or r[1] < 0 or r[2] > pw + 1.0 or r[3] > ph + 1.0:
                        out_of_bounds_blocks.append({"id": box.get("id"), "rect": r})
                    if box.get("overflow"):
                        overflow_blocks.append({"id": box.get("id"), "text": box.get("text", "")[:70]})
                    if "[UNREADABLE IN SOURCE]" in box.get("text", ""):
                        blk_info = {
                            "page_number": pno,
                            "block_id": box.get("id"),
                            "reason": "Marked [UNREADABLE IN SOURCE]",
                            "source_text": box.get("source_text", "")[:90],
                        }
                        all_unreadable_blocks.append(blk_info)

                    for bj in range(bi + 1, len(inserted_boxes)):
                        r2 = inserted_boxes[bj].get("rect")
                        if not r2:
                            continue
                        ov = _rect_overlap_area(r, r2)
                        if ov > 12.0:  # ignore hairline 1-2pt border adjacency
                            overlapping_blocks.append({
                                "block_a": box.get("id"),
                                "block_b": inserted_boxes[bj].get("id"),
                                "overlap_area_pt2": round(ov, 1),
                            })

                # Low OCR confidence block check
                ocr_conf = float(meta.get("ocr_confidence", 100.0))
                trans_conf = float(meta.get("translation_confidence", 95.0))
                for low_b in meta.get("low_confidence_blocks", []):
                    all_unreadable_blocks.append({"page_number": pno, **low_b})

                page_issues = []
                if missing_docs:
                    page_issues.append(f"Missing document numbers: {missing_docs}")
                if missing_dates:
                    page_issues.append(f"Missing dates: {missing_dates}")
                if missing_amounts:
                    page_issues.append(f"Missing amounts: {missing_amounts}")
                if missing_surveys:
                    page_issues.append(f"Missing survey numbers: {missing_surveys}")
                if not row_count_match:
                    page_issues.append(f"Table rows mismatch (src={src_table_rows}, out={out_table_rows})")
                if rem_tamil_blocks:
                    page_issues.append(f"{len(rem_tamil_blocks)} untranslated Tamil block(s) remain")
                if overlapping_blocks:
                    page_issues.append(f"{len(overlapping_blocks)} overlapping text region(s)")
                if out_of_bounds_blocks:
                    page_issues.append(f"{len(out_of_bounds_blocks)} block(s) outside page bounds")
                if overflow_blocks:
                    page_issues.append(f"{len(overflow_blocks)} text block(s) compressed/overflowed")
                if ocr_conf < confidence_threshold:
                    page_issues.append(f"OCR confidence {ocr_conf:.1f}% below threshold {confidence_threshold:.1f}%")

                warnings.extend([f"Page {pno}: {iss}" for iss in page_issues])

                per_page_reports.append({
                    "page_number": pno,
                    "source_table_count": src_table_count,
                    "translated_table_count": out_table_count,
                    "source_table_rows": src_table_rows,
                    "translated_table_rows": out_table_rows,
                    "row_count_match": row_count_match,
                    "translated_block_count": len(inserted_boxes),
                    "missing_doc_numbers": missing_docs,
                    "missing_dates": missing_dates,
                    "missing_amounts": missing_amounts,
                    "missing_survey_numbers": missing_surveys,
                    "remaining_tamil_blocks": rem_tamil_blocks,
                    "overlapping_blocks": overlapping_blocks,
                    "out_of_bounds_blocks": out_of_bounds_blocks,
                    "overflow_blocks": overflow_blocks,
                    "ocr_confidence": round(ocr_conf, 2),
                    "translation_confidence": round(trans_conf, 2),
                    "page_status": "NEEDS_HUMAN_REVIEW" if page_issues else "VALIDATED",
                    "issues": page_issues,
                })

            overall_status = "VALIDATED" if (page_count_match and not warnings and not all_unreadable_blocks) else "WARNINGS_REVIEW_REQUIRED"
            return {
                "overall_status": overall_status,
                "source_page_count": src_pages_cnt,
                "translated_page_count": out_pages_cnt,
                "page_count_match": page_count_match,
                "unreadable_or_low_confidence_blocks": all_unreadable_blocks,
                "warnings": warnings,
                "per_page": per_page_reports,
            }
        finally:
            if src_doc:
                src_doc.close()
            out_doc.close()
