"""
AES-256-GCM Encrypted Biometric Template Vault (ToR Section 4.3).

Stores 512-dimensional facial embeddings encrypted at rest instead of plaintext
biometric references or raw face images.
"""
import base64
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import numpy as np
from pipeline.config_loader import init_env

init_env()

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VAULT_DIR = PROJECT_ROOT / "data" / "vault"
DEFAULT_DEV_KEY_PATH = PROJECT_ROOT / "runtime" / "vault_dev.key"


def _get_aes_key() -> bytes:
    """Derive a 32-byte AES-256 key from VAULT_MASTER_KEY or local dev key file."""
    secret = os.getenv("VAULT_MASTER_KEY")
    if secret:
        return hashlib.sha256(secret.encode("utf-8")).digest()

    DEFAULT_DEV_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DEFAULT_DEV_KEY_PATH.exists():
        raw = DEFAULT_DEV_KEY_PATH.read_bytes()
        if len(raw) == 32:
            return raw
    key = AESGCM.generate_key(bit_length=256)
    DEFAULT_DEV_KEY_PATH.write_bytes(key)
    return key


def _resolve_vault_dir(vault_dir: str | Path | None) -> Path:
    if vault_dir is not None:
        return Path(vault_dir)
    env_dir = os.getenv("BEA_VAULT_DIR")
    return Path(env_dir) if env_dir else DEFAULT_VAULT_DIR


def save_embedding(
    user_id: str,
    embedding: np.ndarray | list[float],
    model_name: str = "ArcFace",
    metadata: dict | None = None,
    vault_dir: str | Path | None = None,
) -> str:
    """Encrypt and store a unit-normalized facial embedding for `user_id`."""
    vault_path = _resolve_vault_dir(vault_dir)
    vault_path.mkdir(parents=True, exist_ok=True)

    vec = np.asarray(embedding, dtype=np.float32).flatten()
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm

    payload = json.dumps({
        "user_id": user_id,
        "model_name": model_name,
        "dim": int(vec.shape[0]),
        "embedding": vec.tolist(),
        "metadata": metadata or {},
        "enrolled_at": datetime.now().isoformat(),
    }).encode("utf-8")

    aesgcm = AESGCM(_get_aes_key())
    nonce = os.urandom(12)
    aad = user_id.encode("utf-8")
    ciphertext = aesgcm.encrypt(nonce, payload, aad)

    envelope = {
        "version": 1,
        "alg": "AES-256-GCM",
        "model_name": model_name,
        "dim": int(vec.shape[0]),
        "nonce_b64": base64.b64encode(nonce).decode("ascii"),
        "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
    }

    out_file = vault_path / f"{user_id}.enc"
    out_file.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
    return str(out_file)


def load_embedding(
    user_id: str,
    vault_dir: str | Path | None = None,
) -> tuple[np.ndarray, dict]:
    """Decrypt and return `(embedding_np_array, record_dict)` for `user_id`."""
    target = _resolve_vault_dir(vault_dir) / f"{user_id}.enc"
    if not target.exists():
        raise FileNotFoundError(f"No enrolled biometric template for user_id={user_id}")

    envelope = json.loads(target.read_text(encoding="utf-8"))
    nonce = base64.b64decode(envelope["nonce_b64"])
    ciphertext = base64.b64decode(envelope["ciphertext_b64"])

    aesgcm = AESGCM(_get_aes_key())
    plaintext = aesgcm.decrypt(nonce, ciphertext, user_id.encode("utf-8"))
    record = json.loads(plaintext.decode("utf-8"))
    vec = np.asarray(record["embedding"], dtype=np.float32)
    return vec, record


def has_enrolled_template(user_id: str, vault_dir: str | Path | None = None) -> bool:
    return (_resolve_vault_dir(vault_dir) / f"{user_id}.enc").exists()


def delete_embedding(user_id: str, vault_dir: str | Path | None = None) -> bool:
    target = _resolve_vault_dir(vault_dir) / f"{user_id}.enc"
    if target.exists():
        target.unlink()
        return True
    return False
