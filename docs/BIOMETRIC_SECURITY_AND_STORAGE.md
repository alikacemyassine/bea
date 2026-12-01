# BEA SECURE+ — Face Recognition Models, Zero-Trust Security & Data Storage Architecture

> **Scope:** Exact technical inventory of all AI face recognition / computer vision / speech models, cryptographic security mechanisms, and persistent data storage layouts implemented across `pipeline/`, `backend/`, and `audio/` in `bea_project/`.

---

## 1. End-to-End Biometric & Security Pipeline Overview

```mermaid
flowchart LR
    U["Mobile Camera / Web Client"] -->|"HTTPS TLS 8443"| QG["OpenCV Quality Gate\nBrightness / Blur / Glare / Warp"]
    QG -->|"CNIBE Front + Back"| FD["Portrait Detection\nYuNet -> RetinaFace -> OpenCV"]
    QG -->|"Live Selfie Frames"| PAD["Passive Liveness PAD\nMiniFASNetV2 + MiniFASNetV1SE"]
    FD -->|"Left-Zone Crop 0..48%"| EMB["512-d Face Embeddings\nGhostFaceNet / ArcFace + Facenet512"]
    PAD -->|"Sharpest Top-K Frames"| EMB
    EMB -->|"Recent Card"| SIM["Similar-Age Decision"]
    EMB -->|"< 18 at issue OR >= 7 yrs"| AG["Age-Gap Hybrid\nPeriocular + Gemini/Llama VLM"]
    SIM -->|"MATCH"| VAULT["AES-256-GCM Vault\ndata/vault/<user_id>.enc"]
    AG -->|"MATCH / GRAY_ZONE"| VAULT
    VAULT -->|"1:1 Live Auth + Tx Token"| PAY["Zero-Trust Banking Core\nSHA-256 Tx Hash + 90s JWT + 20k DZD OTP"]
```

---

## 2. All Face Recognition & AI Models Used

### 2.1 Face Detection & CNIBE Portrait Extraction (`pipeline/face_biometrics.py`)
Used to locate faces in live selfies and isolate the genuine ID portrait while ignoring the **right-side ghost hologram face** printed on Algerian CNIBE cards:

| Model / Engine | File / Backend | Role in Project | Notes & Calibration |
|---|---|---|---|
| **YuNet** (OpenCV FaceDetectorYN) | `face_detection_yunet_2023mar.onnx` (`232.6 KB`, cached locally) | **Primary real-time detector** for live selfies and ID front cards | Runs on upscaled crops (`2x` bicubic when `min(h,w) < 320px`) inside left portrait zone (`0..48%` of ID card width). |
| **RetinaFace** | `retinaface.h5` (`118.7 MB`, cached locally) | **High-accuracy fallback detector** | Triggered automatically if YuNet misses or during `_extract_aligned_face_and_liveness` fallback. |
| **OpenCV Haar / DNN** | `opencv` backend | **Final deterministic fallback** | Ensures detection continuity in headless / lightweight environments and inside frame emotion analysis. |

### 2.2 Passive & Active Anti-Spoofing / Liveness Detection
Defends against printed photo attacks, tablet/phone screen replays, and static cutouts:

| Defense Layer | Implementation | Threshold / Mechanism |
|---|---|---|
| **MiniFASNetV2** (Passive PAD) | `2.7_80x80_MiniFASNetV2.pth` (`1.85 MB`, cached locally) | Loaded automatically by `DeepFace.extract_faces(..., anti_spoofing=True)`. Inspects high-frequency micro-texture & moiré artifacts at scale `2.7`. |
| **MiniFASNetV1SE** (Passive PAD) | `4_0_0_80x80_MiniFASNetV1SE.pth` (`1.86 MB`, cached locally) | Dual-scale companion CNN with Squeeze-and-Excitation blocks (`scale 4.0`). If spoof frames exceed live frames (or `SpoofDetected` triggers with 0 valid frames), immediately returns `SPOOF_REJECTED`. |
| **Active Randomized Challenge Cue** | `backend/routers/biometric.py` | Every biometric payment challenge assigns a random cue (`blink`, `slight_head_turn`, `look_center`) alongside a 90-second single-use cryptographic `nonce`. |

### 2.3 Deep Face Recognition & Embedding Models (`resolve_face_models` in `pipeline/face_biometrics.py`)
All face matching operates on **L2-normalized 512-dimensional embeddings** compared via **cosine distance** (`1.0 - cosine_similarity`):

