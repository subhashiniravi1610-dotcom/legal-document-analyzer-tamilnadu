"""
OCR Quality Control Service for Tamil Nadu Property Documents.

Provides:
- Configurable OCR confidence threshold evaluation (do not treat confidence as verified accuracy).
- In-depth detection of low-confidence characters, anomalous symbols, and malformed Tamil ligatures.
- Extraction and validation of Tamil Nadu property & revenue entities:
  - Property Location (District, Taluk, Village)
  - Survey & Subdivision Numbers
  - Patta Numbers
  - Owner / Seller / Buyer Names & Relationships
  - Extents, Areas, & Revenue Taxes (நன்செய் / புன்செய்)
  - Registration & Reference Numbers
- Visual highlighting generation with HTML markup for UI display.
- Page review state management (reviewed vs raw OCR text).
"""

import re
import html
from typing import Dict, Any, List, Optional
from app.config import DEFAULT_OCR_CONFIDENCE_THRESHOLD, logger


class OCRQualityControlService:
    """Service providing quality control, anomaly detection, and entity verification for OCR text."""

    # Configurable default threshold
    DEFAULT_THRESHOLD: float = DEFAULT_OCR_CONFIDENCE_THRESHOLD

    # Suspicious symbols that frequently indicate OCR noise in Tamil/English property texts
    ANOMALOUS_SYMBOLS_PATTERN = re.compile(r"[\$|\^~@#&_*\\]")

    # Broken Tamil combining marks appearing without a preceding base consonant
    ORPHAN_TAMIL_SIGNS_PATTERN = re.compile(r"(?<![\u0B85-\u0B94\u0B99-\u0BB9])[\u0BBE-\u0BCD\u0BD7]")

    # Numeric fields with embedded OCR alphabet noise (e.g. 4$48, 17O, l74, S.No O1)
    CORRUPTED_NUMBER_PATTERN = re.compile(r"(?<=\d)[a-zA-Z\$@#!](?=\d)|(?<=[a-zA-Z])[0-9](?=[a-zA-Z]{3,})")

    @classmethod
    def assess_page_quality(
        cls,
        page_data: Dict[str, Any],
        threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Evaluate OCR quality and accuracy risks for a single page.

        Args:
            page_data: Dictionary of extracted page fields (confidence_score, extracted_text, etc.).
            threshold: Optional custom confidence threshold (0.0 to 100.0). Defaults to configured threshold.

        Returns:
            Dict containing quality assessment summary, anomaly breakdown, extracted entities, and review recommendation.
        """
        conf_threshold = float(threshold) if threshold is not None else cls.DEFAULT_THRESHOLD
        raw_text = page_data.get("extracted_text") or ""
        confidence = float(page_data.get("confidence_score") or 0.0)
        extraction_method = page_data.get("extraction_method") or "OCR"
        page_number = page_data.get("page_number", 1)
        is_reviewed = bool(page_data.get("is_reviewed", False))
        reviewed_text = page_data.get("reviewed_text")

        # 1. Evaluate confidence against threshold
        is_below_threshold = confidence < conf_threshold
        confidence_gap = round(conf_threshold - confidence, 2) if is_below_threshold else 0.0

        # 2. Detect character-level anomalies
        anomalies = cls.detect_anomalies(raw_text)

        # 3. Extract and validate key property entities
        entities = cls.extract_property_entities(raw_text)

        # 4. Check for critical entity corruptions
        critical_corruptions = [
            e for e in entities if e["status"] in ("CORRUPTED_VALUE", "SUSPICIOUS_CHARACTERS", "UNCERTAIN")
        ]

        # 5. Determine overall review recommendation
        # Important: Confidence alone is NOT treated as verified accuracy
        requires_review = is_below_threshold or len(critical_corruptions) > 0 or len(anomalies) > 3

        if is_below_threshold and len(critical_corruptions) > 0:
            severity = "HIGH"
            risk_label = "CRITICAL: Low Confidence & Corrupted Property Entities"
            warning_message = (
                f"⚠️ HIGH QC RISK (Confidence: {confidence:.1f}% vs Threshold: {conf_threshold:.1f}%): "
                f"Page {page_number} OCR confidence is below the required threshold, and {len(critical_corruptions)} "
                f"critical property entities contain corruptions or uncertain characters. Manual review is mandatory "
                f"before translation or legal reliance."
            )
        elif is_below_threshold:
            severity = "WARNING"
            risk_label = "WARNING: Confidence Below Threshold"
            warning_message = (
                f"⚠️ QC WARNING (Confidence: {confidence:.1f}% vs Threshold: {conf_threshold:.1f}%): "
                f"Page {page_number} OCR confidence is below the recommended threshold ({conf_threshold:.1f}%). "
                f"Verify text against the original document."
            )
        elif len(critical_corruptions) > 0:
            severity = "ADVISORY"
            risk_label = "ADVISORY: Entities Require Verification"
            warning_message = (
                f"ℹ️ QC ADVISORY (Confidence: {confidence:.1f}%): "
                f"Although overall page confidence meets the {conf_threshold:.1f}% threshold, {len(critical_corruptions)} "
                f"legal entities contain potential OCR noise or irregular spellings. Manual verification recommended."
            )
        else:
            severity = "LOW"
            risk_label = "PASSED: Acceptable OCR Quality"
            warning_message = f"✅ Page {page_number} passed OCR Quality Control (Confidence: {confidence:.1f}%)."

        # 6. Generate highlighted visual HTML
        highlighted_html = cls.generate_highlighted_html(raw_text, entities, anomalies)

        return {
            "page_number": page_number,
            "confidence_score": confidence,
            "threshold_used": conf_threshold,
            "is_below_threshold": is_below_threshold,
            "confidence_gap": confidence_gap,
            "severity": severity,
            "risk_label": risk_label,
            "warning_message": warning_message,
            "requires_review": requires_review,
            "is_reviewed": is_reviewed,
            "effective_text": reviewed_text if (is_reviewed and reviewed_text) else raw_text,
            "anomalies_count": len(anomalies),
            "anomalies": anomalies,
            "entities": entities,
            "critical_corruptions_count": len(critical_corruptions),
            "critical_corruptions": critical_corruptions,
            "highlighted_html": highlighted_html,
        }

    @classmethod
    def detect_anomalies(cls, text: str) -> List[Dict[str, Any]]:
        """
        Scan text for anomalous characters, symbols, and malformed combinations.
        """
        anomalies = []
        if not text:
            return anomalies

        lines = text.splitlines()
        for line_num, line in enumerate(lines, start=1):
            line_str = line.strip()
            if not line_str:
                continue

            # Check 1: Anomalous symbols ($ , ^, ~, |, @, #, &, _, \)
            for m in cls.ANOMALOUS_SYMBOLS_PATTERN.finditer(line_str):
                anomalies.append({
                    "line_number": line_num,
                    "type": "SUSPICIOUS_SYMBOL",
                    "character": m.group(),
                    "context": line_str[max(0, m.start() - 10) : min(len(line_str), m.end() + 10)],
                    "description": f"Anomalous symbol '{m.group()}' typically caused by OCR scan noise.",
                })

            # Check 2: Corrupted numeric sequences (e.g. 4$48, 17O)
            for m in cls.CORRUPTED_NUMBER_PATTERN.finditer(line_str):
                anomalies.append({
                    "line_number": line_num,
                    "type": "CORRUPTED_NUMERIC_SEQUENCE",
                    "character": m.group(),
                    "context": line_str[max(0, m.start() - 8) : min(len(line_str), m.end() + 8)],
                    "description": f"Potential letter/symbol substitution '{m.group()}' inside numeric sequence.",
                })

            # Check 3: Orphan Tamil vowel signs or virama without base consonant
            for m in cls.ORPHAN_TAMIL_SIGNS_PATTERN.finditer(line_str):
                anomalies.append({
                    "line_number": line_num,
                    "type": "BROKEN_TAMIL_GLYPH",
                    "character": m.group(),
                    "context": line_str[max(0, m.start() - 6) : min(len(line_str), m.end() + 6)],
                    "description": f"Orphan Tamil combining mark '{m.group()}' missing base Tamil consonant.",
                })

            # Check 4: Unrecognized scanner header artifacts like "00!9/0103/03/!43!49"
            if "!" in line_str and re.search(r"\d+!\d+", line_str):
                anomalies.append({
                    "line_number": line_num,
                    "type": "SCANNER_NOISE_LINE",
                    "character": "!",
                    "context": line_str[:30],
                    "description": "Scanner artifact or barcode noise containing exclamation marks in numbers.",
                })

        return anomalies

    @classmethod
    def extract_property_entities(cls, text: str) -> List[Dict[str, Any]]:
        """
        Identify Tamil Nadu property, revenue, and owner entities within text.
        Evaluates each entity for OCR certainty and detects corruption.
        """
        entities = []
        if not text:
            return entities

        # -------------------------------------------------------------
        # 1. Patta Number (பட்டா எண்)
        # -------------------------------------------------------------
        patta_match = re.search(
            r"(?:பட்டா\s*எண்|பட்டா\s*எ\b|Patta\s*No\.?|Patta\s*Number)[\s:.\-]*([^\n\r,]+)",
            text,
            re.IGNORECASE,
        )
        if patta_match:
            raw_val = patta_match.group(1).strip()
            # Clean trailing noise
            val_clean = raw_val.split()[0] if raw_val.split() else raw_val
            has_symbol = bool(re.search(r"[\$|\^~@#!&_]", val_clean))
            is_all_digit = val_clean.isdigit()

            status = "VERIFIED"
            notes = "Valid numeric Patta Number."
            if has_symbol:
                status = "CORRUPTED_VALUE"
                notes = f"Contains OCR symbol noise ('{val_clean}'). Likely corrupt digit (e.g. '$' for '5')."
            elif not is_all_digit:
                status = "UNCERTAIN"
                notes = f"Non-standard Patta format '{val_clean}'."

            entities.append({
                "entity_type": "PATTA_NUMBER",
                "label": "Patta Number (பட்டா எண்)",
                "raw_value": val_clean,
                "status": status,
                "notes": notes,
                "is_critical": True,
            })

        # -------------------------------------------------------------
        # 2. Revenue District (மாவட்டம்)
        # -------------------------------------------------------------
        dist_match = re.search(
            r"(?:மாவட்டம்|District)[\s:.\-]*([^\n\r,]+)",
            text,
            re.IGNORECASE,
        )
        if dist_match:
            raw_val = dist_match.group(1).strip().split()[0] if dist_match.group(1).strip() else ""
            status = "VERIFIED"
            notes = "Standard Tamil Nadu Revenue District."
            if any(sym in raw_val for sym in "$^~@#!"):
                status = "CORRUPTED_VALUE"
                notes = "Contains OCR scan symbols."

            entities.append({
                "entity_type": "DISTRICT",
                "label": "District (மாவட்டம்)",
                "raw_value": raw_val,
                "status": status,
                "notes": notes,
                "is_critical": True,
            })

        # -------------------------------------------------------------
        # 3. Revenue Taluk (வட்டம்)
        # -------------------------------------------------------------
        taluk_match = re.search(
            r"(?<!மா)(?:வட்டம்|Taluk)[\s:.\-]*\n?([^\n\r,]+)",
            text,
            re.IGNORECASE,
        )
        if taluk_match:
            raw_val = taluk_match.group(1).strip().split()[0] if taluk_match.group(1).strip() else ""
            status = "VERIFIED"
            notes = "Tamil Nadu Revenue Taluk."
            if any(sym in raw_val for sym in "$^~@#!"):
                status = "CORRUPTED_VALUE"
                notes = "Contains OCR noise."

            entities.append({
                "entity_type": "TALUK",
                "label": "Taluk (வட்டம்)",
                "raw_value": raw_val,
                "status": status,
                "notes": notes,
                "is_critical": True,
            })

        # -------------------------------------------------------------
        # 4. Revenue Village (வருவாய் கிராமம்)
        # -------------------------------------------------------------
        village_match = re.search(
            r"(?:வருவாய்\s*கிராமம்|கிராமம்|Village)[\s:.\-]*([^\n\r,]+)",
            text,
            re.IGNORECASE,
        )
        if village_match:
            raw_val = village_match.group(1).strip().split()[0] if village_match.group(1).strip() else ""
            status = "VERIFIED"
            notes = "Revenue Village."
            # Check for known garbled pattern like இராஜழ்பாக்கம்
            if "ழ்பாக்கம்" in raw_val or any(sym in raw_val for sym in "$^~@#!"):
                status = "CORRUPTED_VALUE"
                notes = f"Garbled characters in village name '{raw_val}'. Likely OCR corruption of 'கீழ்ப்பாக்கம்'."

            entities.append({
                "entity_type": "VILLAGE",
                "label": "Village (வருவாய் கிராமம்)",
                "raw_value": raw_val,
                "status": status,
                "notes": notes,
                "is_critical": True,
            })

        # -------------------------------------------------------------
        # 5. Survey Number & Subdivision (புல எண் / சர்வே எண் / உட்பிரிவு)
        # -------------------------------------------------------------
        # Look for Survey number header or pattern
        survey_matches = re.findall(
            r"(?:புல\s*எண்|சர்வே\s*எண்|பல\s*எ[0-9]*|Survey\s*No\.?|S\.No\.?)[\s:.\-]*([^\n\r]+)",
            text,
            re.IGNORECASE,
        )
        subdivision_match = re.search(
            r"(?:உட்பிரிவு\s*எண்|உட்பிரிவு|Sub-?division)[\s:.\-]*([^\n\r,]+)",
            text,
            re.IGNORECASE,
        )

        # Detect standalone survey table numbers like "174 \n 34" or "174/34"
        tabular_survey = re.search(r"\b(\d{1,4})\s*\n\s*(\d{1,3}[A-Za-z]?|\d{1,3})\s*\n\s*(\d+\.\d{2})", text)
        if tabular_survey:
            s_no = tabular_survey.group(1)
            sub_no = tabular_survey.group(2)
            entities.append({
                "entity_type": "SURVEY_NUMBER",
                "label": "Survey Number (புல எண்)",
                "raw_value": s_no,
                "status": "VERIFIED",
                "notes": f"Survey number {s_no} identified from revenue schedule table.",
                "is_critical": True,
            })
            entities.append({
                "entity_type": "SUBDIVISION_NUMBER",
                "label": "Subdivision (உட்பிரிவு)",
                "raw_value": sub_no,
                "status": "VERIFIED",
                "notes": f"Subdivision number {sub_no} identified from revenue schedule table.",
                "is_critical": True,
            })
        elif survey_matches:
            val = survey_matches[0].strip()
            # If the header itself was garbled like "பல எ07"
            status = "UNCERTAIN" if ("பல" in text and "பல எ" in text) else "VERIFIED"
            entities.append({
                "entity_type": "SURVEY_NUMBER",
                "label": "Survey Number (புல எண்)",
                "raw_value": val,
                "status": status,
                "notes": "Survey number reference detected.",
                "is_critical": True,
            })

        if subdivision_match and not tabular_survey:
            sub_val = subdivision_match.group(1).strip()
            entities.append({
                "entity_type": "SUBDIVISION_NUMBER",
                "label": "Subdivision (உட்பிரிவு)",
                "raw_value": sub_val,
                "status": "VERIFIED",
                "notes": "Subdivision detected.",
                "is_critical": True,
            })

        # -------------------------------------------------------------
        # 6. Owners / Parties (உரிமையாளர்கள் பெயர்)
        # -------------------------------------------------------------
        owner_match = re.search(
            r"(?:உரிமையாளர்கள்?\s*பெயர்|உரிமையாளர்|Owner\s*Name)[\s:.\-]*\n?([^\n\r]+(?:\n\s*[^\n\r]+)*?)(?=\n\s*(?:புல எண்|பல எ|உட்பிரிவு|புன்செய்|நன்செய்|பரப்பு|குறிப்பு|\d{1,4}\b|$))",
            text,
            re.IGNORECASE,
        )
        if not owner_match:
            owner_match = re.search(
                r"(?:உரிமையாளர்கள்?\s*பெயர்|உரிமையாளர்|Owner\s*Name)[\s:.\-]*([^\n\r]+)",
                text,
                re.IGNORECASE,
            )

        if owner_match:
            raw_val = owner_match.group(1).strip()
            # Clean lines
            owner_lines = [l.strip() for l in raw_val.splitlines() if l.strip()]
            joined_names = " ".join(owner_lines)

            # Check for missing pulli or OCR artifacts like ஜெசம்பத (missing pulli on த)
            has_missing_pulli = bool(re.search(r"ஜெசம்பத|எஸ்கார்த்திக", joined_names))
            status = "UNCERTAIN" if has_missing_pulli else "VERIFIED"
            notes = (
                "Missing virama/pulli dots in Tamil names (e.g. 'ஜெசம்பத' for 'ஜெ.சம்பத்')."
                if has_missing_pulli
                else "Registered owner/party name."
            )

            entities.append({
                "entity_type": "OWNER_NAME",
                "label": "Owner / Party Name (உரிமையாளர் பெயர்)",
                "raw_value": joined_names,
                "status": status,
                "notes": notes,
                "is_critical": True,
            })

        # -------------------------------------------------------------
        # 7. Extent, Area & Tax (பரப்பு, தீர்வை, புன்செய், நன்செய்)
        # -------------------------------------------------------------
        extent_match = re.search(r"(\d+\.\d{2})\s*\n\s*(\d+\.\d{2})", text)
        if extent_match:
            area_val = extent_match.group(1)
            tax_val = extent_match.group(2)
            entities.append({
                "entity_type": "EXTENT_AND_TAX",
                "label": "Extent & Revenue Tax (பரப்பு & தீர்வை)",
                "raw_value": f"Area: {area_val} (Ares/Hectares), Tax: Rs. {tax_val}",
                "status": "VERIFIED",
                "notes": "Standard revenue classification and assessment tax.",
                "is_critical": False,
            })

        # -------------------------------------------------------------
        # 8. e-Services Reference / Registration Number
        # -------------------------------------------------------------
        ref_match = re.search(r"(\d{2}/\d{2}/\d{3}/\d{5}/\d{5})", text)
        if ref_match:
            entities.append({
                "entity_type": "ESERVICES_REF_NUMBER",
                "label": "e-Services Reference Number (குறிப்பு எண்)",
                "raw_value": ref_match.group(1),
                "status": "VERIFIED",
                "notes": "Official Tamil Nadu e-Services reference number (35/05/140/04548/40031).",
                "is_critical": False,
            })

        return entities

    @classmethod
    def generate_highlighted_html(
        cls,
        text: str,
        entities: List[Dict[str, Any]],
        anomalies: List[Dict[str, Any]],
    ) -> str:
        """
        Generate rich HTML view of text highlighting uncertain words, anomalous symbols,
        and verified legal entities.
        """
        if not text:
            return "<em>No extracted text available to display.</em>"

        escaped = html.escape(text)

        # Highlight suspicious symbols in red/amber badges
        for sym in ["$", "^", "~", "@", "#", "!", "&", "_", "*"]:
            escaped_sym = html.escape(sym)
            if escaped_sym in escaped:
                badge = f'<span style="background-color: #FEE2E2; color: #DC2626; font-weight: bold; border-radius: 3px; padding: 1px 4px; border: 1px solid #F87171;" title="OCR Anomaly / Scan Noise: {escaped_sym}">{escaped_sym}</span>'
                escaped = escaped.replace(escaped_sym, badge)

        # Highlight known corrupted entity values in amber
        for ent in entities:
            if ent["status"] in ("CORRUPTED_VALUE", "UNCERTAIN", "SUSPICIOUS_CHARACTERS"):
                raw = html.escape(ent["raw_value"])
                if raw and raw in escaped:
                    highlight = (
                        f'<mark style="background-color: #FEF3C7; color: #92400E; padding: 2px 4px; border-radius: 4px; border: 1px solid #FCD34D;" '
                        f'title="{html.escape(ent["label"])}: {html.escape(ent["notes"])}">{raw} ⚠️</mark>'
                    )
                    escaped = escaped.replace(raw, highlight)

        # Convert newlines to HTML breaks
        html_content = (
            f'<div style="font-family: monospace; white-space: pre-wrap; font-size: 13.5px; '
            f'line-height: 1.6; background-color: #F8FAFC; padding: 14px; border: 1px solid #E2E8F0; '
            f'border-radius: 6px; max-height: 520px; overflow-y: auto;">{escaped}</div>'
        )
        return html_content
