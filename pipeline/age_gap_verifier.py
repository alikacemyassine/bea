"""
Age-Adaptive Face Verification Router.

Reads Date of Birth and ID Card Issue Date from Deep OCR:
- Similar Age (adult at issue & card_age < 7 yrs): uses dedicated ML face
  embeddings (`ArcFace` + `Facenet512`) for fast, deterministic matching.
- Younger-at-Issue (<18) or Large Age Gap (>= 7 yrs): pairs embeddings +
  periocular similarity with an OpenRouter Vision LLM forensic comparison,
  routing uncertain cases to Live Identity Q&A step-up / Manual Review.
"""
import base64
from datetime import date, datetime
import os
import tempfile
import cv2
import numpy as np
from pipeline.config_loader import get_nvidia_client, get_openrouter_client, parse_json_response
from pipeline.face_biometrics import (
    extract_and_border_id_portrait,
    verify_similar_age,
)


def _parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(str(val).strip()[:10], fmt).date()
        except ValueError:
            continue
    return None


def compute_age_metadata(dob_str: str | None, issue_date_str: str | None, today: date | None = None) -> dict:
    """Compute card age, age when photo/card was issued, and age-gap regime."""
    today = today or date.today()
    dob = _parse_iso_date(dob_str)
    issue = _parse_iso_date(issue_date_str)

    current_age = round((today - dob).days / 365.25, 2) if dob else None
    card_age = round((today - issue).days / 365.25, 2) if issue else None
    age_at_issue = round((issue - dob).days / 365.25, 2) if (dob and issue) else None

    if card_age is None or age_at_issue is None:
        regime = "UNKNOWN_AGE_DATES"
    elif age_at_issue < 18.0 and card_age >= 3.0:
        regime = "YOUTH_TO_ADULT"
    elif card_age >= 7.0:
        regime = "AGED_ADULT"
    else:
        regime = "SIMILAR_AGE"

    return {
        "date_of_birth": dob.isoformat() if dob else None,
        "issue_date": issue.isoformat() if issue else None,
        "current_age_years": current_age,
        "card_age_years": card_age,
        "age_at_issue_years": age_at_issue,
        "regime": regime,
    }


def _encode_bgr_b64(img_bgr: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", img_bgr)
    if not ok:
        raise ValueError("Failed to encode image as PNG")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def vision_llm_age_gap_compare(
    id_portrait_path: str,
    live_selfie_bgr: np.ndarray | str,
    age_meta: dict,
) -> dict:
    """
    Use OpenRouter Vision LLM (with NVIDIA fallback) as a secondary forensic
    evaluator when the ID card photo was taken at a much younger age.
    """
    with open(id_portrait_path, "rb") as f:
        id_b64 = base64.b64encode(f.read()).decode("ascii")

    if isinstance(live_selfie_bgr, str):
        with open(live_selfie_bgr, "rb") as f:
            selfie_b64 = base64.b64encode(f.read()).decode("ascii")
    else:
        selfie_b64 = _encode_bgr_b64(live_selfie_bgr)

    prompt = f"""You are a forensic facial comparison specialist supporting BEA Bank KYC verification.
Image 1 is the portrait extracted from the applicant's ID card.
Image 2 is a live selfie captured today.

AGE METADATA FROM ID CARD:
- Estimated age when ID was issued: {age_meta.get('age_at_issue_years')} years
- Estimated card age: {age_meta.get('card_age_years')} years
- Regime: {age_meta.get('regime')}

Compare age-invariant structural traits (eye spacing/inter-canthal ratio, eye shape, brow ridge,
nasal bridge root, upper-cheek bone structure, philtrum/ear proportions) while accounting for normal
aging (jaw growth from youth to adult, weight change, facial hair, glasses, skin texture).

Return ONLY JSON (no markdown):
{{
  "same_person_likely": true or false,
  "confidence": 0.0 to 1.0,
  "invariant_features": ["list matching structural facial features"],
  "differences_explained_by_aging": ["list differences consistent with aging"],
  "red_flags": ["list non-aging structural contradictions if any"],
  "reasoning": "2-sentence concise explanation"
}}"""

    or_client = get_openrouter_client()
    if or_client:
        try:
            resp = or_client.chat.completions.create(
                model=os.getenv("OPENROUTER_VISION_MODEL", "google/gemini-2.5-flash"),
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{id_b64}"}},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{selfie_b64}"}},
                    ],
                }],
                max_tokens=700,
                temperature=0.0,
            )
            parsed = parse_json_response(resp.choices[0].message.content or "", default={})
            if parsed and "same_person_likely" in parsed:
                parsed["provider"] = "openrouter_vlm"
                return parsed
        except Exception as exc:
            print(f"  [age_gap_vlm] OpenRouter failed: {exc}")

    nv_client = get_nvidia_client()
    if nv_client:
        try:
            # Side-by-side stitched image for single-image endpoint compatibility
            img1 = cv2.imread(id_portrait_path)
            img2 = cv2.imread(live_selfie_bgr) if isinstance(live_selfie_bgr, str) else live_selfie_bgr
            if img1 is not None and img2 is not None:
                h = 256
                r1 = cv2.resize(img1, (max(1, int(img1.shape[1] * h / img1.shape[0])), h))
                r2 = cv2.resize(img2, (max(1, int(img2.shape[1] * h / img2.shape[0])), h))
                stitched = np.hstack([r1, r2])
                stitched_b64 = _encode_bgr_b64(stitched)
                resp = nv_client.chat.completions.create(
                    model="meta/llama-3.2-90b-vision-instruct",
                    messages=[{
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Left=ID Portrait, Right=Live Selfie.\n" + prompt},
                            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{stitched_b64}"}},
                        ],
                    }],
                    max_tokens=700,
                    temperature=0.0,
                )
                parsed = parse_json_response(resp.choices[0].message.content or "", default={})
                if parsed and "same_person_likely" in parsed:
                    parsed["provider"] = "nvidia_vlm"
                    return parsed
        except Exception as exc:
            print(f"  [age_gap_vlm] NVIDIA failed: {exc}")

    return {
        "same_person_likely": None,
        "confidence": 0.0,
        "invariant_features": [],
        "differences_explained_by_aging": [],
        "red_flags": ["vlm_unavailable"],
        "reasoning": "Vision LLM unavailable — rely on biometric embeddings and manual review.",
        "provider": "unavailable",
    }


