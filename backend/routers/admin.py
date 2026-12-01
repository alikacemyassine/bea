"""
Enterprise Admin Compliance Portal Router:
- Admin RBAC authentication (`role="admin"` JWT)
- KPI & risk portfolio statistics
- Full customer directory search + filter + deep dossier investigation
- Per-document OCR fields, raw OCR text, forensic flags, and path-confined page image streaming
- Per-user biometric payment & transfer ledger
- Account lifecycle controls (ACTIVATE, STOP_LOCK, UNLOCK, FREEZE_CARD, UNFREEZE_CARD, REJECT) + immutable audit trail
"""
import hmac
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.database import get_conn, list_kyc_documents, log_admin_action
from backend.deps import get_current_admin
from backend.security import issue_admin_token

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = (PROJECT_ROOT / "data").resolve()


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class UserStatusActionRequest(BaseModel):
    action: Literal["ACTIVATE", "STOP_LOCK", "UNLOCK", "FREEZE_CARD", "UNFREEZE_CARD", "REJECT"]
    reason: str = Field(default="Compliance officer action", min_length=2, max_length=500)


class AdminDecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    notes: str = Field(default="")


def _safe_json(raw: str | None, default=None):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _assert_inside_data(candidate: Path) -> Path:
    resolved = candidate.resolve()
    try:
        resolved.relative_to(DATA_ROOT)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Access denied outside data root") from exc
    if not resolved.exists() or not resolved.is_file():
        raise HTTPException(status_code=404, detail="Image asset not found")
    return resolved