| Model | Weight File & Size | Cosine Distance Threshold | When Selected & How It Works |
|---|---|---|---|
| **GhostFaceNet** | `ghostfacenet_v1.h5` (`17.27 MB`, **active locally**) | **`0.65`** (DeepFace default) | **Automatic primary engine in this local setup** (`resolve_face_models` detects complete `ghostfacenet_v1.h5` when `arcface_weights.h5` is absent/incomplete, avoiding multi-hundred-MB downloads and giving fast CPU inference). |
| **ArcFace** | `arcface_weights.h5` (`~137 MB` full model) | **`0.68`** | **Default primary engine** whenever full `arcface_weights.h5` weights are installed in `DEEPFACE_HOME`. |
| **Facenet512** | `facenet512_weights.h5` | **`0.30`** (strict) | **Co-verifier model** during onboarding when both `ArcFace` and `Facenet512` weights are present (`MATCH` requires both primary and `Facenet512` to agree; single-model disagreement routes to `GRAY_ZONE`). |
| **Periocular Sub-Space** | Same backbone on cropped upper face | Used for correlation & age-gap check (`<= 0.72` corroboration) | Extracts an additional 512-d vector from the **top 55% of the aligned face** (eyes, brow ridge, nasal root), padded with border pixels — invariant to beard growth, weight shifts, and lower-jaw maturation. |

> **Multi-Frame Fusion (`fuse_live_selfie_embeddings`):** Live frames are never judged on a single noisy image. Valid PAD-passed frames are ranked by **Laplacian sharpness**, the sharpest `top_k` frames (`top_k=3` during onboarding enrollment; `top_k=2` during login and per-transaction authorization) are embedded, and their vectors are averaged and re-normalized to unit length.

### 2.4 Age-Adaptive Hybrid Verification (`pipeline/age_gap_verifier.py`)
Deep OCR reads **Date of Birth** (`dob_str`) and **Card Issue Date** (`issue_date_str`) to compute `age_at_issue` and `card_age`, dynamically routing into two branches:

| Computed Regime | Condition | AI Verification Strategy |
|---|---|---|
| **`SIMILAR_AGE`** | `age_at_issue >= 18.0` and `card_age < 7.0` years | Pure ML embedding comparison (`GhostFaceNet` / `ArcFace` + optional `Facenet512`). Sub-second, deterministic. |
| **`YOUTH_TO_ADULT`** | `age_at_issue < 18.0` and `card_age >= 3.0` years | **Hybrid ML + Periocular + Vision LLM (`vision_llm_age_gap_compare`):** Calls **`google/gemini-2.5-flash`** (OpenRouter) or **`meta/llama-3.2-90b-vision-instruct`** (NVIDIA NIM) to inspect orbital spacing, brow ridge, philtrum, ear/nose-root proportions while accounting for natural growth. |
| **`AGED_ADULT` / `UNKNOWN_AGE_DATES`** | `card_age >= 7.0` years or missing dates | Same hybrid Vision LLM + periocular reasoning + conservative guardrail: VLM alone **cannot override completely dissimilar faces** — requires `cosine_distance <= 0.78` OR `periocular_cosine_distance <= 0.72`, routing passing borderline hits to `GRAY_ZONE_AGE_GAP` → `NEEDS_MANUAL_REVIEW`. |

### 2.5 Supporting AI Models (Quality Gates, Emotion, OCR, RAG & Voice)
* **OpenCV Image Quality Gates:**
  * *ID Card (`IDCardQualityGate` in `pipeline/id_card_video.py`):* brightness `55.0..215.0`, Laplacian sharpness `>= 65.0` (at `640px` normalized width), glare clipping (`pixel > 245`) `<= 3.5%` (`0.035`), plus `four_point_transform` ISO ID-1 rectification.
  * *Live Selfie (`check_selfie_frame_quality` in `pipeline/face_biometrics.py`):* face width `0.18..0.72` of frame, brightness `60.0..210.0`, left/right shadow asymmetry `<= 45.0`, Laplacian sharpness `>= 35.0` (at `160px` width), horizontal center `0.25..0.75`, eye-level roll `dy/dx <= 0.22`, frontal eye span `>= 0.26`.
* **Facial Expression & Stress Detection (`pipeline/expression.py`):** DeepFace 7-class emotion CNN (`facial_expression_model_weights.h5`, `5.98 MB`, `opencv` backend) measures `fear + angry + disgust` ratio per voice interview turn (`LOW < 0.25`, `MODERATE 0.25–0.49`, `HIGH >= 0.50`).
* **Deep OCR & Document Forensics (`pipeline/ocr.py`, `pipeline/extractor.py`):** Primary **`nvidia/nemotron-parse`** with **`google/gemini-2.5-flash`** fallback for bilingual Arabic/French CNIBE + 5 supporting PDFs (200 DPI) + visual stamp/signature/reprint inspection.
* **Semantic Memory (`pipeline/rag.py`):** **ChromaDB** + **`all-MiniLM-L6-v2`** sentence embeddings (with `_LocalChunkStore` JSON fallback when offline/lightweight).
* **Local Speech (`audio/`):** Offline **Kokoro-ONNX** TTS (`kokoro-v1.0.onnx` + `voices-v1.0.bin`, 24 kHz) and **`faster-whisper`** STT (`base` model, `cpu`, `int8`).

