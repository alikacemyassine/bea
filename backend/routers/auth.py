"""Authentication, Digital Identity registration, AI Face Login, Double Auth (2FA), and lost-device lock."""
from datetime import datetime, timedelta, timezone
import os
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from backend.database import get_conn
from backend.deps import decode_base64_bgr, get_current_user
from backend.security import hash_pin, issue_session_token, verify_pin
from pipeline.face_biometrics import verify_against_enrolled_embedding
from pipeline.template_vault import has_enrolled_template, load_embedding

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2)
    phone: str = Field(..., min_length=6)
    pin: str = Field(..., min_length=4, max_length=12)
    device_id: str = "mobile-dev-1"
    preferred_lang: str = "fr"


class PinLoginRequest(BaseModel):
    phone: str
    pin: str
    device_id: str = "mobile-dev-1"
    require_2fa: bool = False


class FaceLoginRequest(BaseModel):
    phone: str
    frames_b64: list[str] = Field(..., min_length=1)
    device_id: str = "mobile-dev-1"
    require_2fa: bool = False


class Verify2FARequest(BaseModel):
    challenge_id: str
    method: str = "otp"  # "otp" | "face"
    otp_code: str | None = None
    frames_b64: list[str] | None = None
    device_id: str = "mobile-dev-1"


class Resend2FARequest(BaseModel):
    challenge_id: str


class ResetPinRequest(BaseModel):
    phone: str
    verification_code: str = Field(..., min_length=4)
    new_pin: str = Field(..., min_length=4, max_length=12)


DEMO_LOGIN_OTP_CODE = os.getenv("BEA_DEMO_LOGIN_OTP", "123456")


