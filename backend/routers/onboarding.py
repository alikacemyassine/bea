"""
Onboarding & Digital Identity Pipeline Router:
1. Film/upload ID Card Front & Back -> Quality Gate + Deep OCR + NIN/MRZ + Portrait Border
2. Live Selfie -> Liveness + Age-Adaptive Verification + Encrypted Vault Enrollment
3. KYC Supporting Docs -> Stamp/Signature Forensics + ChromaDB + Min Identity Questions
4. Live Truth Q&A -> Grade + 3-Way Risk Verdict (`ACCEPTED` / `NEEDS_MANUAL_REVIEW` / `REJECTED`)
"""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from backend.database import get_conn, upsert_kyc_document, upsert_onboarding
from backend.deps import decode_base64_bgr, get_current_user
from pipeline.age_gap_verifier import verify_id_vs_selfie_age_adaptive
from pipeline.evaluator import evaluate_bea_onboarding
from pipeline.expression import analyze_turn_expression_frames
from pipeline.extractor import extract_kyc_profile, extract_single_document_fields, visual_check_documents
from pipeline.id_card_video import IDCardQualityGate, extract_id_card_front_back
from pipeline.interview import grade_identity_answers, prepare_interview_audio_bundle, run_identity_interview
from pipeline.ocr import run_ocr
from pipeline.pdf_to_images import pdf_to_images
from pipeline.rag import get_customer_context, ingest_customer_dossier
from pipeline.survey_gen import generate_identity_questions
from pipeline.template_vault import save_embedding

router = APIRouter(prefix="/api/v1/onboarding", tags=["onboarding"])
PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DOC_CACHE_LOCKS: dict[str, threading.Lock] = {}
_DOC_CACHE_LOCKS_GUARD = threading.Lock()


def _get_doc_cache_lock(user_id: str) -> threading.Lock:
    with _DOC_CACHE_LOCKS_GUARD:
        lock = _DOC_CACHE_LOCKS.get(user_id)
        if lock is None:
            lock = threading.Lock()
            _DOC_CACHE_LOCKS[user_id] = lock
        return lock


def _read_doc_cache(user_id: str) -> dict:
    cache_path = PROJECT_ROOT / "data" / "kyc_docs" / user_id / "doc_cache.json"
    if not cache_path.exists():
        return {}
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_doc_cache(user_id: str, cache_data: dict) -> None:
    cache_path = PROJECT_ROOT / "data" / "kyc_docs" / user_id / "doc_cache.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache_data, ensure_ascii=False, indent=2), encoding="utf-8")


def _infer_slot_from_label(label: str, sample_key: str | None = None) -> str:
    if sample_key and sample_key.strip():
        return sample_key.strip()
    low = (label or "").lower()
    if "residence" in low:
        return "residence"
    if "naissance" in low or "s12" in low:
        return "birth_s12"
    if "sonelgaz" in low or "facture" in low or "domicile" in low:
        return "sonelgaz"
    if "travail" in low or "paie" in low or "payslip" in low:
        return "work_payslip"
    if "kyc" in low or "formulaire" in low:
        return "kyc_form"
    return Path(label).stem or "doc"