def verify_id_vs_selfie_age_adaptive(
    user_id: str,
    card_front_path: str,
    selfie_frames: list,
    dob_str: str | None,
    issue_date_str: str | None,
    output_dir: str = "data/id_cards",
    anti_spoofing: bool = True,
) -> dict:
    """
    End-to-end ID-portrait bordering + age-adaptive biometric verification.
    """
    age_meta = compute_age_metadata(dob_str, issue_date_str)
    portrait_info = extract_and_border_id_portrait(card_front_path, output_dir, user_id)
    if not portrait_info["found"]:
        return {
            "verified_status": "ID_PORTRAIT_MISSING",
            "liveness_passed": False,
            "age_metadata": age_meta,
            "portrait_info": portrait_info,
            "error": portrait_info.get("error"),
        }

    portrait_path = portrait_info["portrait_path"]
    ml_res = verify_similar_age(
        id_portrait_input=portrait_path,
        selfie_frames=selfie_frames,
        anti_spoofing=anti_spoofing,
    )

    if ml_res.get("status") in {"SPOOF_REJECTED", "NO_FACE_DETECTED", "ID_FACE_MISSING"}:
        return {
            "verified_status": ml_res["status"],
            "mode": "blocked_by_liveness_or_detection",
            "liveness_passed": ml_res.get("liveness_passed", False),
            "liveness_score": ml_res.get("liveness_score", 0.0),
            "age_metadata": age_meta,
            "portrait_info": portrait_info,
            "error": ml_res.get("error"),
        }

    regime = age_meta["regime"]
    dist = ml_res["cosine_distance"]
    peri_dist = ml_res["periocular_cosine_distance"]

    # Branch A: Similar Age -> ML face recognition is authoritative
    if regime == "SIMILAR_AGE" and ml_res["status"] in {"MATCH", "MISMATCH"}:
        return {
            "verified_status": ml_res["status"],
            "mode": "ml_similar_age",
            "model_name": ml_res.get("model", "ArcFace"),
            "liveness_passed": True,
            "liveness_score": ml_res["liveness_score"],
            "cosine_distance": dist,
            "cosine_similarity": ml_res["cosine_similarity"],
            "periocular_cosine_distance": peri_dist,
            "co_verifier": ml_res.get("co_verifier"),
            "age_metadata": age_meta,
            "portrait_info": portrait_info,
            "adult_embedding": ml_res.get("adult_embedding"),
            "vlm_forensics": None,
        }

    # Branch B: Younger-at-issue / >=7 yr gap / gray zone -> Vision LLM + Periocular + ML
    best_selfie_input = selfie_frames[0]
    vlm_eval = vision_llm_age_gap_compare(portrait_path, best_selfie_input, age_meta)
    vlm_match = vlm_eval.get("same_person_likely") is True
    vlm_conf = float(vlm_eval.get("confidence", 0.0))

    # Security guardrail: VLM alone cannot override completely unrelated biometrics
    if ml_res["status"] == "MATCH" and (vlm_match or vlm_eval.get("provider") == "unavailable"):
        final_status = "MATCH"
    elif (vlm_match and vlm_conf >= 0.65) and (dist <= 0.78 or peri_dist <= 0.72):
        final_status = "GRAY_ZONE_AGE_GAP"
    elif ml_res["status"] == "GRAY_ZONE":
        final_status = "GRAY_ZONE_AGE_GAP"
    else:
        final_status = "MISMATCH"

    return {
        "verified_status": final_status,
        "mode": "age_gap_vlm_hybrid",
        "model_name": ml_res.get("model", "ArcFace"),
        "liveness_passed": True,
        "liveness_score": ml_res["liveness_score"],
        "cosine_distance": dist,
        "cosine_similarity": ml_res["cosine_similarity"],
        "periocular_cosine_distance": peri_dist,
        "co_verifier": ml_res.get("co_verifier"),
        "age_metadata": age_meta,
        "portrait_info": portrait_info,
        "adult_embedding": ml_res.get("adult_embedding"),
        "vlm_forensics": vlm_eval,
    }