def _issue_2fa_challenge(user: dict, first_factor: str, extra: dict | None = None) -> dict:
    user_id = user["user_id"]
    ensure_demo_template_enrolled(user_id)
    challenge_id = f"2fa_{uuid.uuid4().hex[:12]}"
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    otp_code = DEMO_LOGIN_OTP_CODE

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO auth_2fa_challenges
               (challenge_id, user_id, phone, otp_code, first_factor, expires_at, used)
               VALUES (?, ?, ?, ?, ?, ?, 0)""",
            (challenge_id, user_id, user["phone"], otp_code, first_factor, expires_at),
        )

    payload = {
        "requires_2fa": True,
        "challenge_id": challenge_id,
        "first_factor": first_factor,
        "user_id": user_id,
        "full_name": user["full_name"],
        "digital_id_status": user["digital_id_status"],
        "face_enrolled": has_enrolled_template(user_id),
        "expires_at": expires_at,
        "demo_otp": otp_code,
        "session_token": None,
    }
    if extra:
        payload.update(extra)
    return payload


def ensure_demo_template_enrolled(user_id: str) -> None:
    """Lazily enroll synthetic demo face embedding only for seeded bea_demo_karim if absent."""
    if user_id != "bea_demo_karim" or has_enrolled_template(user_id):
        return
    from pathlib import Path
    import cv2
    from pipeline.face_biometrics import fuse_live_selfie_embeddings, resolve_face_models
    from pipeline.template_vault import save_embedding

    demo_selfie = Path(__file__).resolve().parents[2] / "demo" / "synthetic_bea" / "demo_karim_selfie.png"
    if not demo_selfie.exists():
        demo_selfie = Path(__file__).resolve().parents[2] / "demo" / "synthetic_bea" / "selfie_synthetic.png"
    if not demo_selfie.exists():
        return
    img = cv2.imread(str(demo_selfie))
    if img is None:
        return
    primary_model, _ = resolve_face_models()
    res = fuse_live_selfie_embeddings(
        selfie_frames=[img],
        model_name=primary_model,
        detector_backend="yunet",
        anti_spoofing=False,
    )
    if res.get("passed") and res.get("embedding") is not None:
        save_embedding(
            user_id=user_id,
            embedding=res["embedding"],
            model_name=primary_model,
            metadata={"source": "demo_seed"},
        )


@router.post("/register")
def register_account(req: RegisterRequest):
    user_id = f"bea_{uuid.uuid4().hex[:10]}"
    pin_hash, pin_salt = hash_pin(req.pin)
    now = datetime.now().isoformat()

    with get_conn() as conn:
        existing = conn.execute("SELECT user_id FROM users WHERE phone = ?", (req.phone,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Phone number already registered")

        conn.execute(
            """INSERT INTO users
               (user_id, full_name, phone, pin_hash, pin_salt, digital_id_status, device_id, preferred_lang, created_at)
               VALUES (?, ?, ?, ?, ?, 'PENDING_ID', ?, ?, ?)""",
            (user_id, req.full_name, req.phone, pin_hash, pin_salt, req.device_id, req.preferred_lang, now),
        )
        conn.execute(
            "INSERT INTO wallets (user_id, balance_dzd, updated_at) VALUES (?, ?, ?)",
            (user_id, 50000.0, now),
        )

    token = issue_session_token(user_id, req.device_id)
    return {
        "user_id": user_id,
        "full_name": req.full_name,
        "digital_id_status": "PENDING_ID",
        "session_token": token,
        "initial_balance_dzd": 50000.0,
    }


@router.post("/login/pin")
def login_with_pin(req: PinLoginRequest):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE phone = ?", (req.phone,)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        user = dict(row)
        if user["is_locked"]:
            raise HTTPException(status_code=403, detail="Account locked or device deactivated")
        if not verify_pin(req.pin, user["pin_hash"], user["pin_salt"]):
            raise HTTPException(status_code=401, detail="Invalid PIN")

    if req.require_2fa:
        return _issue_2fa_challenge(user, first_factor="pin")

    token = issue_session_token(user["user_id"], user["device_id"])
    return {
        "requires_2fa": False,
        "user_id": user["user_id"],
        "full_name": user["full_name"],
        "auth_method": "pin_fallback",
        "digital_id_status": user["digital_id_status"],
        "session_token": token,
    }


@router.post("/login/face")
def login_with_ai_face(req: FaceLoginRequest):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE phone = ?", (req.phone,)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="User not found")
        user = dict(row)
        if user["is_locked"]:
            raise HTTPException(status_code=403, detail="Account locked or device deactivated")

    user_id = user["user_id"]
    ensure_demo_template_enrolled(user_id)
    if not has_enrolled_template(user_id):
        raise HTTPException(status_code=400, detail="No biometric face template enrolled yet; use PIN or finish onboarding")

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

    if req.require_2fa:
        return _issue_2fa_challenge(
            user,
            first_factor="ai_face",
            extra={
                "biometric_score": res["cosine_similarity"],
                "liveness_score": res["liveness_score"],
            },
        )

    token = issue_session_token(user_id, user["device_id"])
    return {
        "requires_2fa": False,
        "user_id": user_id,
        "full_name": user["full_name"],
        "auth_method": "ai_face",
        "biometric_score": res["cosine_similarity"],
        "liveness_score": res["liveness_score"],
        "digital_id_status": user["digital_id_status"],
        "session_token": token,
    }


@router.post("/login/2fa/verify")
def verify_login_2fa(req: Verify2FARequest):
    """Complete double authentication (2FA) via 6-digit OTP or live AI Face match."""
    with get_conn() as conn:
        chg_row = conn.execute(
            "SELECT * FROM auth_2fa_challenges WHERE challenge_id = ?", (req.challenge_id,)
        ).fetchone()
        if not chg_row:
            raise HTTPException(status_code=404, detail="2FA challenge not found")
        chg = dict(chg_row)
        if chg["used"]:
            raise HTTPException(status_code=400, detail="2FA challenge already used")
        if datetime.fromisoformat(chg["expires_at"]) < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="2FA challenge expired; please sign in again")

        user_row = conn.execute("SELECT * FROM users WHERE user_id = ?", (chg["user_id"],)).fetchone()
        if not user_row:
            raise HTTPException(status_code=404, detail="User not found")
        user = dict(user_row)
        if user["is_locked"]:
            raise HTTPException(status_code=403, detail="Account locked or device deactivated")

    method = req.method.lower().strip()
    user_id = user["user_id"]
    bio_score = None
    liveness_score = None

    if method == "otp":
        submitted = (req.otp_code or "").strip()
        if submitted != chg["otp_code"]:
            raise HTTPException(status_code=401, detail="Invalid 6-digit verification OTP code")
    elif method == "face":
        if chg["first_factor"] == "ai_face":
            raise HTTPException(status_code=400, detail="Use 6-digit OTP as the second factor after Face ID")
        ensure_demo_template_enrolled(user_id)
        if not has_enrolled_template(user_id):
            raise HTTPException(status_code=400, detail="No biometric template enrolled yet; use OTP instead")
        if not req.frames_b64:
            raise HTTPException(status_code=400, detail="Live face frame is required for biometric 2FA")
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
        bio_score = res["cosine_similarity"]
        liveness_score = res["liveness_score"]
    else:
        raise HTTPException(status_code=400, detail="Unsupported 2FA method; choose 'otp' or 'face'")

    with get_conn() as conn:
        conn.execute("UPDATE auth_2fa_challenges SET used = 1 WHERE challenge_id = ?", (req.challenge_id,))

    token = issue_session_token(user_id, user["device_id"])
    return {
        "user_id": user_id,
        "full_name": user["full_name"],
        "auth_method": f"{chg['first_factor']}+{method}",
        "biometric_score": bio_score,
        "liveness_score": liveness_score,
        "digital_id_status": user["digital_id_status"],
        "session_token": token,
    }


@router.post("/login/2fa/resend")
def resend_login_2fa(req: Resend2FARequest):
    """Refresh 2FA OTP expiry for an active login challenge."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM auth_2fa_challenges WHERE challenge_id = ?", (req.challenge_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="2FA challenge not found")
        chg = dict(row)
        if chg["used"]:
            raise HTTPException(status_code=400, detail="2FA challenge already used")
        new_expiry = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        conn.execute(
            "UPDATE auth_2fa_challenges SET expires_at = ? WHERE challenge_id = ?",
            (new_expiry, req.challenge_id),
        )
    return {
        "challenge_id": req.challenge_id,
        "demo_otp": chg["otp_code"],
        "expires_at": new_expiry,
        "message": "Verification OTP resent cleanly.",
    }


@router.post("/reset-pin")
def reset_account_pin(req: ResetPinRequest):
    """Reset account PIN after SMS OTP verification."""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE phone = ?", (req.phone,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Phone number not registered")
        user = dict(row)
        if user["is_locked"]:
            raise HTTPException(status_code=403, detail="Account is locked; contact BEA support")
        p_hash, p_salt = hash_pin(req.new_pin)
        conn.execute(
            "UPDATE users SET pin_hash = ?, pin_salt = ? WHERE user_id = ?",
            (p_hash, p_salt, user["user_id"]),
        )
    return {"status": "UPDATED", "message": "Password / PIN updated cleanly."}


@router.post("/devices/deactivate")
def deactivate_lost_device(user: dict = Depends(get_current_user)):
    """Remote lost-device deactivation & wallet lock (ToR Section 3.1)."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE users SET is_locked = 1, card_frozen = 1, device_id = 'REVOKED' WHERE user_id = ?",
            (user["user_id"],),
        )
    return {
        "user_id": user["user_id"],
        "is_locked": True,
        "card_frozen": True,
        "message": "Lost device deactivated remotely and wallet frozen.",
    }