def _process_single_doc_bytes(
    user_id: str,
    doc_label: str,
    raw_bytes: bytes,
    is_pdf: bool,
    sample_key: str | None = None,
    slot_id: str | None = None,
) -> dict:
    """Convert one PDF/image -> run Deep OCR + visual forensics in parallel -> persist & cache by SHA-256."""
    resolved_slot = (slot_id or sample_key or Path(doc_label).stem or "doc").strip()
    doc_hash = hashlib.sha256(raw_bytes).hexdigest()
    lock = _get_doc_cache_lock(user_id)
    with lock:
        cached = _read_doc_cache(user_id).get(doc_hash)
        if cached and cached.get("image_paths") and all(Path(p).exists() for p in cached["image_paths"]):
            doc_type, extracted_fields = extract_single_document_fields(resolved_slot, cached.get("ocr_text", ""))
            anoms = cached.get("anomalies", [])
            authentic = not any("visual_anomaly_" in a or "screen_reprint" in a for a in anoms)
            upsert_kyc_document(
                user_id=user_id,
                slot_id=resolved_slot,
                doc_type=doc_type,
                file_name=doc_label,
                file_hash=doc_hash,
                pages_count=cached.get("pages_count", len(cached["image_paths"])),
                image_paths=cached["image_paths"],
                ocr_raw_text=cached.get("ocr_text", ""),
                extracted_fields=extracted_fields,
                document_flags=cached.get("document_flags", []),
                anomalies=anoms,
                authentic=authentic,
            )
            return {**cached, "doc_type": doc_type, "extracted_fields": extracted_fields, "cached": True}

    doc_dir = PROJECT_ROOT / "data" / "kyc_docs" / user_id / f"doc_{doc_hash[:12]}"
    doc_dir.mkdir(parents=True, exist_ok=True)
    image_paths: list[str] = []

    if is_pdf:
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(doc_label).name or "document.pdf")
        if not safe_name.lower().endswith(".pdf"):
            safe_name = f"{safe_name}.pdf"
        pdf_path = doc_dir / safe_name
        pdf_path.write_bytes(raw_bytes)
        docs = pdf_to_images([str(pdf_path)], user_id, str(doc_dir))
        for d in docs:
            image_paths.extend(d.get("pages", []))
    else:
        img_out = doc_dir / f"page_0_{doc_hash[:8]}.png"
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if decoded is not None:
            cv2.imwrite(str(img_out), decoded)
        else:
            img_out.write_bytes(raw_bytes)
        image_paths.append(str(img_out))

    if not image_paths:
        raise HTTPException(status_code=400, detail=f"Could not render pages from document {doc_label}")

    visual_profile: dict = {"document_flags": [], "anomalies": []}
    with ThreadPoolExecutor(max_workers=2) as pool:
        ocr_fut = pool.submit(run_ocr, image_paths)
        vis_fut = pool.submit(visual_check_documents, image_paths, visual_profile)
        ocr_text = ocr_fut.result()
        vis_fut.result()

    doc_type, extracted_fields = extract_single_document_fields(resolved_slot, ocr_text or "")
    doc_flags = visual_profile.get("document_flags", [])
    doc_anoms = visual_profile.get("anomalies", [])
    authentic = not any("visual_anomaly_" in a or "screen_reprint" in a for a in doc_anoms)

    upsert_kyc_document(
        user_id=user_id,
        slot_id=resolved_slot,
        doc_type=doc_type,
        file_name=doc_label,
        file_hash=doc_hash,
        pages_count=len(image_paths),
        image_paths=image_paths,
        ocr_raw_text=ocr_text or "",
        extracted_fields=extracted_fields,
        document_flags=doc_flags,
        anomalies=doc_anoms,
        authentic=authentic,
    )

    entry = {
        "file_hash": doc_hash,
        "label": doc_label,
        "slot_id": resolved_slot,
        "doc_type": doc_type,
        "sample_key": sample_key,
        "image_paths": image_paths,
        "ocr_text": ocr_text or "",
        "extracted_fields": extracted_fields,
        "document_flags": doc_flags,
        "anomalies": doc_anoms,
        "authentic": authentic,
        "pages_count": len(image_paths),
    }

    with lock:
        cache_data = _read_doc_cache(user_id)
        cache_data[doc_hash] = entry
        _write_doc_cache(user_id, cache_data)

    return {**entry, "cached": False}


class IdCardCaptureRequest(BaseModel):
    front_b64: str
    back_b64: str
    allow_full_frame: bool = True


class FaceMatchRequest(BaseModel):
    selfie_frames_b64: list[str] = Field(..., min_length=1)
    anti_spoofing: bool = True


class KycDocsRequest(BaseModel):
    pdf_paths: list[str] = Field(default_factory=list)
    doc_images_b64: list[str] = Field(default_factory=list)
    declared_address: str | None = None
    lang: str | None = None


class TruthCheckRequest(BaseModel):
    answers: list[str] = Field(..., min_length=1)
    turn_expressions: dict | None = None


class InterviewExpressionRequest(BaseModel):
    turn_id: str = Field(..., min_length=1, max_length=32)
    frames_b64: list[str] = Field(default_factory=list, max_length=16)


SAMPLE_IMAGE_ASSETS = {
    "id_front": ("demo_karim_cnibe_front.png", PROJECT_ROOT / "demo" / "synthetic_bea" / "demo_karim_cnibe_front.png"),
    "id_back": ("cnibe_close_back.png", PROJECT_ROOT / "demo" / "synthetic_bea" / "cnibe_close_back.png"),
    "selfie": ("demo_karim_selfie.png", PROJECT_ROOT / "demo" / "synthetic_bea" / "demo_karim_selfie.png"),
}

