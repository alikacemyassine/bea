"""Shared FastAPI dependency & image-decoding helpers."""
import base64
import cv2
from fastapi import Header, HTTPException
import numpy as np
from backend.database import get_conn
from backend.security import verify_session_token


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer session token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = verify_session_token(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Invalid or expired session: {exc}") from exc

    user_id = payload["sub"]
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="User not found")
        user = dict(row)
        if user["is_locked"]:
            raise HTTPException(status_code=403, detail="Account locked or device deactivated")
        if payload.get("device_id") != user["device_id"]:
            raise HTTPException(status_code=403, detail="Device session revoked")
        return user


def decode_base64_bgr(b64_str: str) -> np.ndarray:
    if "," in b64_str:
        b64_str = b64_str.split(",", 1)[1]
    raw = base64.b64decode(b64_str)
    arr = np.frombuffer(raw, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(status_code=400, detail="Invalid base64 image payload")
    return img


def get_current_admin(authorization: str | None = Header(default=None)) -> dict:
    """Authenticate an Admin Compliance Officer via Bearer JWT with role='admin'."""
    from backend.security import verify_admin_token

    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing Admin Bearer token")
    token = authorization.split(" ", 1)[1].strip()
    payload = verify_admin_token(token)
    if not payload:
        raise HTTPException(status_code=403, detail="Invalid or unauthorized admin credentials")
    return {"admin_id": payload["sub"], "role": "admin"}