---

## 3. How the Security System Works (Zero-Trust Architecture)

### 3.1 Core Rule: Never Trust a Client Boolean
The backend **never** accepts `{ "face_verified": true }` or `{ "authenticated": true }` from the mobile UI. Every biometric decision runs server-side against encrypted server state.

### 3.2 Cryptographic Primitives (`backend/security.py` & `pipeline/template_vault.py`)
1. **Biometric Vault (`AES-256-GCM`):**
   * Raw facial templates are L2-normalized vectors encrypted at rest in `data/vault/<user_id>.enc`.
   * Each save generates a fresh **96-bit (12-byte) random nonce** (`os.urandom(12)`).
   * Authenticated Associated Data (**AAD**) is set strictly to `user_id.encode("utf-8")` — moving or renaming one user's `.enc` file to another account immediately fails AEAD tag verification (`InvalidTag`).
   * Master key derives from `SHA-256(VAULT_MASTER_KEY)` in `.env` (or a generated 256-bit key in `runtime/vault_dev.key` in local dev).
2. **PIN Hashing (`PBKDF2-HMAC-SHA256`):**
   * User PINs are salted with 16 random bytes (`secrets.token_hex(16)`) and stretched over **120,000 iterations** of `PBKDF2-HMAC-SHA256`.
   * Verified in constant time via `hmac.compare_digest` (PIN is only a controlled login fallback and is never accepted alone to unlock lost/locked accounts).
3. **Transport TLS (`run_mobile_server.py`):**
   * Generates a 2048-bit RSA + SHA-256 self-signed X.509 certificate (`runtime/mobile_cert.pem` / `mobile_key.pem`) with Subject Alternative Names for `localhost`, `127.0.0.1`, and the host's LAN IPv4 addresses on port `8443`, enabling browser `getUserMedia()` camera/mic access cleanly.

### 3.3 Authentication, Device Binding & RBAC (`backend/routers/auth.py`, `backend/deps.py`, `backend/routers/admin.py`)
* **Customer Sessions:** Signed `HS256` JWT (`ttl=120 min`) binding `sub: user_id`, `type: "session"`, and `device_id`.
* **Device Session Revocation:** On every API call, `get_current_user` checks `user["is_locked"] == 0` **and** `payload["device_id"] == user["device_id"]`. Triggering **Lost Device Deactivation** (`POST /api/v1/auth/devices/deactivate`) sets `is_locked = 1`, `card_frozen = 1`, and `device_id = 'REVOKED'` — instantly invalidating stolen tokens.
* **Double Auth (Optional 2FA):** Supports `PIN + Face`, `PIN + 6-digit OTP`, or `Face + 6-digit OTP` backed by 5-minute single-use `auth_2fa_challenges` rows.
* **Compliance Officer RBAC (`/admin`):** Separate `HS256` admin token (`role: "admin"`, `type: "admin_session"`, `ttl=240 min`) validated via `get_current_admin` + constant-time `hmac.compare_digest` credential checks (`ADMIN_USERNAME` / `ADMIN_PASSWORD`). All served media enforces `resolved.relative_to(DATA_ROOT)` to prevent path traversal.

### 3.4 Zero-Trust Per-Transaction Biometric Token Flow (`backend/routers/biometric.py` & `payments.py`)
1. **Challenge Issuance (`POST /api/v1/biometric/challenge`):** Server computes exact transaction commitment:
   $$\text{tx\_hash} = \text{SHA-256}(\text{sender\_id} \mid \text{recipient\_id} \mid \text{amount\_dzd:.2f} \mid \text{tx\_type})$$
   Generates a random 16-byte `nonce`, picks an `active_cue`, and stores a 90-second single-use record in `biometric_challenges`.
2. **Live Verification (`POST /api/v1/biometric/verify`):** Decrypts `data/vault/<user_id>.enc`, runs `MiniFASNet` + multi-frame `verify_against_enrolled_embedding`, marks `used = 1` to block replay attacks, and mints a **90-second `tx_auth_token`** JWT containing `{sub, challenge_id, tx_hash, jti, type: "tx_auth"}`.
3. **Payment Enforcement (`POST /api/v1/payments/qr/pay`, `/p2p`, `/offline/sync`):**
   * Verifies `digital_id_status == "ACTIVE"` and `card_frozen == 0`.
   * Recomputes `expected_hash` server-side from actual transaction parameters and rejects the token if amount, recipient, user, or type was altered (`verify_tx_auth_token`).
   * Enforces **high-value OTP step-up** when `amount_dzd >= 20,000 DZD`.
   * Enforces daily spending limits (`daily_limit_dzd`) and idempotent `offline_seq` deduplication for offline queues, committing debit/credit + receipt JSON atomically in SQLite.