SAMPLE_PDF_DOCS = {
    "residence": PROJECT_ROOT / "demo" / "synthetic_bea" / "mockups" / "01_certificat_residence_apc.pdf",
    "birth_s12": PROJECT_ROOT / "demo" / "synthetic_bea" / "mockups" / "02_extrait_naissance_s12.pdf",
    "sonelgaz": PROJECT_ROOT / "demo" / "synthetic_bea" / "mockups" / "03_facture_sonelgaz_domicile.pdf",
    "work_payslip": PROJECT_ROOT / "demo" / "synthetic_bea" / "mockups" / "04_attestation_travail_fiche_paie.pdf",
    "kyc_form": PROJECT_ROOT / "demo" / "synthetic_bea" / "mockups" / "05_formulaire_kyc_bea.pdf",
}


@router.get("/sample-asset/{asset_key}")
def get_sample_onboarding_asset(asset_key: str):
    """Serve clean synthetic CNIBE/Selfie PNGs as data URLs for desktop testing without a webcam."""
    if asset_key not in SAMPLE_IMAGE_ASSETS:
        raise HTTPException(status_code=404, detail="Sample asset not found")
    filename, path = SAMPLE_IMAGE_ASSETS[asset_key]
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Missing sample fixture {filename}")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"asset_key": asset_key, "filename": filename, "data_url": f"data:image/png;base64,{b64}"}


def _ensure_onboarding_editable(user: dict) -> None:
    if user.get("digital_id_status") == "ACTIVE":
        raise HTTPException(
            status_code=409,
            detail="Your BEA Digital ID and national ID card are already confirmed and active.",
        )


@router.get("/status")
def get_onboarding_status(user: dict = Depends(get_current_user)):
    """Return persisted onboarding progress, next resume step, and verdict for the signed-in user."""
    is_active = user["digital_id_status"] == "ACTIVE"
    with get_conn() as conn:
        rec = conn.execute(
            "SELECT id_card_json, biometric_json, kyc_profile_json, questions_json, report_json, verdict, updated_at FROM onboarding_records WHERE user_id = ?",
            (user["user_id"],),
        ).fetchone()

    if not rec:
        return {
            "user_id": user["user_id"],
            "digital_id_status": user["digital_id_status"],
            "steps_completed": 4 if is_active else 0,
            "id_confirmed": is_active,
            "face_confirmed": is_active,
            "kyc_confirmed": is_active,
            "next_step": "home" if is_active else "id-scan",
            "id_summary": {"full_name": user["full_name"]} if is_active else None,
        }

    data = dict(rec)
    id_data = json.loads(data["id_card_json"]) if data.get("id_card_json") else None
    id_confirmed = is_active or bool(id_data)
    face_confirmed = is_active or bool(data.get("biometric_json"))
    kyc_confirmed = is_active or bool(data.get("kyc_profile_json"))
    completed = sum(bool(data.get(k)) for k in ("id_card_json", "biometric_json", "kyc_profile_json", "report_json"))

    if is_active:
        next_step = "home"
    elif not id_confirmed:
        next_step = "id-scan"
    elif not face_confirmed:
        next_step = "face-verify"
    elif not kyc_confirmed:
        next_step = "kyc-docs"
    else:
        next_step = "voice-interview"

    id_summary = (
        {
            "full_name": id_data.get("full_name_latin") or id_data.get("full_name_arabic") or user["full_name"],
            "nin": id_data.get("nin"),
            "date_of_birth": id_data.get("date_of_birth"),
            "mrz_valid": bool(id_data.get("mrz_valid")),
        }
        if id_data
        else ({"full_name": user["full_name"]} if is_active else None)
    )

    return {
        "user_id": user["user_id"],
        "digital_id_status": user["digital_id_status"],
        "steps_completed": max(completed, 4 if is_active else 0),
        "id_confirmed": id_confirmed,
        "face_confirmed": face_confirmed,
        "kyc_confirmed": kyc_confirmed,
        "next_step": next_step,
        "id_summary": id_summary,
        "verdict": data.get("verdict"),
        "questions": json.loads(data["questions_json"]) if data.get("questions_json") else [],
        "report": json.loads(data["report_json"]) if data.get("report_json") else None,
        "updated_at": data.get("updated_at"),
    }


