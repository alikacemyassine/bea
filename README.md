# BEA SECURE+ — Sovereign AI Biometric Mobile Banking & eKYC Platform

> **1st Place Winner — TECHNOCRAFT Hackathon (GDG ENSIA x Banque Exterieure d'Algerie - BEA)**  
> **Team:** Team NO HOPE (ENSIA — National Higher School of Artificial Intelligence)

**BEA SECURE+** is a full-stack remote digital identity, KYC forensics, and zero-trust mobile banking platform engineered for **Banque Exterieure d'Algerie (BEA)**.

Standard phone biometrics (`BiometricPrompt` / `FaceID` / `local_auth`) only confirm *who unlocked the device* — they cannot verify physical ID ownership, fail across the 10-year Algerian CNIBE age gap, and issue zero server-verifiable proof. **BEA SECURE+** replaces OS wrappers with an end-to-end, local-first AI biometric and cryptographic authorization pipeline.

---

## Key Capabilities

* **CNIBE Front/Back Forensics & Deep OCR:** OpenCV real-time quality gating (brightness `55..215`, Laplacian blur `>= 65`, specular glare `<= 3.5%`, 4-corner ISO ID-1 perspective warp), Arabic/French OCR via `nvidia/nemotron-parse` (+ `google/gemini-2.5-flash` fallback), 18-digit NIN syntax checks, ICAO Doc 9303 TD1 MRZ `(7,3,1)` check-digit math, and left-zone portrait isolation (`0..48%`, `YuNet -> RetinaFace -> OpenCV`) that ignores the CNIBE right-hand hologram ghost face.
* **Passive Anti-Spoofing & Age-Adaptive Matching:** Dual-scale `MiniFASNetV2 + MiniFASNetV1SE` presentation attack detection paired with randomized active cues (`blink`, `slight_head_turn`, `look_center`) and Top-K sharpness embedding fusion (`GhostFaceNet` `0.65` / `ArcFace` `0.68` + `Facenet512` `0.30`). When OCR dates indicate `< 18` at issuance or `>= 7` years card age, the router pairs full-face and upper-face **periocular (`top 55%`)** 512-d vectors with **Vision LLM forensic comparison** and routes borderline cases (`GRAY_ZONE_AGE_GAP`) to manual officer review.
* **5-Document Forensics & Multimodal Voice Interview:** Rasterizes 5 supporting PDFs (`residence`, `birth_s12`, `sonelgaz`, `work_payslip`, `kyc_form`) at 200 DPI, parses stacked two-column tables cleanly, inspects stamps/signatures/reprint anomalies, indexes customer profiles into **ChromaDB (`all-MiniLM-L6-v2`)**, drives 3 dossier-grounded `expected_fact` voice turns (`Kokoro-ONNX` + `faster-whisper`) with live facial stress telemetry (`DeepFace` 7-class FER), and computes a weighted **3-Way Risk Score (`40% Docs + 40% Biometrics + 20% Interview & Stress`)**.
* **Zero-Trust Security & Compliance Cockpit (`/admin`):** Stores L2-normalized 512-d templates inside **`AES-256-GCM`** envelopes (`data/vault/<user_id>.enc` with random 12-byte nonces and `user_id` AAD), hashes PINs with `PBKDF2-HMAC-SHA256` (`120k` iterations), never trusts client booleans, mints 90-second single-use `tx_auth_token` JWTs bound to `SHA-256(sender|recipient|amount|type)`, enforces OTP step-up at `>= 20,000 DZD`, supports card freeze & remote device revocation, and aligns audit controls with Algerian Laws **18-07**, **25-11**, **23-09**, and **26-02**.

---

## Divided System Architecture (Editable `.drawio` + Vector `.svg`)

All diagrams are authored cleanly in Draw.io (`docs/architecture/*.drawio`) alongside exported vector views:

### 1. Modular 4-Layer System & API Architecture
[![System Architecture](docs/architecture/01-system-architecture.svg)](docs/architecture/01-system-architecture.drawio)

### 2. CNIBE Forensics, Passive PAD & Age-Adaptive Biometric Pipeline
[![Biometric and Age-Gap Pipeline](docs/architecture/02-biometric-age-gap-pipeline.svg)](docs/architecture/02-biometric-age-gap-pipeline.drawio)

### 3. 5-Document KYC Forensics, RAG Interview & 3-Way Risk Engine
[![KYC and Multimodal Risk Engine](docs/architecture/03-kyc-multimodal-risk-pipeline.svg)](docs/architecture/03-kyc-multimodal-risk-pipeline.drawio)

### 4. Zero-Trust Biometric Challenge & Payment Sequence
[![Zero-Trust Payment Sequence](docs/architecture/04-zero-trust-payment-sequence.svg)](docs/architecture/04-zero-trust-payment-sequence.drawio)

For cryptographic details, model thresholds, and exact SQLite / filesystem layouts, see [docs/BIOMETRIC_SECURITY_AND_STORAGE.md](docs/BIOMETRIC_SECURITY_AND_STORAGE.md).

---

## Repository Structure

```text
bea/
├── README.md
├── requirements.txt
├── run_mobile_server.py               # HTTPS LAN server (:8443) for Mobile SPA & /admin
├── run_onboarding_cli.py              # CLI runner for headless onboarding pipeline tests
├── .env.example                       # Environment template (secrets never committed)
├── backend/                           # FastAPI API core, PBKDF2/JWT security, SQLite DB
│   └── routers/                       # Modular routers: auth, onboarding, biometric, wallet, payments, admin
├── pipeline/                          # AI CV, PAD, OCR, RAG, interview, vault & evaluator modules
├── audio/                             # Local Kokoro-ONNX (24kHz TTS) & faster-whisper (base int8 STT)
├── frontend/                          # React 18 + TypeScript + Vite + Tailwind Mobile App & /admin Portal
├── docs/
│   ├── BIOMETRIC_SECURITY_AND_STORAGE.md
│   └── architecture/                  # Divided editable .drawio diagrams + exported .svg views
├── demo/                              # Synthetic ID/KYC fixture generators & minimal test fixtures
└── tests/
    └── test_core_modules.py           # Automated 18-test verification suite (pytest)
```

---

## Quick Start

```bash
# 1. Configure environment variables (keep .env untracked)
cp .env.example .env

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Build React/Vite frontend bundle (Customer App + /admin Portal)
cd frontend && npm install && npm run build && cd ..

# 4. Launch HTTPS server (required by mobile browser camera/mic APIs)
python run_mobile_server.py
```

* **Customer Mobile App:** `https://127.0.0.1:8443/`  
  * Seeded active demo customer: Phone `0550000000` · PIN `1234` · Demo 2FA / High-Value OTP `123456`
* **Enterprise Compliance Admin Portal:** `https://127.0.0.1:8443/admin`  
  * Default credentials: `admin` / `bea-admin-2026` (configure via `ADMIN_USERNAME` / `ADMIN_PASSWORD`)

---

## Testing & Verification

```bash
# Run full automated backend, biometric, OCR, crypto & lifecycle test suite
python -m pytest -v tests/test_core_modules.py
```

*All demo accounts, mock CNIBE templates, and supporting KYC PDFs are 100% synthetic with zero real customer PII.*
