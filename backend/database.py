"""SQLite persistence for BEA Digital Identity, Wallets, Challenges, and Reviews."""
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "bea.db"


def get_db_path() -> str:
    return os.getenv("BEA_DB_PATH", str(DEFAULT_DB_PATH))


def init_db(db_path: str | None = None) -> None:
    path = db_path or get_db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                full_name TEXT NOT NULL,
                phone TEXT UNIQUE NOT NULL,
                pin_hash TEXT NOT NULL,
                pin_salt TEXT NOT NULL,
                digital_id_status TEXT NOT NULL DEFAULT 'PENDING_ID',
                device_id TEXT NOT NULL DEFAULT 'mobile-dev-1',
                is_locked INTEGER NOT NULL DEFAULT 0,
                card_frozen INTEGER NOT NULL DEFAULT 0,
                daily_limit_dzd REAL NOT NULL DEFAULT 100000.0,
                preferred_lang TEXT NOT NULL DEFAULT 'fr',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS wallets (
                user_id TEXT PRIMARY KEY,
                balance_dzd REAL NOT NULL DEFAULT 50000.0,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS biometric_challenges (
                challenge_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                nonce TEXT NOT NULL,
                tx_hash TEXT NOT NULL,
                active_cue TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS transactions (
                tx_id TEXT PRIMARY KEY,
                sender_id TEXT NOT NULL,
                recipient_id TEXT NOT NULL,
                amount_dzd REAL NOT NULL,
                tx_type TEXT NOT NULL,
                auth_method TEXT NOT NULL,
                offline_seq TEXT,
                receipt_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS onboarding_records (
                user_id TEXT PRIMARY KEY,
                id_card_json TEXT,
                biometric_json TEXT,
                kyc_profile_json TEXT,
                questions_json TEXT,
                report_json TEXT,
                interview_analysis_json TEXT,
                verdict TEXT,
                reviewed_by TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS kyc_documents (
                doc_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                slot_id TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_hash TEXT NOT NULL,
                pages_count INTEGER NOT NULL DEFAULT 1,
                image_paths_json TEXT NOT NULL,
                ocr_raw_text TEXT NOT NULL,
                extracted_fields_json TEXT NOT NULL,
                document_flags_json TEXT NOT NULL,
                anomalies_json TEXT NOT NULL,
                authentic INTEGER NOT NULL DEFAULT 1,
                ocr_confidence REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, slot_id)
            );

            CREATE TABLE IF NOT EXISTS admin_audit_logs (
                log_id TEXT PRIMARY KEY,
                admin_id TEXT NOT NULL,
                target_user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                previous_state_json TEXT,
                new_state_json TEXT,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auth_2fa_challenges (
                challenge_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                phone TEXT NOT NULL,
                otp_code TEXT NOT NULL,
                first_factor TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            );
        """)
        # Safe schema migration for existing SQLite databases created before interview_analysis_json
        try:
            conn.execute("ALTER TABLE onboarding_records ADD COLUMN interview_analysis_json TEXT")
        except sqlite3.OperationalError:
            pass


@contextmanager
def get_conn(db_path: str | None = None):
    path = db_path or get_db_path()
    init_db(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_onboarding(user_id: str, **fields) -> None:
    now = datetime.now().isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT user_id FROM onboarding_records WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO onboarding_records (user_id, updated_at) VALUES (?, ?)",
                (user_id, now),
            )
        for col, val in fields.items():
            serialized = json.dumps(val) if isinstance(val, (dict, list)) else val
            conn.execute(
                f"UPDATE onboarding_records SET {col} = ?, updated_at = ? WHERE user_id = ?",
                (serialized, now, user_id),
            )


def upsert_kyc_document(
    user_id: str,
    slot_id: str,
    doc_type: str,
    file_name: str,
    file_hash: str,
    pages_count: int,
    image_paths: list[str],
    ocr_raw_text: str,
    extracted_fields: dict,
    document_flags: list[str],
    anomalies: list[str],
    authentic: bool = True,
    ocr_confidence: float = 0.95,
) -> str:
    """Persist per-document OCR text, structured JSON fields, and visual forensics."""
    import uuid

    now = datetime.now().isoformat()
    doc_id = f"doc_{uuid.uuid4().hex[:10]}"
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT doc_id FROM kyc_documents WHERE user_id = ? AND slot_id = ?",
            (user_id, slot_id),
        ).fetchone()
        if existing:
            doc_id = existing["doc_id"]
            conn.execute(
                """UPDATE kyc_documents
                   SET doc_type = ?, file_name = ?, file_hash = ?, pages_count = ?,
                       image_paths_json = ?, ocr_raw_text = ?, extracted_fields_json = ?,
                       document_flags_json = ?, anomalies_json = ?, authentic = ?,
                       ocr_confidence = ?, created_at = ?
                   WHERE doc_id = ?""",
                (
                    doc_type,
                    file_name,
                    file_hash,
                    pages_count,
                    json.dumps(image_paths, ensure_ascii=False),
                    ocr_raw_text,
                    json.dumps(extracted_fields, ensure_ascii=False),
                    json.dumps(document_flags, ensure_ascii=False),
                    json.dumps(anomalies, ensure_ascii=False),
                    1 if authentic else 0,
                    float(ocr_confidence),
                    now,
                    doc_id,
                ),
            )
        else:
            conn.execute(
                """INSERT INTO kyc_documents
                   (doc_id, user_id, slot_id, doc_type, file_name, file_hash, pages_count,
                    image_paths_json, ocr_raw_text, extracted_fields_json, document_flags_json,
                    anomalies_json, authentic, ocr_confidence, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    doc_id,
                    user_id,
                    slot_id,
                    doc_type,
                    file_name,
                    file_hash,
                    pages_count,
                    json.dumps(image_paths, ensure_ascii=False),
                    ocr_raw_text,
                    json.dumps(extracted_fields, ensure_ascii=False),
                    json.dumps(document_flags, ensure_ascii=False),
                    json.dumps(anomalies, ensure_ascii=False),
                    1 if authentic else 0,
                    float(ocr_confidence),
                    now,
                ),
            )
    return doc_id


def list_kyc_documents(user_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM kyc_documents WHERE user_id = ? ORDER BY created_at ASC",
            (user_id,),
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        for col, key in (
            ("image_paths_json", "image_paths"),
            ("extracted_fields_json", "extracted_fields"),
            ("document_flags_json", "document_flags"),
            ("anomalies_json", "anomalies"),
        ):
            raw = item.pop(col, None)
            item[key] = json.loads(raw) if raw else ([] if key != "extracted_fields" else {})
        item["authentic"] = bool(item.get("authentic"))
        out.append(item)
    return out


def log_admin_action(
    admin_id: str,
    target_user_id: str,
    action: str,
    previous_state: dict | None,
    new_state: dict | None,
    reason: str,
) -> str:
    import uuid

    log_id = f"aud_{uuid.uuid4().hex[:12]}"
    now = datetime.now().isoformat()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO admin_audit_logs
               (log_id, admin_id, target_user_id, action, previous_state_json, new_state_json, reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                log_id,
                admin_id,
                target_user_id,
                action,
                json.dumps(previous_state, ensure_ascii=False) if previous_state is not None else None,
                json.dumps(new_state, ensure_ascii=False) if new_state is not None else None,
                reason,
                now,
            ),
        )
    return log_id


def seed_demo_accounts(db_path: str | None = None) -> None:
    """Idempotently seed Algerian demo account & BEA beneficiaries/merchants for interactive UX."""
    from backend.security import hash_pin

    now = datetime.now().isoformat()
    demo_accounts = [
        ("bea_demo_karim", "Karim Benali", "0550000000", "1234", "ACTIVE", 450000.0, 150000.0),
        ("bea_amine", "Amine Mansouri", "0559000001", "1234", "ACTIVE", 250000.0, 100000.0),
        ("bea_yasmine", "Yasmine Khelifi", "0559000002", "1234", "ACTIVE", 180000.0, 100000.0),
        ("bea_meriem", "Meriem Boudiaf", "0559000003", "1234", "ACTIVE", 210000.0, 100000.0),
        ("bea_sonelgaz", "Sonelgaz Alger Centre", "0559000004", "1234", "ACTIVE", 5000000.0, 5000000.0),
        ("bea_algerie_telecom", "Algérie Télécom Fibre", "0559000005", "1234", "ACTIVE", 5000000.0, 5000000.0),
    ]
    with get_conn(db_path) as conn:
        for uid, name, phone, pin, status, bal, limit in demo_accounts:
            exists = conn.execute("SELECT 1 FROM users WHERE user_id = ? OR phone = ?", (uid, phone)).fetchone()
            if exists:
                continue
            p_hash, p_salt = hash_pin(pin)
            conn.execute(
                """INSERT INTO users
                   (user_id, full_name, phone, pin_hash, pin_salt, digital_id_status, device_id, daily_limit_dzd, preferred_lang, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'mobile-dev-1', ?, 'fr', ?)""",
                (uid, name, phone, p_hash, p_salt, status, limit, now),
            )
            conn.execute(
                "INSERT OR IGNORE INTO wallets (user_id, balance_dzd, updated_at) VALUES (?, ?, ?)",
                (uid, bal, now),
            )