@router.post("/id-card")
def submit_id_card_front_back(req: IdCardCaptureRequest, user: dict = Depends(get_current_user)):
    _ensure_onboarding_editable(user)
    user_id = user["user_id"]
    out_dir = PROJECT_ROOT / "data" / "id_cards"
    out_dir.mkdir(parents=True, exist_ok=True)

    gate = IDCardQualityGate()
    saved_paths = {}
    quality_reports = {}
    side_hashes = {}
    for side, b64 in (("front", req.front_b64), ("back", req.back_b64)):
        bgr = decode_base64_bgr(b64)
        q = gate.evaluate_frame(bgr, allow_full_frame=req.allow_full_frame)
        quality_reports[side] = {"passed": q["passed"], "messages": q["messages"], "metrics": q.get("metrics")}
        img_to_save = q["warped_card"] if q["warped_card"] is not None else bgr
        p = str(out_dir / f"{user_id}_{side}.png")
        cv2.imwrite(p, img_to_save)
        saved_paths[side] = p
        side_hashes[side] = hashlib.sha256(Path(p).read_bytes()).hexdigest()

    id_data = extract_id_card_front_back(saved_paths["front"], saved_paths["back"])
    id_data["quality"] = quality_reports
    id_data["front_path"] = saved_paths["front"]
    id_data["back_path"] = saved_paths["back"]

    upsert_onboarding(user_id, id_card_json=id_data)

    raw_ocr = id_data.get("ocr_raw_text") or ""
    if "--- PAGE BREAK ---" in raw_ocr:
        front_ocr, back_ocr = raw_ocr.split("--- PAGE BREAK ---", 1)
    else:
        front_ocr, back_ocr = raw_ocr, id_data.get("mrz_raw", "")

    nin_val = id_data.get("nin_validation") or {}
    id_anoms = [str(a) for a in (id_data.get("anomalies") or [])]
    front_fields = {
        "full_name_latin": id_data.get("full_name_latin"),
        "full_name_arabic": id_data.get("full_name_arabic"),
        "nin": id_data.get("nin"),
        "nin_format_valid": nin_val.get("format_valid"),
        "document_number": id_data.get("document_number"),
        "date_of_birth": id_data.get("date_of_birth"),
        "place_of_birth": id_data.get("place_of_birth"),
        "gender": id_data.get("gender"),
        "issue_date": id_data.get("issue_date"),
        "expiry_date": id_data.get("expiry_date"),
        "issuing_authority": id_data.get("issuing_authority"),
    }
    back_fields = {
        "mrz_lines": id_data.get("mrz_lines") or [],
        "mrz_valid": bool(id_data.get("mrz_valid")),
        "mrz_checks": id_data.get("mrz_checks") or {},
        "surname": id_data.get("surname"),
        "given_names": id_data.get("given_names"),
        "nationality": id_data.get("nationality") or "DZA",
    }
    upsert_kyc_document(
        user_id=user_id,
        slot_id="id_front",
        doc_type="CNIBE National ID (Front)",
        file_name=Path(saved_paths["front"]).name,
        file_hash=side_hashes["front"],
        pages_count=1,
        image_paths=[saved_paths["front"]],
        ocr_raw_text=front_ocr.strip(),
        extracted_fields={k: v for k, v in front_fields.items() if v is not None},
        document_flags=["nin_valid"] if nin_val.get("format_valid") else [],
        anomalies=[a for a in id_anoms if "mrz" not in a.lower()],
        authentic=bool(id_data.get("card_looks_authentic", True)),
    )
    upsert_kyc_document(
        user_id=user_id,
        slot_id="id_back",
        doc_type="CNIBE National ID (Back / MRZ)",
        file_name=Path(saved_paths["back"]).name,
        file_hash=side_hashes["back"],
        pages_count=1,
        image_paths=[saved_paths["back"]],
        ocr_raw_text=str(back_ocr or "").strip(),
        extracted_fields={k: v for k, v in back_fields.items() if v is not None},
        document_flags=["mrz_valid"] if id_data.get("mrz_valid") else [],
        anomalies=[a for a in id_anoms if "mrz" in a.lower()],
        authentic=bool(id_data.get("mrz_valid", True)) or bool(id_data.get("card_looks_authentic", True)),
    )

    return {
        "user_id": user_id,
        "card_looks_authentic": id_data["card_looks_authentic"],
        "extracted": {
            "full_name_latin": id_data.get("full_name_latin"),
            "full_name_arabic": id_data.get("full_name_arabic"),
            "nin": id_data.get("nin"),
            "nin_format_valid": id_data.get("nin_validation", {}).get("format_valid"),
            "date_of_birth": id_data.get("date_of_birth"),
            "issue_date": id_data.get("issue_date"),
            "expiry_date": id_data.get("expiry_date"),
            "mrz_valid": id_data.get("mrz_valid"),
            "anomalies": id_data.get("anomalies", []),
        },
        "quality": quality_reports,
    }