### 3.5 ID Card & 3-Way Onboarding Security Gates (`pipeline/id_card_video.py` & `evaluator.py`)
* **CNIBE Integrity:** Checks 18-digit NIN syntax + year-prefix cross-check, validates back-side 3-line TD1 MRZ with weighted `(7, 3, 1)` ICAO Doc 9303 check digits, and inspects visual tampering / screen-reprint anomalies.
* **3-Way Risk Score:** `0.40 * document_score + 0.40 * biometric_score + 0.20 * (0.75 * truth_score + 0.25 * expr_score)`.
  * Hard `REJECTED` on liveness failure, biometric mismatch, invalid MRZ checksum, or critical document anomaly (`score >= 75` with zero doc anomalies and `truth_score >= 0.65` yields `ACCEPTED`).

---

## 4. Where Data Is Stored & Exact Storage Format

All project state lives inside `bea_project/` under clean directory boundaries (and all sensitive data directories are excluded from Git via `.gitignore`):

| Storage Location | Format | Exact Contents Stored | Security / Privacy Control |
|---|---|---|---|
| **`data/bea.db`** | SQLite 3 relational database (`backend/database.py`) | **8 tables:** `users` (`pin_hash`, `pin_salt`, `digital_id_status`, `device_id`, `is_locked`, `card_frozen`, `daily_limit_dzd`), `wallets`, `onboarding_records` (ID/bio/KYC/interview JSON + verdict), `kyc_documents` (SHA-256 hash, structured fields, raw OCR, flags, anomalies), `biometric_challenges`, `auth_2fa_challenges`, `transactions` (with receipt JSON + `offline_seq`), `admin_audit_logs`. | No plaintext PINs (`PBKDF2`), no plaintext biometric vectors, immutable officer audit log per action. |
| **`data/vault/<user_id>.enc`** | Encrypted JSON envelope (`pipeline/template_vault.py`) | `version`, `alg: "AES-256-GCM"`, `model_name`, `dim: 512`, `nonce_b64`, and `ciphertext_b64` containing the normalized 512-d vector + enrollment metadata. | Encrypted at rest (`AES-256-GCM`), bound by AAD = `user_id`; un-decryptable without key + matching `user_id`. |
| **`data/id_cards/`** | PNG images | `<user_id>_front.png`, `<user_id>_back.png`, `<user_id>_front_bordered.png` (green bounding box overlay), `<user_id>_id_portrait.png` (isolated & upscaled ID photo), `<user_id>_selfie.png` (reference audit frame). | Served **only** to authenticated `role="admin"` officers via `/api/v1/admin/users/{id}/media/{kind}` with `DATA_ROOT` path-confinement. |
| **`data/kyc_docs/<user_id>/`** | PNGs + JSON cache | 200-DPI rasterized PDF pages + `doc_cache.json` keyed by SHA-256 file hash for instant OCR/visual reuse without reprocessing duplicate uploads. | Streamed page-by-page only behind Admin RBAC (`get_current_admin`). |
| **`data/tts_cache/`** | MP3 + JSON manifest | Pre-synthesized Kokoro interview audio (`intro.mp3`, `q1..q3.mp3`, `ack_1..3.mp3`) served via protected audio route. | User bearer auth required on `/api/v1/onboarding/interview-audio/{filename}`. |
| **`db/`** | ChromaDB (`./db`) / JSON fallback (`customer_<user_id>.json`) | Unified customer profile chunks (ID + biometrics metadata + KYC summaries + Q&A pairs) indexed with `all-MiniLM-L6-v2` embeddings for grounded truth checking. | Scoped per `customer_{user_id}` collection; isolated per applicant. |
| **`reports/` & `transcripts/`** | JSON files | `<user_id>_report.json` (weighted 3-way risk breakdown) and `<user_id>.json` (interviewer/applicant turn logs). | Mirrored into SQLite `onboarding_records` for admin cockpit queries. |
| **`runtime/`** | Keys, Certs & Model Cache | `vault_dev.key` (32-byte AES key fallback), `jwt_dev.key` (JWT signing secret fallback), `mobile_cert.pem` / `mobile_key.pem` (HTTPS TLS), `deepface_home/.deepface/weights/` (cached `.onnx` / `.pth` / `.h5` weights), `interview_state.json`. | Strictly gitignored; never committed or shipped with client assets. |
| **Client Browser Storage** | `localStorage` (`frontend/src/lib/api.ts`) | Bearer JWT (`session_token` or `admin_token`) and last used phone string. | Zero biometric embeddings, zero AES keys, and zero raw PINs stored in browser storage. |
