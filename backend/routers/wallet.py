"""BEA Wallet balance, transaction history, digital receipts, and card controls."""
from datetime import datetime, timezone
import json
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from backend.database import get_conn
from backend.deps import get_current_user

router = APIRouter(prefix="/api/v1/wallet", tags=["wallet"])


class CardControlsRequest(BaseModel):
    card_frozen: bool | None = None
    daily_limit_dzd: float | None = Field(default=None, gt=0, le=5_000_000.0)


class ExchangeRequest(BaseModel):
    from_currency: str = Field(..., min_length=3, max_length=5)
    to_currency: str = Field(..., min_length=3, max_length=5)
    amount: float = Field(..., gt=0)
    converted_amount: float = Field(..., gt=0)
    rate: float = Field(..., gt=0)


def _today_spent_dzd(conn, user_id: str) -> float:
    today_prefix = datetime.now(timezone.utc).date().isoformat()
    row = conn.execute(
        """SELECT COALESCE(SUM(amount_dzd), 0.0) AS total
           FROM transactions
           WHERE sender_id = ? AND created_at LIKE ?""",
        (user_id, f"{today_prefix}%"),
    ).fetchone()
    return float(row["total"]) if row else 0.0


@router.get("/balance")
def get_wallet_balance(user: dict = Depends(get_current_user)):
    user_id = user["user_id"]
    with get_conn() as conn:
        wallet = conn.execute(
            "SELECT balance_dzd, updated_at FROM wallets WHERE user_id = ?", (user_id,)
        ).fetchone()
        if not wallet:
            raise HTTPException(status_code=404, detail="Wallet not found")
        spent_today = _today_spent_dzd(conn, user_id)

    return {
        "user_id": user_id,
        "full_name": user["full_name"],
        "currency": "DZD",
        "balance_dzd": float(wallet["balance_dzd"]),
        "daily_limit_dzd": float(user["daily_limit_dzd"]),
        "daily_spent_dzd": spent_today,
        "card_frozen": bool(user["card_frozen"]),
        "digital_id_status": user["digital_id_status"],
        "updated_at": wallet["updated_at"],
    }


@router.get("/transactions")
def list_transactions(limit: int = 50, user: dict = Depends(get_current_user)):
    user_id = user["user_id"]
    limit = max(1, min(limit, 200))
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT tx_id, sender_id, recipient_id, amount_dzd, tx_type, auth_method, offline_seq, receipt_json, created_at
               FROM transactions
               WHERE sender_id = ? OR recipient_id = ?
               ORDER BY created_at DESC
               LIMIT ?""",
            (user_id, user_id, limit),
        ).fetchall()

    items = []
    notifications = []
    for r in rows:
        item = dict(r)
        receipt = json.loads(item.pop("receipt_json") or "{}")
        direction = "DEBIT" if item["sender_id"] == user_id else "CREDIT"
        item["direction"] = direction
        item["receipt"] = receipt
        items.append(item)
        sign = "-" if direction == "DEBIT" else "+"
        notifications.append(
            {
                "tx_id": item["tx_id"],
                "message": f"{sign}{item['amount_dzd']:.2f} DZD ({item['tx_type']}) via {item['auth_method']}",
                "timestamp": item["created_at"],
            }
        )

    return {"user_id": user_id, "count": len(items), "transactions": items, "notifications": notifications}


@router.get("/transactions/{tx_id}/receipt")
def get_transaction_receipt(tx_id: str, user: dict = Depends(get_current_user)):
    user_id = user["user_id"]
    with get_conn() as conn:
        row = conn.execute(
            """SELECT * FROM transactions
               WHERE tx_id = ? AND (sender_id = ? OR recipient_id = ?)""",
            (tx_id, user_id, user_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Transaction receipt not found")

    data = dict(row)
    data["receipt"] = json.loads(data.pop("receipt_json") or "{}")
    return data


@router.post("/card-controls")
def update_card_controls(req: CardControlsRequest, user: dict = Depends(get_current_user)):
    user_id = user["user_id"]
    new_frozen = int(req.card_frozen) if req.card_frozen is not None else int(user["card_frozen"])
    new_limit = float(req.daily_limit_dzd) if req.daily_limit_dzd is not None else float(user["daily_limit_dzd"])

    with get_conn() as conn:
        conn.execute(
            "UPDATE users SET card_frozen = ?, daily_limit_dzd = ? WHERE user_id = ?",
            (new_frozen, new_limit, user_id),
        )

    action_notes = []
    if req.card_frozen is not None:
        action_notes.append("Card frozen" if req.card_frozen else "Card unfrozen")
    if req.daily_limit_dzd is not None:
        action_notes.append(f"Daily limit set to {new_limit:.2f} DZD")

    return {
        "user_id": user_id,
        "card_frozen": bool(new_frozen),
        "daily_limit_dzd": new_limit,
        "notification": " | ".join(action_notes) if action_notes else "No changes applied",
    }


@router.get("/directory")
def get_recipient_directory(user: dict = Depends(get_current_user)):
    """Return active Algerian BEA beneficiaries & merchants registered in SQLite."""
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT user_id, full_name, phone, digital_id_status
               FROM users
               WHERE user_id != ? AND digital_id_status = 'ACTIVE' AND is_locked = 0
               ORDER BY full_name ASC""",
            (user["user_id"],),
        ).fetchall()
    return {"recipients": [dict(r) for r in rows]}