def _media_type_for(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    return "image/png"


def _resolve_user_media_path(user_id: str, kind: str, id_data: dict | None, bio_data: dict | None) -> Path | None:
    id_dir = DATA_ROOT / "id_cards"
    candidates: list[str] = []
    if kind == "id_front":
        if id_data and id_data.get("front_path"):
            candidates.append(str(id_data["front_path"]))
        candidates.append(str(id_dir / f"{user_id}_front.png"))
    elif kind == "id_back":
        if id_data and id_data.get("back_path"):
            candidates.append(str(id_data["back_path"]))
        candidates.append(str(id_dir / f"{user_id}_back.png"))
    elif kind == "id_portrait":
        portrait_info = (bio_data.get("portrait_info") or {}) if bio_data else {}
        if portrait_info.get("portrait_path"):
            candidates.append(str(portrait_info["portrait_path"]))
        if bio_data and bio_data.get("id_portrait_path"):
            candidates.append(str(bio_data["id_portrait_path"]))
        if bio_data and bio_data.get("portrait_path"):
            candidates.append(str(bio_data["portrait_path"]))
        candidates.extend([
            str(id_dir / f"{user_id}_id_portrait.png"),
            str(id_dir / f"{user_id}_portrait.png"),
            str(id_dir / f"{user_id}_portrait.jpg"),
            str(id_dir / f"{user_id}_id_face.png"),
            str(id_dir / f"{user_id}_front.png"),
        ])
    elif kind == "id_bordered":
        portrait_info = (bio_data.get("portrait_info") or {}) if bio_data else {}
        if portrait_info.get("bordered_card_path"):
            candidates.append(str(portrait_info["bordered_card_path"]))
        candidates.append(str(id_dir / f"{user_id}_front_bordered.png"))
    elif kind == "selfie":
        if bio_data and bio_data.get("selfie_path"):
            candidates.append(str(bio_data["selfie_path"]))
        candidates.extend([
            str(id_dir / f"{user_id}_selfie.png"),
            str(id_dir / f"{user_id}_selfie.jpg"),
        ])

    for raw in candidates:
        p = Path(raw)
        if not p.is_absolute():
            p = (PROJECT_ROOT / raw).resolve()
        try:
            p.relative_to(DATA_ROOT)
        except ValueError:
            continue
        if p.exists() and p.is_file():
            return p
    return None


def _enrich_documents_for_admin(user_id: str, docs: list[dict]) -> list[dict]:
    enriched = []
    for d in docs:
        paths = d.get("image_paths") or []
        doc_id = d["doc_id"]
        item = dict(d)
        item["page_urls"] = [f"/api/v1/admin/users/{user_id}/documents/{doc_id}/page/{idx}" for idx in range(len(paths))]
        item.pop("image_paths", None)
        enriched.append(item)
    return enriched


def _format_tx_row(row, viewer_user_id: str) -> dict:
    r = dict(row)
    receipt = _safe_json(r.pop("receipt_json", None), None)
    sender_id = str(r.get("sender_id") or "")
    recipient_id = str(r.get("recipient_id") or "")
    sender_name = r.pop("sender_name", None)
    recipient_name = r.pop("recipient_name", None)
    is_debit = sender_id == viewer_user_id
    auth_method = str(r.get("auth_method") or "")
    auth_low = auth_method.lower()
    note = receipt.get("note") if isinstance(receipt, dict) else None
    return {
        "tx_id": r["tx_id"],
        "user_id": viewer_user_id,
        "sender_id": sender_id,
        "recipient_id": recipient_id,
        "tx_type": r["tx_type"],
        "direction": "DEBIT" if is_debit else "CREDIT",
        "counterparty": (recipient_name or recipient_id) if is_debit else (sender_name or sender_id),
        "amount_dzd": float(r.get("amount_dzd") or 0.0),
        "currency": "DZD",
        "note": note,
        "auth_method": auth_method,
        "biometric_verified": 1 if ("face" in auth_low or "bio" in auth_low) else 0,
        "otp_verified": 1 if "otp" in auth_low else 0,
        "status": "COMPLETED",
        "created_at": r["created_at"],
        "receipt": receipt,
    }


@router.post("/login")
def admin_login(req: AdminLoginRequest):
    expected_user = os.getenv("ADMIN_USERNAME", "admin")
    expected_pass = os.getenv("ADMIN_PASSWORD", "bea-admin-2026")
    user_ok = hmac.compare_digest(req.username.strip().encode("utf-8"), expected_user.encode("utf-8"))
    pass_ok = hmac.compare_digest(req.password.encode("utf-8"), expected_pass.encode("utf-8"))
    if not (user_ok and pass_ok):
        raise HTTPException(status_code=401, detail="Invalid compliance officer credentials")
    admin_id = f"officer_{expected_user}"
    return {
        "admin_id": admin_id,
        "username": expected_user,
        "role": "admin",
        "session_token": issue_admin_token(admin_id),
    }


@router.get("/stats")
def get_admin_stats(admin: dict = Depends(get_current_admin)):
    with get_conn() as conn:
        user_rows = conn.execute(
            """SELECT u.user_id, u.digital_id_status, u.is_locked, u.card_frozen,
                      COALESCE(w.balance_dzd, 0) AS balance_dzd, o.report_json, o.verdict
               FROM users u
               LEFT JOIN wallets w ON u.user_id = w.user_id
               LEFT JOIN onboarding_records o ON u.user_id = o.user_id"""
        ).fetchall()
        tx_row = conn.execute(
            """SELECT COUNT(*) AS cnt, COALESCE(SUM(amount_dzd), 0) AS vol
               FROM transactions
               WHERE created_at >= datetime('now', '-1 day')"""
        ).fetchone()
        docs_row = conn.execute("SELECT COUNT(*) AS cnt FROM kyc_documents").fetchone()
        audits_row = conn.execute("SELECT COUNT(*) AS cnt FROM admin_audit_logs").fetchone()

    total_users = len(user_rows)
    active_count = sum(1 for r in user_rows if r["digital_id_status"] == "ACTIVE" and not r["is_locked"])
    manual_review_count = sum(1 for r in user_rows if r["digital_id_status"] == "MANUAL_REVIEW")
    pending_count = sum(1 for r in user_rows if r["digital_id_status"] == "PENDING")
    rejected_count = sum(1 for r in user_rows if r["digital_id_status"] == "REJECTED")
    locked_count = sum(1 for r in user_rows if r["is_locked"])
    frozen_count = sum(1 for r in user_rows if r["card_frozen"])
    total_balance_dzd = round(sum(float(r["balance_dzd"] or 0.0) for r in user_rows), 2)

    conf_scores: list[int] = []
    for r in user_rows:
        rep = _safe_json(r["report_json"], {})
        if isinstance(rep, dict) and rep.get("confidence_score") is not None:
            conf_scores.append(int(rep["confidence_score"]))

    avg_confidence = round(sum(conf_scores) / len(conf_scores), 1) if conf_scores else 0.0
    return {
        "admin_id": admin["admin_id"],
        "total_users": total_users,
        "active_count": active_count,
        "manual_review_count": manual_review_count,
        "pending_count": pending_count,
        "rejected_count": rejected_count,
        "locked_count": locked_count,
        "frozen_count": frozen_count,
        "total_balance_dzd": total_balance_dzd,
        "avg_confidence_score": avg_confidence,
        "tx_count_24h": int(tx_row["cnt"] if tx_row else 0),
        "tx_volume_24h_dzd": round(float(tx_row["vol"] if tx_row else 0.0), 2),
        "documents_count": int(docs_row["cnt"] if docs_row else 0),
        "audit_logs_count": int(audits_row["cnt"] if audits_row else 0),
    }


@router.get("/users")
def list_admin_users(
    q: str = Query(default=""),
    status: str = Query(default="ALL"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin: dict = Depends(get_current_admin),
):
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT u.user_id, u.full_name, u.phone, u.digital_id_status, u.device_id,
                      u.is_locked, u.card_frozen, u.daily_limit_dzd, u.preferred_lang, u.created_at,
                      COALESCE(w.balance_dzd, 0) AS balance_dzd,
                      o.verdict, o.id_card_json, o.biometric_json, o.report_json, o.interview_analysis_json,
                      o.updated_at AS onboarding_updated_at,
                      (SELECT COUNT(*) FROM kyc_documents d WHERE d.user_id = u.user_id) AS documents_count,
                      (SELECT COUNT(*) FROM transactions t WHERE t.sender_id = u.user_id OR t.recipient_id = u.user_id) AS tx_count
               FROM users u
               LEFT JOIN wallets w ON u.user_id = w.user_id
               LEFT JOIN onboarding_records o ON u.user_id = o.user_id
               ORDER BY u.created_at DESC"""
        ).fetchall()

    q_low = q.strip().lower()
    st_up = status.strip().upper()
    filtered = []
    for r in rows:
        id_data = _safe_json(r["id_card_json"], {}) or {}
        bio_data = _safe_json(r["biometric_json"], {}) or {}
        rep_data = _safe_json(r["report_json"], {}) or {}
        int_data = _safe_json(r["interview_analysis_json"], {}) or {}
        nin = str(id_data.get("nin") or "")

        if st_up != "ALL":
            if st_up == "LOCKED" and not r["is_locked"]:
                continue
            elif st_up == "FROZEN" and not r["card_frozen"]:
                continue
            elif st_up not in {"LOCKED", "FROZEN"} and r["digital_id_status"] != st_up:
                continue

        if q_low:
            haystack = " ".join([
                str(r["user_id"] or ""),
                str(r["full_name"] or ""),
                str(r["phone"] or ""),
                nin,
            ]).lower()
            if q_low not in haystack:
                continue

        filtered.append({
            "user_id": r["user_id"],
            "full_name": r["full_name"],
            "phone": r["phone"],
            "nin": nin or None,
            "digital_id_status": r["digital_id_status"],
            "verdict": r["verdict"],
            "is_locked": bool(r["is_locked"]),
            "card_frozen": bool(r["card_frozen"]),
            "device_id": r["device_id"],
            "daily_limit_dzd": float(r["daily_limit_dzd"] or 0.0),
            "balance_dzd": float(r["balance_dzd"] or 0.0),
            "preferred_lang": r["preferred_lang"] or "fr",
            "confidence_score": rep_data.get("confidence_score"),
            "face_match_status": bio_data.get("verified_status"),
            "cosine_similarity": bio_data.get("cosine_similarity"),
            "stress_level": int_data.get("overall_stress_level"),
            "documents_count": int(r["documents_count"] or 0),
            "tx_count": int(r["tx_count"] or 0),
            "created_at": r["created_at"],
            "onboarding_updated_at": r["onboarding_updated_at"],
        })

    total = len(filtered)
    return {
        "total": total,
        "count": len(filtered[offset : offset + limit]),
        "items": filtered[offset : offset + limit],
    }


@router.get("/users/{user_id}")
def get_admin_user_detail(user_id: str, admin: dict = Depends(get_current_admin)):
    with get_conn() as conn:
        user_row = conn.execute(
            """SELECT user_id, full_name, phone, digital_id_status, device_id,
                      is_locked, card_frozen, daily_limit_dzd, preferred_lang, created_at
               FROM users WHERE user_id = ?""",
            (user_id,),
        ).fetchone()
        if not user_row:
            raise HTTPException(status_code=404, detail="User not found")
        wallet_row = conn.execute("SELECT balance_dzd, updated_at FROM wallets WHERE user_id = ?", (user_id,)).fetchone()
        onb_row = conn.execute("SELECT * FROM onboarding_records WHERE user_id = ?", (user_id,)).fetchone()
        tx_rows = conn.execute(
            """SELECT t.*, su.full_name AS sender_name, ru.full_name AS recipient_name
               FROM transactions t
               LEFT JOIN users su ON t.sender_id = su.user_id
               LEFT JOIN users ru ON t.recipient_id = ru.user_id
               WHERE t.sender_id = ? OR t.recipient_id = ?
               ORDER BY t.created_at DESC LIMIT 30""",
            (user_id, user_id),
        ).fetchall()
        audit_rows = conn.execute(
            "SELECT * FROM admin_audit_logs WHERE target_user_id = ? ORDER BY created_at DESC LIMIT 30",
            (user_id,),
        ).fetchall()

    id_data = _safe_json(onb_row["id_card_json"], None) if onb_row else None
    bio_data = _safe_json(onb_row["biometric_json"], None) if onb_row else None
    kyc_profile = _safe_json(onb_row["kyc_profile_json"], None) if onb_row else None
    questions = _safe_json(onb_row["questions_json"], []) if onb_row else []
    report = _safe_json(onb_row["report_json"], None) if onb_row else None
    interview_analysis = _safe_json(onb_row["interview_analysis_json"], None) if onb_row else None

    docs = _enrich_documents_for_admin(user_id, list_kyc_documents(user_id))

    media_urls = {}
    for kind in ("id_front", "id_back", "id_portrait", "id_bordered", "selfie"):
        p = _resolve_user_media_path(user_id, kind, id_data, bio_data)
        media_urls[f"{kind}_url"] = f"/api/v1/admin/users/{user_id}/media/{kind}" if p else None

    tx_items = [_format_tx_row(t, user_id) for t in tx_rows]

    audits = []
    for a in audit_rows:
        ad = dict(a)
        ad["previous_state"] = _safe_json(ad.pop("previous_state_json", None), None)
        ad["new_state"] = _safe_json(ad.pop("new_state_json", None), None)
        audits.append(ad)

    user_dict = dict(user_row)
    user_dict["is_locked"] = bool(user_dict.get("is_locked"))
    user_dict["card_frozen"] = bool(user_dict.get("card_frozen"))

    return {
        "user": user_dict,
        "wallet": dict(wallet_row) if wallet_row else {"balance_dzd": 0.0, "updated_at": None},
        "onboarding": {
            "verdict": onb_row["verdict"] if onb_row else None,
            "updated_at": onb_row["updated_at"] if onb_row else None,
            "id_card": id_data,
            "biometric": bio_data,
            "kyc_profile": kyc_profile,
            "questions": questions,
            "report": report,
            "interview_analysis": interview_analysis,
        },
        "media_urls": media_urls,
        "documents": docs,
        "recent_transactions": tx_items,
        "audit_logs": audits,
    }


@router.get("/users/{user_id}/documents")
def list_admin_user_documents(user_id: str, admin: dict = Depends(get_current_admin)):
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if not exists:
        raise HTTPException(status_code=404, detail="User not found")
    docs = _enrich_documents_for_admin(user_id, list_kyc_documents(user_id))
    return {"user_id": user_id, "count": len(docs), "documents": docs}


@router.get("/users/{user_id}/documents/{doc_id}/page/{page_idx}")
def get_admin_document_page_image(
    user_id: str,
    doc_id: str,
    page_idx: int,
    admin: dict = Depends(get_current_admin),
):
    if page_idx < 0:
        raise HTTPException(status_code=400, detail="Invalid page index")
    docs = list_kyc_documents(user_id)
    target = next((d for d in docs if d["doc_id"] == doc_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Document not found")
    paths = target.get("image_paths") or []
    if page_idx >= len(paths):
        raise HTTPException(status_code=404, detail="Document page index out of range")
    raw_path = Path(paths[page_idx])
    if not raw_path.is_absolute():
        raw_path = PROJECT_ROOT / raw_path
    resolved = _assert_inside_data(raw_path)
    return FileResponse(str(resolved), media_type=_media_type_for(resolved), filename=resolved.name)


@router.get("/users/{user_id}/media/{kind}")
def get_admin_user_media_image(
    user_id: str,
    kind: Literal["id_front", "id_back", "id_portrait", "id_bordered", "selfie"],
    admin: dict = Depends(get_current_admin),
):
    with get_conn() as conn:
        onb = conn.execute(
            "SELECT id_card_json, biometric_json FROM onboarding_records WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    id_data = _safe_json(onb["id_card_json"], None) if onb else None
    bio_data = _safe_json(onb["biometric_json"], None) if onb else None
    p = _resolve_user_media_path(user_id, kind, id_data, bio_data)
    if not p:
        raise HTTPException(status_code=404, detail=f"Media '{kind}' not found for user")
    resolved = _assert_inside_data(p)
    return FileResponse(str(resolved), media_type=_media_type_for(resolved), filename=resolved.name)


@router.get("/users/{user_id}/transactions")
def list_admin_user_transactions(
    user_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin: dict = Depends(get_current_admin),
):
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="User not found")
        total_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM transactions WHERE sender_id = ? OR recipient_id = ?",
            (user_id, user_id),
        ).fetchone()
        rows = conn.execute(
            """SELECT t.*, su.full_name AS sender_name, ru.full_name AS recipient_name
               FROM transactions t
               LEFT JOIN users su ON t.sender_id = su.user_id
               LEFT JOIN users ru ON t.recipient_id = ru.user_id
               WHERE t.sender_id = ? OR t.recipient_id = ?
               ORDER BY t.created_at DESC LIMIT ? OFFSET ?""",
            (user_id, user_id, limit, offset),
        ).fetchall()

    items = [_format_tx_row(r, user_id) for r in rows]
    return {
        "user_id": user_id,
        "total": int(total_row["cnt"] if total_row else 0),
        "count": len(items),
        "items": items,
    }


@router.post("/users/{user_id}/status")
def update_user_account_status(
    user_id: str,
    req: UserStatusActionRequest,
    admin: dict = Depends(get_current_admin),
):
    with get_conn() as conn:
        user_row = conn.execute(
            "SELECT user_id, digital_id_status, is_locked, card_frozen, device_id FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not user_row:
            raise HTTPException(status_code=404, detail="User not found")
        onb_row = conn.execute("SELECT verdict FROM onboarding_records WHERE user_id = ?", (user_id,)).fetchone()

        prev_state = {
            "digital_id_status": user_row["digital_id_status"],
            "is_locked": bool(user_row["is_locked"]),
            "card_frozen": bool(user_row["card_frozen"]),
            "device_id": user_row["device_id"],
            "verdict": onb_row["verdict"] if onb_row else None,
        }

        new_status = prev_state["digital_id_status"]
        new_locked = prev_state["is_locked"]
        new_frozen = prev_state["card_frozen"]
        new_device = prev_state["device_id"]
        new_verdict = prev_state["verdict"]

        if req.action == "ACTIVATE":
            new_status = "ACTIVE"
            new_locked = False
            new_frozen = False
            if new_device == "REVOKED" or not new_device:
                new_device = "mobile-dev-1"
            if onb_row:
                new_verdict = "ACCEPTED"
        elif req.action == "STOP_LOCK":
            new_locked = True
            new_frozen = True
            new_device = "REVOKED"
        elif req.action == "UNLOCK":
            new_locked = False
            if new_device == "REVOKED" or not new_device:
                new_device = "mobile-dev-1"
        elif req.action == "FREEZE_CARD":
            new_frozen = True
        elif req.action == "UNFREEZE_CARD":
            new_frozen = False
        elif req.action == "REJECT":
            new_status = "REJECTED"
            new_locked = True
            new_frozen = True
            new_device = "REVOKED"
            if onb_row:
                new_verdict = "REJECTED"

        conn.execute(
            """UPDATE users
               SET digital_id_status = ?, is_locked = ?, card_frozen = ?, device_id = ?
               WHERE user_id = ?""",
            (new_status, 1 if new_locked else 0, 1 if new_frozen else 0, new_device, user_id),
        )
        if onb_row and new_verdict != prev_state["verdict"]:
            conn.execute(
                "UPDATE onboarding_records SET verdict = ?, updated_at = ? WHERE user_id = ?",
                (new_verdict, datetime.now().isoformat(), user_id),
            )

    new_state = {
        "digital_id_status": new_status,
        "is_locked": new_locked,
        "card_frozen": new_frozen,
        "device_id": new_device,
        "verdict": new_verdict,
    }
    log_id = log_admin_action(
        admin_id=admin["admin_id"],
        target_user_id=user_id,
        action=req.action,
        previous_state=prev_state,
        new_state=new_state,
        reason=req.reason.strip(),
    )
    return {
        "status": "updated",
        "log_id": log_id,
        "action": req.action,
        "user_id": user_id,
        "previous_state": prev_state,
        "new_state": new_state,
    }


@router.get("/audit-logs")
def get_admin_audit_logs(
    user_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    admin: dict = Depends(get_current_admin),
):
    with get_conn() as conn:
        if user_id:
            rows = conn.execute(
                """SELECT a.*, u.full_name, u.phone
                   FROM admin_audit_logs a
                   LEFT JOIN users u ON a.target_user_id = u.user_id
                   WHERE a.target_user_id = ?
                   ORDER BY a.created_at DESC LIMIT ?""",
                (user_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT a.*, u.full_name, u.phone
                   FROM admin_audit_logs a
                   LEFT JOIN users u ON a.target_user_id = u.user_id
                   ORDER BY a.created_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()

    items = []
    for r in rows:
        ad = dict(r)
        ad["previous_state"] = _safe_json(ad.pop("previous_state_json", None), None)
        ad["new_state"] = _safe_json(ad.pop("new_state_json", None), None)
        items.append(ad)
    return {"count": len(items), "items": items}


@router.get("/review")
def list_review_queue(
    verdict: str = Query(default="NEEDS_MANUAL_REVIEW"),
    admin: dict = Depends(get_current_admin),
):
    with get_conn() as conn:
        if verdict == "ALL":
            rows = conn.execute(
                """SELECT o.user_id, o.verdict, o.updated_at, u.full_name, u.phone, u.digital_id_status,
                          o.report_json, o.biometric_json
                   FROM onboarding_records o JOIN users u ON o.user_id = u.user_id
                   ORDER BY o.updated_at DESC"""
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT o.user_id, o.verdict, o.updated_at, u.full_name, u.phone, u.digital_id_status,
                          o.report_json, o.biometric_json
                   FROM onboarding_records o JOIN users u ON o.user_id = u.user_id
                   WHERE o.verdict = ? ORDER BY o.updated_at DESC""",
                (verdict,),
            ).fetchall()

    items = []
    for r in rows:
        rep = _safe_json(r["report_json"], {}) or {}
        bio = _safe_json(r["biometric_json"], {}) or {}
        items.append({
            "user_id": r["user_id"],
            "full_name": r["full_name"],
            "phone": r["phone"],
            "digital_id_status": r["digital_id_status"],
            "verdict": r["verdict"],
            "confidence_score": rep.get("confidence_score"),
            "biometric_status": bio.get("verified_status"),
            "anomalies": rep.get("anomalies", []),
            "updated_at": r["updated_at"],
        })
    return {"count": len(items), "items": items}


@router.get("/review/{user_id}")
def get_review_case_detail(user_id: str, admin: dict = Depends(get_current_admin)):
    return get_admin_user_detail(user_id, admin)


@router.post("/review/{user_id}/decision")
def decide_review_case(
    user_id: str,
    req: AdminDecisionRequest,
    admin: dict = Depends(get_current_admin),
):
    action = "ACTIVATE" if req.decision == "APPROVE" else "REJECT"
    return update_user_account_status(
        user_id=user_id,
        req=UserStatusActionRequest(action=action, reason=req.notes.strip() or f"Manual review {req.decision}"),
        admin=admin,
    )
