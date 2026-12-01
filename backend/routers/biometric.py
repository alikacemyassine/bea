"""Server-side biometric challenge & verification for zero-trust payment authorization."""
from datetime import datetime, timedelta, timezone
import random
import secrets
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from backend.database import get_conn
from backend.deps import decode_base64_bgr, get_current_user
from backend.security import compute_tx_hash, issue_tx_auth_token
from pipeline.face_biometrics import verify_against_enrolled_embedding
from pipeline.template_vault import has_enrolled_template, load_embedding

router = APIRouter(prefix="/api/v1/biometric", tags=["biometric"])


class ChallengeRequest(BaseModel):
    recipient_id: str
    amount_dzd: float = Field(..., gt=0)
    tx_type: str = "qr_pay"


class VerifyChallengeRequest(BaseModel):
    challenge_id: str
    nonce: str
    frames_b64: list[str] = Field(..., min_length=1)


@router.post("/challenge")
def create_biometric_challenge(req: ChallengeRequest, user: dict = Depends(get_current_user)):
    from backend.routers.auth import ensure_demo_template_enrolled

    user_id = user["user_id"]
    ensure_demo_template_enrolled(user_id)
    if not has_enrolled_template(user_id):
        raise HTTPException(status_code=400, detail="Complete biometric onboarding before authorizing transactions")

    challenge_id = f"chg_{uuid.uuid4().hex[:12]}"
    nonce = secrets.token_hex(16)
    tx_hash = compute_tx_hash(user_id, req.recipient_id, req.amount_dzd, req.tx_type)
    cue = random.choice(["blink", "slight_head_turn", "look_center"])
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=90)).isoformat()

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO biometric_challenges (challenge_id, user_id, nonce, tx_hash, active_cue, expires_at, used)
               VALUES (?, ?, ?, ?, ?, ?, 0)""",
            (challenge_id, user_id, nonce, tx_hash, cue, expires_at),
        )

    return {
        "challenge_id": challenge_id,
        "nonce": nonce,
        "tx_hash": tx_hash,
        "active_cue": cue,
        "expires_at": expires_at,
    }


@router.post("/verify")
def verify_biometric_challenge(req: VerifyChallengeRequest, user: dict = Depends(get_current_user)):
    user_id = user["user_id"]
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM biometric_challenges WHERE challenge_id = ? AND user_id = ?",
            (req.challenge_id, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Challenge not found")
        chg = dict(row)
        if chg["used"]:
            raise HTTPException(status_code=400, detail="Challenge already used")
        if chg["nonce"] != req.nonce:
            raise HTTPException(status_code=400, detail="Nonce mismatch")
        if datetime.fromisoformat(chg["expires_at"]) < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="Challenge expired")

    frames = [decode_base64_bgr(b) for b in req.frames_b64]
    enrolled_vec, record = load_embedding(user_id)
    res = verify_against_enrolled_embedding(
        enrolled_embedding=enrolled_vec,
        live_frames=frames,
        model_name=record.get("model_name", "ArcFace"),
        anti_spoofing=True,
    )

    if not res["verified"]:
        raise HTTPException(status_code=401, detail=res)

    with get_conn() as conn:
        conn.execute("UPDATE biometric_challenges SET used = 1 WHERE challenge_id = ?", (req.challenge_id,))

    tx_auth_token = issue_tx_auth_token(user_id, req.challenge_id, chg["tx_hash"], ttl_seconds=90)
    return {
        "verified": True,
        "tx_auth_token": tx_auth_token,
        "biometric_score": res["cosine_similarity"],
        "liveness_score": res["liveness_score"],
    }