@router.post("/exchange")
def execute_fx_exchange(req: ExchangeRequest, user: dict = Depends(get_current_user)):
    """Record a currency exchange and update DZD wallet balance when DZD is debited."""
    user_id = user["user_id"]
    now_iso = datetime.now(timezone.utc).isoformat()
    from_c = req.from_currency.upper()
    to_c = req.to_currency.upper()
    if from_c == to_c:
        raise HTTPException(status_code=400, detail="Source and target currencies must differ")

    with get_conn() as conn:
        wallet = conn.execute("SELECT balance_dzd FROM wallets WHERE user_id = ?", (user_id,)).fetchone()
        if not wallet:
            raise HTTPException(status_code=404, detail="Wallet not found")
        balance = float(wallet["balance_dzd"])
        dzd_delta = 0.0
        if from_c == "DZD":
            if balance < req.amount:
                raise HTTPException(status_code=400, detail="Insufficient DZD balance for exchange")
            dzd_delta = -req.amount
        elif to_c == "DZD":
            dzd_delta = req.converted_amount

        new_balance = round(balance + dzd_delta, 2)
        if dzd_delta != 0.0:
            conn.execute(
                "UPDATE wallets SET balance_dzd = ?, updated_at = ? WHERE user_id = ?",
                (new_balance, now_iso, user_id),
            )

        tx_id = f"tx_fx_{uuid.uuid4().hex[:10]}"
        receipt = {
            "tx_id": tx_id,
            "from_currency": from_c,
            "to_currency": to_c,
            "from_amount": req.amount,
            "to_amount": round(req.converted_amount, 2),
            "rate": req.rate,
            "timestamp": now_iso,
        }
        conn.execute(
            """INSERT INTO transactions
               (tx_id, sender_id, recipient_id, amount_dzd, tx_type, auth_method, receipt_json, created_at)
               VALUES (?, ?, ?, ?, 'fx_exchange', 'pin_session', ?, ?)""",
            (
                tx_id,
                user_id,
                f"fx_{to_c.lower()}",
                float(req.amount if from_c == "DZD" else req.converted_amount if to_c == "DZD" else req.amount),
                json.dumps(receipt, ensure_ascii=False),
                now_iso,
            ),
        )

    return {
        "status": "COMPLETED",
        "tx_id": tx_id,
        "balance_dzd": new_balance,
        "receipt": receipt,
    }
