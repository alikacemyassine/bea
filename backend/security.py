"""
Security primitives: PBKDF2 PIN hashing, JWT sessions, and server-signed
single-use transaction biometric authorization tokens (ToR Section 4.3).
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import jwt
from pipeline.config_loader import init_env

init_env()

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DEV_JWT_KEY_PATH = PROJECT_ROOT / "runtime" / "jwt_dev.key"


def _get_jwt_secret() -> str:
    env_key = os.getenv("JWT_SECRET_KEY")
    if env_key:
        return env_key
    _DEV_JWT_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if _DEV_JWT_KEY_PATH.exists():
        return _DEV_JWT_KEY_PATH.read_text(encoding="utf-8").strip()
    generated = secrets.token_hex(32)
    _DEV_JWT_KEY_PATH.write_text(generated, encoding="utf-8")
    return generated


def hash_pin(pin: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return dk.hex(), salt


def verify_pin(pin: str, expected_hash: str, salt: str) -> bool:
    computed, _ = hash_pin(pin, salt=salt)
    return hmac.compare_digest(computed, expected_hash)


def compute_tx_hash(sender_id: str, recipient_id: str, amount_dzd: float, tx_type: str) -> str:
    raw = f"{sender_id}|{recipient_id}|{amount_dzd:.2f}|{tx_type}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue_session_token(user_id: str, device_id: str, ttl_minutes: int = 120) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "device_id": device_id,
        "type": "session",
        "iat": now,
        "exp": now + timedelta(minutes=ttl_minutes),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm="HS256")


def verify_session_token(token: str) -> dict:
    payload = jwt.decode(token, _get_jwt_secret(), algorithms=["HS256"])
    if payload.get("type") != "session":
        raise jwt.InvalidTokenError("Invalid token type")
    return payload


def issue_tx_auth_token(user_id: str, challenge_id: str, tx_hash: str, ttl_seconds: int = 90) -> str:
    """Mint a short-lived server-signed token proving AI biometric verification."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "challenge_id": challenge_id,
        "tx_hash": tx_hash,
        "jti": secrets.token_hex(12),
        "type": "tx_auth",
        "iat": now,
        "exp": now + timedelta(seconds=ttl_seconds),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm="HS256")


def verify_tx_auth_token(token: str, expected_user_id: str, expected_tx_hash: str) -> dict:
    payload = jwt.decode(token, _get_jwt_secret(), algorithms=["HS256"])
    if payload.get("type") != "tx_auth":
        raise jwt.InvalidTokenError("Invalid transaction token type")
    if payload.get("sub") != expected_user_id:
        raise jwt.InvalidTokenError("Token user mismatch")
    if payload.get("tx_hash") != expected_tx_hash:
        raise jwt.InvalidTokenError("Token bound to a different transaction")
    return payload


def issue_admin_token(admin_id: str, ttl_minutes: int = 240) -> str:
    """Issue an HMAC-SHA256 signed Admin Compliance Officer bearer token."""
    import base64
    import json
    import time

    def _b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": admin_id,
        "role": "admin",
        "type": "admin_session",
        "iat": now,
        "exp": now + int(ttl_minutes * 60),
    }
    signing_input = f"{_b64(json.dumps(header, separators=(',', ':')).encode())}.{_b64(json.dumps(payload, separators=(',', ':')).encode())}"
    key = _get_jwt_secret()
    key_bytes = key if isinstance(key, bytes) else str(key).encode("utf-8")
    sig = hmac.new(key_bytes, signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64(sig)}"


def verify_admin_token(token: str) -> dict | None:
    """Verify an Admin Compliance Officer token; returns payload dict or None."""
    import base64
    import json
    import time

    if not token or token.count(".") != 2:
        return None
    try:
        h_b64, p_b64, s_b64 = token.split(".", 2)
        signing_input = f"{h_b64}.{p_b64}"
        key = _get_jwt_secret()
        key_bytes = key if isinstance(key, bytes) else str(key).encode("utf-8")
        expected_sig = hmac.new(key_bytes, signing_input.encode("ascii"), hashlib.sha256).digest()
        padded_sig = s_b64 + "=" * (-len(s_b64) % 4)
        actual_sig = base64.urlsafe_b64decode(padded_sig.encode("ascii"))
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        padded_pay = p_b64 + "=" * (-len(p_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded_pay.encode("ascii")).decode("utf-8"))
        if payload.get("role") != "admin" or payload.get("type") != "admin_session":
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None
