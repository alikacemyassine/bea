"""Zero-trust QR & P2P payments, biometric token validation, high-value OTP, and offline queue sync."""
from datetime import datetime, timezone
import json
import uuid
import jwt
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from backend.database import get_conn
from backend.deps import get_current_user
from backend.security import compute_tx_hash, verify_tx_auth_token

router = APIRouter(prefix="/api/v1/payments", tags=["payments"])

HIGH_VALUE_OTP_THRESHOLD_DZD = 20000.0
DEMO_OTP_CODE = "123456"


class QrPayRequest(BaseModel):
    recipient_id: str
    amount_dzd: float = Field(..., gt=0)
    tx_auth_token: str = Field(..., min_length=10)
    otp_code: str | None = None
    note: str = ""


class P2PTransferRequest(BaseModel):
    recipient_id: str | None = None
    recipient_phone: str | None = None
    amount_dzd: float = Field(..., gt=0)
    tx_auth_token: str = Field(..., min_length=10)
    otp_code: str | None = None
    note: str = ""


class OfflinePaymentItem(BaseModel):
    recipient_id: str
    amount_dzd: float = Field(..., gt=0)
    tx_type: str = "qr_pay"
    tx_auth_token: str = Field(..., min_length=10)
    offline_seq: int = Field(..., ge=1)
    otp_code: str | None = None


class OfflineSyncRequest(BaseModel):
    items: list[OfflinePaymentItem] = Field(..., min_length=1)


def _resolve_recipient_id(conn, recipient_id: str | None, recipient_phone: str | None) -> dict:
    if recipient_id:
        row = conn.execute("SELECT user_id, full_name FROM users WHERE user_id = ?", (recipient_id,)).fetchone()
    elif recipient_phone:
        row = conn.execute("SELECT user_id, full_name FROM users WHERE phone = ?", (recipient_phone,)).fetchone()
    else:
        raise HTTPException(status_code=400, detail="Provide recipient_id or recipient_phone")

    if not row:
        raise HTTPException(status_code=404, detail="Recipient account not found")
    return dict(row)


