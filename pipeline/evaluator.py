"""
3-Way Onboarding Risk Evaluator for BEA Digital Identity & KYC.

Combines:
1. ID Card + KYC Document Forensics (40%): MRZ, 18-digit NIN, stamps, signatures, anomalies
2. Biometric & Age-Adaptive Verification (40%): Liveness + embedding + periocular/VLM
3. Live Minimum Identity Truth Q&A & Expression Stability (20%)

Outputs: ACCEPTED | NEEDS_MANUAL_REVIEW | REJECTED
"""
from datetime import datetime
import json
import os


CRITICAL_ANOMALIES = {
    "invalid_mrz_checksum",
    "front_mrz_dob_mismatch",
    "front_mrz_name_mismatch",
    "invalid_18_digit_nin_format",
}


def evaluate_bea_onboarding(
    user_id: str,
    id_card_data: dict,
    kyc_profile: dict,
    biometric_result: dict,
    truth_grade: dict,
    expr_summary: dict | None = None,
    reports_dir: str = "reports",
) -> dict:
    """Compute weighted risk score and 3-way onboarding verdict."""
    # 1. Document & ID Forensics Score (0..1)
    doc_score = 0.0
    if id_card_data.get("card_looks_authentic"):
        doc_score += 0.25
    if id_card_data.get("nin_validation", {}).get("format_valid"):
        doc_score += 0.15
    if id_card_data.get("mrz_valid") is True:
        doc_score += 0.20
    elif id_card_data.get("mrz_valid") is None:
        doc_score += 0.10  # Neutral when no MRZ on document type

    if kyc_profile.get("declared_name_match"):
        doc_score += 0.20
    flags = kyc_profile.get("document_flags", [])
    if "stamp_present" in flags or "seal_present" in flags:
        doc_score += 0.10
    if "signature_visible" in flags or "structure_match" in flags:
        doc_score += 0.10
    doc_score = min(1.0, doc_score)

    # 2. Biometric Score (0..1)
    bio_status = biometric_result.get("verified_status", "MISMATCH")
    liveness_ok = bool(biometric_result.get("liveness_passed"))
    if not liveness_ok or bio_status in {"SPOOF_REJECTED", "MISMATCH", "ID_PORTRAIT_MISSING"}:
        bio_score = 0.0
    elif bio_status == "MATCH":
        sim = float(biometric_result.get("cosine_similarity", 0.8))
        bio_score = min(1.0, max(0.75, sim))
    elif bio_status in {"GRAY_ZONE_AGE_GAP", "GRAY_ZONE"}:
        vlm_conf = float((biometric_result.get("vlm_forensics") or {}).get("confidence", 0.5))
        bio_score = 0.55 + 0.20 * vlm_conf
    else:
        bio_score = 0.0

    # 3. Live Minimum Identity Truth & Expression Score (0..1)
    truth_score = float(truth_grade.get("truth_score", 0.5))
    stress_ratio = 0.0
    min_presence = 1.0
    if expr_summary:
        turns_vals = [t for t in expr_summary.values() if isinstance(t, dict)]
        if turns_vals:
            stress_ratio = sum(float(t.get("stress_ratio", 0.0)) for t in turns_vals) / len(turns_vals)
            pres_vals = [
                float(t["face_presence_ratio"])
                for t in turns_vals
                if t.get("face_presence_ratio") is not None and t.get("total_frames", 1) > 0
            ]
            if pres_vals:
                min_presence = min(pres_vals)
    # Fair nervousness guardrail: cap raw stress penalty when factual answers strongly agree
    effective_stress = min(stress_ratio, 0.25) if truth_score >= 0.75 else stress_ratio
    expr_score = max(0.0, 1.0 - effective_stress * 2.0)
    qa_combined = (truth_score * 0.75) + (expr_score * 0.25)

    final_weighted = (doc_score * 0.40) + (bio_score * 0.40) + (qa_combined * 0.20)
    confidence_score = int(round(final_weighted * 100))

    doc_anomalies = list(id_card_data.get("anomalies", [])) + list(kyc_profile.get("anomalies", []))
    has_critical_doc_anomaly = any(a in CRITICAL_ANOMALIES or "screen_reprint" in a for a in doc_anomalies)
    red_flags = list(truth_grade.get("red_flags", []))
    behavioral_review_flag = bool(truth_score < 0.75 and (stress_ratio >= 0.50 or min_presence < 0.60))

    # Hard security gates & 3-way verdict
    if not liveness_ok or bio_status in {"SPOOF_REJECTED", "MISMATCH"}:
        verdict = "REJECTED"
    elif has_critical_doc_anomaly:
        verdict = "REJECTED"
    elif bio_status in {"GRAY_ZONE_AGE_GAP", "GRAY_ZONE"}:
        # Age-gap borderline cases go to review if truthful, or rejected if contradictory
        verdict = "REJECTED" if truth_score < 0.45 else "NEEDS_MANUAL_REVIEW"
    elif behavioral_review_flag:
        verdict = "NEEDS_MANUAL_REVIEW"
    elif confidence_score >= 75 and not doc_anomalies and truth_score >= 0.65:
        verdict = "ACCEPTED"
    elif confidence_score >= 50:
        verdict = "NEEDS_MANUAL_REVIEW"
    else:
        verdict = "REJECTED"

    report = {
        "user_id": user_id,
        "generated_at": datetime.now().isoformat(),
        "verdict": verdict,
        "confidence_score": confidence_score,
        "score_breakdown": {
            "document_score": round(doc_score, 3),
            "biometric_score": round(bio_score, 3),
            "truth_qa_score": round(qa_combined, 3),
            "final_weighted": round(final_weighted, 3),
        },
        "biometric_summary": {
            "verified_status": bio_status,
            "mode": biometric_result.get("mode"),
            "liveness_passed": liveness_ok,
            "liveness_score": biometric_result.get("liveness_score"),
            "cosine_distance": biometric_result.get("cosine_distance"),
            "periocular_cosine_distance": biometric_result.get("periocular_cosine_distance"),
            "age_metadata": biometric_result.get("age_metadata"),
            "vlm_forensics": biometric_result.get("vlm_forensics"),
        },
        "document_validity": {
            "card_looks_authentic": id_card_data.get("card_looks_authentic"),
            "nin_format_valid": id_card_data.get("nin_validation", {}).get("format_valid"),
            "mrz_valid": id_card_data.get("mrz_valid"),
            "kyc_name_match": kyc_profile.get("declared_name_match"),
            "document_flags": flags,
            "anomalies": doc_anomalies,
        },
        "identity_qa_assessment": {
            "truth_score": truth_score,
            "assessment": truth_grade.get("assessment"),
            "overall_stress_level": truth_grade.get("overall_stress_level", "LOW" if stress_ratio < 0.25 else "MODERATE" if stress_ratio < 0.50 else "HIGH"),
            "coherence_summary": truth_grade.get("coherence_summary"),
            "per_question_analysis": truth_grade.get("per_question_analysis", []),
            "behavioral_notes": truth_grade.get("behavioral_notes", []),
            "recommended_action": truth_grade.get("recommended_action"),
            "red_flags": red_flags,
        },
        "expression_summary": expr_summary or {},
    }

    os.makedirs(reports_dir, exist_ok=True)
    out_path = os.path.join(reports_dir, f"{user_id}_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report