@router.post("/face-match")
def verify_selfie_and_enroll(req: FaceMatchRequest, user: dict = Depends(get_current_user)):
    _ensure_onboarding_editable(user)
    user_id = user["user_id"]
    with get_conn() as conn:
        rec = conn.execute("SELECT id_card_json FROM onboarding_records WHERE user_id = ?", (user_id,)).fetchone()
    if not rec or not rec["id_card_json"]:
        raise HTTPException(status_code=400, detail="Submit ID card front & back first")

    id_data = json.loads(rec["id_card_json"])
    frames = [decode_base64_bgr(b) for b in req.selfie_frames_b64]
    out_dir = str(PROJECT_ROOT / "data" / "id_cards")

    res = verify_id_vs_selfie_age_adaptive(
        user_id=user_id,
        card_front_path=id_data["front_path"],
        selfie_frames=frames,
        dob_str=id_data.get("date_of_birth"),
        issue_date_str=id_data.get("issue_date"),
        output_dir=out_dir,
        anti_spoofing=req.anti_spoofing,
    )

    adult_emb = res.pop("adult_embedding", None)
    if frames:
        selfie_out = Path(out_dir) / f"{user_id}_selfie.png"
        selfie_out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(selfie_out), frames[-1])
        res["selfie_path"] = str(selfie_out)
    if adult_emb is not None and res.get("verified_status") in {"MATCH", "GRAY_ZONE_AGE_GAP", "GRAY_ZONE"}:
        save_embedding(
            user_id=user_id,
            embedding=adult_emb,
            model_name=res.get("model_name", "ArcFace"),
            metadata={"age_regime": res.get("age_metadata", {}).get("regime")},
        )

    upsert_onboarding(user_id, biometric_json=res)
    return {"user_id": user_id, **res}


def _finalize_kyc_dossier_from_inputs(
    user: dict,
    id_data: dict,
    bio_data: dict,
    image_paths: list[str],
    ocr_text: str,
    declared_address: str | None,
    preferred_lang: str | None = None,
    cached_flags: list[str] | None = None,
    cached_anomalies: list[str] | None = None,
    run_visual_checks: bool = True,
) -> dict:
    """Run LLM profile extraction, question generation, ChromaDB RAG, and Kokoro TTS."""
    user_id = user["user_id"]
    kyc_profile = extract_kyc_profile(
        image_paths=image_paths,
        ocr_text=ocr_text,
        declared_name=user["full_name"],
        declared_dob=id_data.get("date_of_birth"),
        declared_address=declared_address,
    )
    if run_visual_checks and image_paths:
        visual_check_documents(image_paths, kyc_profile)
    else:
        flags = list(kyc_profile.get("document_flags", []))
        for f in cached_flags or []:
            if f not in flags:
                flags.append(f)
        kyc_profile["document_flags"] = flags

        anomalies = list(kyc_profile.get("anomalies", []))
        for a in cached_anomalies or []:
            if a not in anomalies:
                anomalies.append(a)
        kyc_profile["anomalies"] = anomalies

    lang = preferred_lang or user.get("preferred_lang", "en")
    questions = generate_identity_questions(id_data, kyc_profile, lang=lang)
    ingest_customer_dossier(user_id, id_data, kyc_profile, bio_data)

    audio_bundle = None
    if os.getenv("BEA_SKIP_TTS_CACHE", "0") != "1":
        try:
            audio_bundle = prepare_interview_audio_bundle(
                user_id=user_id,
                full_name=id_data.get("full_name_latin") or user["full_name"],
                questions=questions,
                audio_dir=PROJECT_ROOT / "data" / "tts_cache",
                lang=lang,
            )
        except Exception:
            audio_bundle = None

    upsert_onboarding(user_id, kyc_profile_json=kyc_profile, questions_json=questions)
    return {
        "user_id": user_id,
        "kyc_profile": kyc_profile,
        "minimum_identity_questions": questions,
        "audio_clips": {
            "intro_url": "/api/v1/onboarding/interview-audio/intro.mp3" if audio_bundle else None,
            "questions": [
                {"id": q["id"], "url": f"/api/v1/onboarding/interview-audio/q{i + 1}.mp3"}
                for i, q in enumerate(audio_bundle.get("questions", []))
            ] if audio_bundle else [],
            "acks": [
                {"turn": a["turn"], "text": a["text"], "url": f"/api/v1/onboarding/interview-audio/ack_{a['turn']}.mp3"}
                for a in audio_bundle.get("acks", [])
            ] if audio_bundle else [],
        },
    }