def _execute_verified_payment(
    user: dict,
    recipient_id: str,
    amount_dzd: float,
    tx_type: str,
    tx_auth_token: str,
    otp_code: str | None = None,
    note: str = "",
    offline_seq: int | None = None,
) -> dict:
    """Enforce account checks, biometric tx_auth_token bound to tx_hash, high-value OTP, and atomic wallet debit."""
    sender_id = user["user_id"]
    if user.get("card_frozen"):
        raise HTTPException(status_code=403, detail="Virtual card is frozen; unfreeze to pay")
    if user.get("digital_id_status") != "ACTIVE":
        raise HTTPException(
            status_code=403,
            detail=f"Digital Identity status '{user.get('digital_id_status')}' is not ACTIVE for transactions",
        )
    if recipient_id == sender_id:
        raise HTTPException(status_code=400, detail="Cannot transfer funds to your own account")

    expected_hash = compute_tx_hash(sender_id, recipient_id, amount_dzd, tx_type)
    try:
        token_claims = verify_tx_auth_token(tx_auth_token, sender_id, expected_hash)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail=f"Biometric tx_auth_token rejected: {exc}")

    if amount_dzd >= HIGH_VALUE_OTP_THRESHOLD_DZD and otp_code != DEMO_OTP_CODE:
        raise HTTPException(
            status_code=403,
            detail=f"Transactions >= {HIGH_VALUE_OTP_THRESHOLD_DZD:.0f} DZD require step-up OTP verification",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    today_prefix = datetime.now(timezone.utc).date().isoformat()

    with get_conn() as conn:
        recipient = _resolve_recipient_id(conn, recipient_id, None)

        if offline_seq is not None:
            dup = conn.execute(
                "SELECT tx_id FROM transactions WHERE sender_id = ? AND offline_seq = ?",
                (sender_id, offline_seq),
            ).fetchone()
            if dup:
                raise HTTPException(status_code=409, detail=f"Offline sequence {offline_seq} already synced")

        sender_wallet = conn.execute(
            "SELECT balance_dzd FROM wallets WHERE user_id = ?", (sender_id,)
        ).fetchone()
        if not sender_wallet:
            raise HTTPException(status_code=404, detail="Sender wallet not found")

        balance = float(sender_wallet["balance_dzd"])
        if balance < amount_dzd:
            raise HTTPException(status_code=400, detail="Insufficient balance")

        spent_row = conn.execute(
            """SELECT COALESCE(SUM(amount_dzd), 0.0) AS spent
               FROM transactions WHERE sender_id = ? AND created_at LIKE ?""",
            (sender_id, f"{today_prefix}%"),
        ).fetchone()
        spent_today = float(spent_row["spent"]) if spent_row else 0.0
        if spent_today + amount_dzd > float(user["daily_limit_dzd"]):
            raise HTTPException(status_code=403, detail="Daily transaction limit exceeded")

        new_sender_balance = round(balance - amount_dzd, 2)
        conn.execute(
            "UPDATE wallets SET balance_dzd = ?, updated_at = ? WHERE user_id = ?",
            (new_sender_balance, now_iso, sender_id),
        )
        conn.execute(
            "UPDATE wallets SET balance_dzd = balance_dzd + ?, updated_at = ? WHERE user_id = ?",
            (amount_dzd, now_iso, recipient_id),
        )

        tx_id = f"tx_{uuid.uuid4().hex[:12]}"
        auth_method = "face_biometric+otp" if amount_dzd >= HIGH_VALUE_OTP_THRESHOLD_DZD else "face_biometric"
        receipt = {
            "tx_id": tx_id,
            "sender_id": sender_id,
            "sender_name": user["full_name"],
            "recipient_id": recipient_id,
            "recipient_name": recipient["full_name"],
            "amount_dzd": round(float(amount_dzd), 2),
            "currency": "DZD",
            "tx_type": tx_type,
            "auth_method": auth_method,
            "challenge_id": token_claims.get("chg"),
            "tx_hash": expected_hash,
            "note": note,
            "offline_seq": offline_seq,
            "timestamp": now_iso,
        }
        conn.execute(
            """INSERT INTO transactions
               (tx_id, sender_id, recipient_id, amount_dzd, tx_type, auth_method, offline_seq, receipt_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                tx_id,
                sender_id,
                recipient_id,
                float(amount_dzd),
                tx_type,
                auth_method,
                offline_seq,
                json.dumps(receipt, ensure_ascii=False),
                now_iso,
            ),
        )

    return {
        "status": "COMPLETED",
        "tx_id": tx_id,
        "balance_dzd": new_sender_balance,
        "receipt": receipt,
        "notification": f"Paid {amount_dzd:.2f} DZD to {recipient['full_name']} (ref {tx_id})",
    }


@router.get("/qr/receive")
def generate_receive_qr(
    amount_dzd: float | None = Query(default=None, gt=0),
    user: dict = Depends(get_current_user),
):
    payload = {
        "scheme": "BEA-PAY-V1",
        "recipient_id": user["user_id"],
        "recipient_name": user["full_name"],
        "currency": "DZD",
        "amount_dzd": amount_dzd,
    }
    encoded = f"BEA-PAY-V1|recipient={user['user_id']}|amount={amount_dzd or 'OPEN'}"
    return {"qr_payload": payload, "qr_string": encoded}


@router.post("/qr/pay")
def pay_via_qr(req: QrPayRequest, user: dict = Depends(get_current_user)):
    return _execute_verified_payment(
        user=user,
        recipient_id=req.recipient_id,
        amount_dzd=req.amount_dzd,
        tx_type="qr_pay",
        tx_auth_token=req.tx_auth_token,
        otp_code=req.otp_code,
        note=req.note,
    )


@router.post("/p2p")
def transfer_p2p(req: P2PTransferRequest, user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        recipient = _resolve_recipient_id(conn, req.recipient_id, req.recipient_phone)

    return _execute_verified_payment(
        user=user,
        recipient_id=recipient["user_id"],
        amount_dzd=req.amount_dzd,
        tx_type="p2p",
        tx_auth_token=req.tx_auth_token,
        otp_code=req.otp_code,
        note=req.note,
    )


@router.post("/offline/sync")
def sync_offline_queue(req: OfflineSyncRequest, user: dict = Depends(get_current_user)):
    results = []
    for item in sorted(req.items, key=lambda x: x.offline_seq):
        try:
            res = _execute_verified_payment(
                user=user,
                recipient_id=item.recipient_id,
                amount_dzd=item.amount_dzd,
                tx_type=item.tx_type,
                tx_auth_token=item.tx_auth_token,
                otp_code=item.otp_code,
                note="Offline queue synced",
                offline_seq=item.offline_seq,
            )
            results.append({"offline_seq": item.offline_seq, "synced": True, "tx_id": res["tx_id"]})
        except HTTPException as exc:
            results.append({"offline_seq": item.offline_seq, "synced": False, "error": exc.detail})
    return {"user_id": user["user_id"], "results": results}
