"""
Transparent & Configurable Risk Scoring Framework (Phase 9).
Applies documented severity weights to evidence-backed findings and classifies
overall property risk status without treating AI scores as fraud probabilities.
"""

from typing import Any, Dict, List, Optional

from app.services.risk_assessment.constants import (
    DEFAULT_RISK_WEIGHTS,
    RISK_CRITICAL,
    RISK_DOC_INCOMPLETE,
    RISK_HIGH,
    RISK_INSUFFICIENT_INFO,
    RISK_LOW,
    RISK_MEDIUM,
    RISK_NO_MATERIAL_DISCREPANCY,
    RISK_VERIFICATION_PENDING,
    SCORING_METHODOLOGY_DOC,
)


GAP_FACTORS = {
    "missing_parent_deed",
    "missing_supporting_record",
    "registration_verification_unavailable",
    "legal_applicability_uncertainty",
}


class TransparentRiskScorer:
    """Deterministic, configurable weighted risk scorer separating confirmed discrepancies from documentation gaps."""

    @classmethod
    def get_effective_weights(cls, custom_weights: Optional[Dict[str, float]] = None) -> Dict[str, float]:
        weights = {k: float(v["weight"]) for k, v in DEFAULT_RISK_WEIGHTS.items()}
        if custom_weights:
            for k, val in custom_weights.items():
                if k in weights:
                    weights[k] = max(0.0, float(val))
        return weights

    @classmethod
    def score_findings(
        cls,
        findings: List[Dict[str, Any]],
        has_documents: bool,
        has_usable_data: bool,
        official_verified_all: bool,
        missing_documents: List[str],
        custom_weights: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """
        Compute deterministic, 100% reproducible scores separated into:
        - discrepancy_risk_score (0-100): inconsistencies, duplicate sales, official mismatches, authenticity cues
        - documentation_gap_score (0-100): missing parent/supporting records, pending official/legal verification
        - risk_score (0-100): primary discrepancy index (never inflating missing docs into proof of fraud)
        """
        eff_weights = cls.get_effective_weights(custom_weights)

        if not has_documents or not has_usable_data:
            return {
                "risk_score": 0.0,
                "discrepancy_risk_score": 0.0,
                "documentation_gap_score": 0.0,
                "overall_risk_category": RISK_INSUFFICIENT_INFO,
                "confidence_level": "INSUFFICIENT_EVIDENCE",
                "confidence_explanation": "No uploaded readable documents or extracted fields are available to score.",
                "factor_breakdown": [],
                "scoring_methodology": {
                    **SCORING_METHODOLOGY_DOC,
                    "formula": "Discrepancy Risk Score = min(100, sum of triggered DISCREPANCY_RISK factor weights). Documentation Gap Score tracked separately.",
                    "effective_weights": eff_weights,
                },
            }

        factor_counts: Dict[str, int] = {}
        factor_points: Dict[str, float] = {}
        factor_groups: Dict[str, str] = {}

        for f in findings:
            fkey = f.get("factor_key") or "missing_supporting_record"
            w = eff_weights.get(fkey, 5.0)
            grp = "DOCUMENTATION_GAP" if fkey in GAP_FACTORS else "DISCREPANCY_RISK"
            factor_groups[fkey] = grp
            factor_counts[fkey] = factor_counts.get(fkey, 0) + 1
            if factor_counts[fkey] == 1:
                pts = w
            else:
                pts = min(w * 1.5, factor_points[fkey] + (w * 0.25)) - factor_points[fkey]
                pts = max(0.0, round(pts, 2))
            factor_points[fkey] = round(factor_points.get(fkey, 0.0) + pts, 2)
            # Tag exact per-finding contribution so sum of finding weights matches factor_points
            f["weight_applied"] = round(pts if factor_counts[fkey] > 1 else w, 2)
            f["score_group"] = grp

        disc_raw = sum(pts for fk, pts in factor_points.items() if factor_groups[fk] == "DISCREPANCY_RISK")
        gap_raw = sum(pts for fk, pts in factor_points.items() if factor_groups[fk] == "DOCUMENTATION_GAP")
        discrepancy_score = round(min(100.0, disc_raw), 2)
        gap_score = round(min(100.0, gap_raw), 2)

        cats = {f.get("risk_category") for f in findings}
        has_discrepancy_risk = bool(cats.intersection({RISK_CRITICAL, RISK_HIGH, RISK_MEDIUM, RISK_LOW}))

        if RISK_CRITICAL in cats or (has_discrepancy_risk and discrepancy_score >= 60.0):
            overall = RISK_CRITICAL
        elif RISK_HIGH in cats or (has_discrepancy_risk and discrepancy_score >= 35.0):
            overall = RISK_HIGH
        elif RISK_MEDIUM in cats or (has_discrepancy_risk and discrepancy_score >= 15.0):
            overall = RISK_MEDIUM
        elif RISK_LOW in cats:
            overall = RISK_LOW
        elif RISK_DOC_INCOMPLETE in cats or missing_documents:
            overall = RISK_DOC_INCOMPLETE
        elif RISK_VERIFICATION_PENDING in cats or not official_verified_all:
            overall = RISK_VERIFICATION_PENDING
        else:
            overall = RISK_NO_MATERIAL_DISCREPANCY

        if not missing_documents and official_verified_all:
            confidence = "HIGH"
            conf_exp = "HIGH confidence: Complete baseline documents supplied and official portal verification confirmed."
        elif len(missing_documents) <= 3:
            confidence = "MODERATE"
            conf_exp = (
                f"MODERATE confidence: {len(missing_documents)} supporting record(s) missing; "
                f"official portal verification={'Confirmed' if official_verified_all else 'Pending'}."
            )
        else:
            confidence = "LOW"
            conf_exp = (
                f"LOW confidence: {len(missing_documents)} core supporting records are missing ({', '.join(missing_documents[:3])}...) "
                f"and official government verification has not been completed. Reflects incomplete evidence, NOT fraud certainty."
            )

        breakdown = [
            {
                "factor_key": fk,
                "label": (DEFAULT_RISK_WEIGHTS.get(fk) or {}).get("label", fk),
                "score_group": factor_groups[fk],
                "occurrences": factor_counts[fk],
                "unit_weight": eff_weights.get(fk, 5.0),
                "points_applied": round(factor_points[fk], 2),
            }
            for fk in factor_counts
        ]
        breakdown.sort(key=lambda x: (x["score_group"], -x["points_applied"]))

        return {
            "risk_score": discrepancy_score,
            "discrepancy_risk_score": discrepancy_score,
            "documentation_gap_score": gap_score,
            "overall_risk_category": overall,
            "confidence_level": confidence,
            "confidence_explanation": conf_exp,
            "factor_breakdown": breakdown,
            "scoring_methodology": {
                **SCORING_METHODOLOGY_DOC,
                "formula": (
                    "Two separate reproducible indices (each capped at 100): "
                    "(1) Discrepancy Risk Score = sum of confirmed cross-document/authenticity factor weights "
                    "(first occurrence = 1.0x weight, repeat = +0.25x up to 1.5x cap); "
                    "(2) Documentation & Verification Gap Score = sum of missing-document & pending-verification weights. "
                    "Missing records NEVER inflate Discrepancy Risk Score or trigger CRITICAL RISK."
                ),
                "discrepancy_risk_score": discrepancy_score,
                "documentation_gap_score": gap_score,
                "effective_weights": eff_weights,
            },
        }