def _require_id_and_bio(user_id: str) -> tuple[dict, dict]:
    with get_conn() as conn:
        rec = conn.execute(
            "SELECT id_card_json, biometric_json FROM onboarding_records WHERE user_id = ?", (user_id,)
        ).fetchone()
    if not rec or not rec["id_card_json"] or not rec["biometric_json"]:
        raise HTTPException(status_code=400, detail="Complete ID card & face verification first")
    return json.loads(rec["id_card_json"]), json.loads(rec["biometric_json"])


def _process_kyc_dossier(
    user: dict,
    pdf_paths: list[str],
    doc_images_b64: list[str],
    declared_address: str | None,
    preferred_lang: str | None = None,
) -> dict:
    """Shared KYC ingestion, OCR, ChromaDB indexing, question generation, and Kokoro audio prep."""
    user_id = user["user_id"]
    id_data, bio_data = _require_id_and_bio(user_id)

    img_dir = PROJECT_ROOT / "data" / "kyc_docs" / user_id
    img_dir.mkdir(parents=True, exist_ok=True)
    image_paths: list[str] = []
    if pdf_paths:
        docs = pdf_to_images(pdf_paths, user_id, str(img_dir))
        for d in docs:
            image_paths.extend(d["pages"])
    for idx, b64 in enumerate(doc_images_b64):
        bgr = decode_base64_bgr(b64)
        p = str(img_dir / f"kyc_upload_{idx}.png")
        cv2.imwrite(p, bgr)
        image_paths.append(p)

    ocr_text = run_ocr(image_paths) if image_paths else ""
    return _finalize_kyc_dossier_from_inputs(
        user=user,
        id_data=id_data,
        bio_data=bio_data,
        image_paths=image_paths,
        ocr_text=ocr_text,
        declared_address=declared_address,
        preferred_lang=preferred_lang,
        run_visual_checks=True,
    )


def _assemble_and_process_kyc_upload(
    user: dict,
    pending_docs: list[dict],
    cached_hashes: list[str],
    declared_address: str | None,
    preferred_lang: str | None,
) -> dict:
    """Reuse pre-processed per-slot OCR + visual results and only process uncached docs concurrently."""
    user_id = user["user_id"]
    id_data, bio_data = _require_id_and_bio(user_id)

    lock = _get_doc_cache_lock(user_id)
    with lock:
        cache_snapshot = _read_doc_cache(user_id)

    entries: list[dict] = []
    seen_hashes: set[str] = set()
    for h in cached_hashes:
        cached = cache_snapshot.get(h)
        if cached and cached.get("image_paths") and all(Path(p).exists() for p in cached["image_paths"]):
            if h not in seen_hashes:
                entries.append(cached)
                seen_hashes.add(h)

    if pending_docs:
        def _run_item(item: dict) -> dict:
            resolved_slot = _infer_slot_from_label(item["label"], item.get("sample_key"))
            return _process_single_doc_bytes(
                user_id=user_id,
                doc_label=item["label"],
                raw_bytes=item["raw"],
                is_pdf=item["is_pdf"],
                sample_key=item.get("sample_key"),
                slot_id=resolved_slot,
            )

        if len(pending_docs) == 1:
            computed = [_run_item(pending_docs[0])]
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(pending_docs))) as pool:
                computed = list(pool.map(_run_item, pending_docs))
        for ent in computed:
            h = ent.get("file_hash")
            if not h or h not in seen_hashes:
                entries.append(ent)
                if h:
                    seen_hashes.add(h)

    if not entries:
        raise HTTPException(status_code=400, detail="Attach at least one KYC document or sample PDF")

    all_images: list[str] = []
    ocr_chunks: list[str] = []
    merged_flags: list[str] = []
    merged_anomalies: list[str] = []
    for ent in entries:
        all_images.extend(ent.get("image_paths", []))
        if ent.get("ocr_text"):
            ocr_chunks.append(ent["ocr_text"])
        for f in ent.get("document_flags", []):
            if f not in merged_flags:
                merged_flags.append(f)
        for a in ent.get("anomalies", []):
            if a not in merged_anomalies:
                merged_anomalies.append(a)

    return _finalize_kyc_dossier_from_inputs(
        user=user,
        id_data=id_data,
        bio_data=bio_data,
        image_paths=all_images,
        ocr_text="\n\n--- PAGE BREAK ---\n\n".join(ocr_chunks),
        declared_address=declared_address,
        preferred_lang=preferred_lang,
        cached_flags=merged_flags,
        cached_anomalies=merged_anomalies,
        run_visual_checks=False,
    )


@router.post("/kyc-dossier")
def submit_kyc_documents(req: KycDocsRequest, user: dict = Depends(get_current_user)):
    return _process_kyc_dossier(
        user=user,
        pdf_paths=req.pdf_paths,
        doc_images_b64=req.doc_images_b64,
        declared_address=req.declared_address,
        preferred_lang=req.lang,
    )


@router.post("/kyc-doc/process")
async def process_single_kyc_document(
    slot_id: str = Form(default="doc"),
    sample_key: str = Form(default=""),
    file: UploadFile | None = File(default=None),
    user: dict = Depends(get_current_user),
):
    """Immediately run PDF->PNG + Deep OCR + visual forensics when one KYC file is added."""
    _ensure_onboarding_editable(user)
    raw: bytes = b""
    doc_label = slot_id
    is_pdf = False

    if file is not None:
        raw = await file.read()
        doc_label = file.filename or slot_id
        is_pdf = (Path(doc_label).suffix.lower() == ".pdf") or raw[:4] == b"%PDF"
    elif sample_key.strip():
        sample_pdf = SAMPLE_PDF_DOCS.get(sample_key.strip())
        if not sample_pdf or not sample_pdf.exists():
            raise HTTPException(status_code=404, detail=f"Sample PDF '{sample_key}' not found")
        raw = sample_pdf.read_bytes()
        doc_label = sample_pdf.name
        is_pdf = True

    if not raw:
        raise HTTPException(status_code=400, detail="Provide a PDF/image file or sample_key")

    entry = await run_in_threadpool(
        _process_single_doc_bytes,
        user_id=user["user_id"],
        doc_label=doc_label,
        raw_bytes=raw,
        is_pdf=is_pdf,
        sample_key=sample_key.strip() or None,
        slot_id=slot_id,
    )
    return {
        "slot_id": slot_id,
        "doc_type": entry.get("doc_type"),
        "extracted_fields": entry.get("extracted_fields", {}),
        "file_hash": entry["file_hash"],
        "status": "ready",
        "cached": bool(entry.get("cached")),
        "pages_count": entry["pages_count"],
        "ocr_chars": len(entry.get("ocr_text", "")),
        "document_flags": entry.get("document_flags", []),
        "anomalies_count": len(entry.get("anomalies", [])),
    }


@router.post("/kyc-dossier/upload")
async def upload_kyc_documents_multipart(
    files: list[UploadFile] = File(default=[]),
    sample_keys: str = Form(default=""),
    cached_hashes: str = Form(default=""),
    declared_address: str = Form(default=""),
    lang: str = Form(default="fr"),
    user: dict = Depends(get_current_user),
):
    """Assemble KYC profile from pre-processed slot hashes + any remaining PDFs/samples."""
    _ensure_onboarding_editable(user)
    pending_docs: list[dict] = []
    for idx, f in enumerate(files):
        raw = await f.read()
        if not raw:
            continue
        doc_label = f.filename or f"doc_{idx}.pdf"
        is_pdf = (Path(doc_label).suffix.lower() == ".pdf") or raw[:4] == b"%PDF"
        pending_docs.append({"label": doc_label, "raw": raw, "is_pdf": is_pdf, "sample_key": None})

    for key in [k.strip() for k in sample_keys.split(",") if k.strip()]:
        sample_pdf = SAMPLE_PDF_DOCS.get(key)
        if sample_pdf and sample_pdf.exists():
            pending_docs.append({
                "label": sample_pdf.name,
                "raw": sample_pdf.read_bytes(),
                "is_pdf": True,
                "sample_key": key,
            })

    hashes = [h.strip() for h in cached_hashes.split(",") if h.strip()]
    if not pending_docs and not hashes:
        raise HTTPException(status_code=400, detail="Attach at least one KYC document or sample PDF")

    return await run_in_threadpool(
        _assemble_and_process_kyc_upload,
        user=user,
        pending_docs=pending_docs,
        cached_hashes=hashes,
        declared_address=declared_address or None,
        preferred_lang=lang,
    )


@router.get("/interview-audio/{clip_name}")
def get_interview_audio_clip(clip_name: str, user: dict = Depends(get_current_user)):
    if not re.fullmatch(r"(intro|q[1-3]|ack_[1-3])\.mp3", clip_name):
        raise HTTPException(status_code=400, detail="Invalid interview audio clip name")
    clip_path = PROJECT_ROOT / "data" / "tts_cache" / user["user_id"] / clip_name
    if not clip_path.exists():
        raise HTTPException(status_code=404, detail="Audio clip not generated yet")
    return FileResponse(str(clip_path), media_type="audio/mpeg", filename=clip_name)


@router.post("/interview-expression")
async def analyze_interview_turn_expression(req: InterviewExpressionRequest, user: dict = Depends(get_current_user)):
    """Analyze sampled webcam frames from one voice-interview answer turn via facial expression/stress detector."""
    _ensure_onboarding_editable(user)
    user_id = user["user_id"]
    turn_id = re.sub(r"[^A-Za-z0-9_-]+", "", req.turn_id.strip()) or "t1"
    frames = [decode_base64_bgr(b) for b in req.frames_b64[:15] if b and b.strip()]

    summary = await run_in_threadpool(analyze_turn_expression_frames, frames)

    with get_conn() as conn:
        rec = conn.execute("SELECT interview_analysis_json FROM onboarding_records WHERE user_id = ?", (user_id,)).fetchone()
    prev_analysis = {}
    if rec and rec["interview_analysis_json"]:
        try:
            prev_analysis = json.loads(rec["interview_analysis_json"])
        except Exception:
            prev_analysis = {}
    turns_expr = prev_analysis.get("turn_expressions") if isinstance(prev_analysis, dict) else {}
    if not isinstance(turns_expr, dict):
        turns_expr = {}
    turns_expr[turn_id] = summary
    prev_analysis["turn_expressions"] = turns_expr
    upsert_onboarding(user_id, interview_analysis_json=prev_analysis)

    return {"turn_id": turn_id, **summary}


@router.post("/truth-check")
def submit_identity_truth_answers(req: TruthCheckRequest, user: dict = Depends(get_current_user)):
    _ensure_onboarding_editable(user)
    user_id = user["user_id"]
    with get_conn() as conn:
        rec = conn.execute("SELECT * FROM onboarding_records WHERE user_id = ?", (user_id,)).fetchone()
    if not rec or not rec["questions_json"]:
        raise HTTPException(status_code=400, detail="Submit KYC dossier to generate questions first")

    id_data = json.loads(rec["id_card_json"])
    bio_data = json.loads(rec["biometric_json"])
    kyc_profile = json.loads(rec["kyc_profile_json"])
    questions = json.loads(rec["questions_json"])

    saved_analysis = {}
    if rec["interview_analysis_json"]:
        try:
            saved_analysis = json.loads(rec["interview_analysis_json"])
        except Exception:
            saved_analysis = {}
    turn_expressions = dict(saved_analysis.get("turn_expressions") or {})
    if isinstance(req.turn_expressions, dict):
        for tid, val in req.turn_expressions.items():
            if isinstance(val, dict):
                turn_expressions[str(tid)] = val

    rag_ctx = get_customer_context(user_id)
    transcript = run_identity_interview(
        user_id=user_id,
        questions=questions,
        rag_context=rag_ctx,
        canned_answers=req.answers,
    )
    truth_grade = (
        grade_identity_answers(rag_ctx, questions, transcript, turn_expressions)
        if turn_expressions
        else grade_identity_answers(rag_ctx, questions, transcript)
    )

    qa_pairs = [
        {"id": q.get("id", f"iq{i+1}"), "category": q.get("category", "identity"), "question": q.get("text", ""), "answer": a}
        for i, (q, a) in enumerate(zip(questions, req.answers))
    ]
    ingest_customer_dossier(user_id, id_data, kyc_profile, bio_data, identity_qa=qa_pairs)

    report = evaluate_bea_onboarding(
        user_id=user_id,
        id_card_data=id_data,
        kyc_profile=kyc_profile,
        biometric_result=bio_data,
        truth_grade=truth_grade,
        expr_summary=turn_expressions or None,
        reports_dir=str(PROJECT_ROOT / "reports"),
    )

    interview_analysis_record = {
        **truth_grade,
        "turns": transcript.get("turns", []),
        "turn_expressions": turn_expressions,
    }

    verdict = report["verdict"]
    new_status = "ACTIVE" if verdict == "ACCEPTED" else "MANUAL_REVIEW" if verdict == "NEEDS_MANUAL_REVIEW" else "REJECTED"
    with get_conn() as conn:
        conn.execute("UPDATE users SET digital_id_status = ? WHERE user_id = ?", (new_status, user_id))

    upsert_onboarding(
        user_id,
        report_json=report,
        verdict=verdict,
        interview_analysis_json=interview_analysis_record,
    )
    return {
        "digital_id_status": new_status,
        "report": report,
        "interview_analysis": interview_analysis_record,
    }
