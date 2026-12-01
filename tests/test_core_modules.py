"""
Automated pytest suite covering all core BEA biometric, OCR/MRZ, encryption vault,
age-adaptive routing, 3-way evaluation, and FastAPI zero-trust payment endpoints.
"""
import base64
from datetime import date
import json
from pathlib import Path
import sys
import cv2
from cryptography.exceptions import InvalidTag
from fastapi.testclient import TestClient
import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from demo.generate_synthetic_bea import build_td1_mrz
from pipeline import age_gap_verifier, evaluator, extractor, id_card_video, name_matcher, template_vault
from backend.database import init_db
from backend.main import app


def _bgr_to_b64(img_bgr: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", img_bgr)
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


# ---------------------------------------------------------------------------
# 1. TD1 MRZ 7,3,1 Checksums & Algerian 18-Digit NIN Validation
# ---------------------------------------------------------------------------

def test_td1_mrz_valid_and_tamper_rejection():
    nin = "109960016045210008"
    lines = build_td1_mrz(
        doc_num="140892315",
        dob_yymmdd="960514",
        sex="M",
        expiry_yymmdd="340209",
        nin=nin,
        surname="BENALI",
        given="KARIM",
    )
    parsed = id_card_video.parse_and_verify_td1_mrz(lines)
    assert parsed["present"] is True
    assert parsed["valid"] is True
    assert parsed["issuing_country"] == "DZA"
    assert parsed["document_number"] == "140892315"
    assert parsed["date_of_birth"] == "1996-05-14"
    assert parsed["expiry_date"] == "2034-02-09"
    assert parsed["full_name"] == "KARIM BENALI"

    # Flip one digit in DOB on line 2 without recomputing check digits -> tamper caught
    tampered = [lines[0], "960515" + lines[1][6:], lines[2]]
    bad = id_card_video.parse_and_verify_td1_mrz(tampered)
    assert bad["valid"] is False
    assert bad["checks"]["date_of_birth"] is False
    assert bad["checks"]["composite"] is False

    # Vision OCR extra '<' in line 2 optional filler still aligns composite check digit cleanly
    extra_filler = [lines[0], lines[1][:-1] + "<" + lines[1][-1], lines[2]]
    recovered = id_card_video.parse_and_verify_td1_mrz(extra_filler)
    assert recovered["valid"] is True

    # Real CNIBE camera crops may trim pos-30 composite digit into '<' while primary checks pass
    cropped_cnibe = [
        "IDDZAD998877667<<<<<<<<<<<<<<<",
        "9403154M3403152DZA<<<<<<<<<<<<",
        "MANSOURI<<NADIR<<<<<<<<<<<<<<<",
    ]
    cnibe_res = id_card_video.parse_and_verify_td1_mrz(cropped_cnibe)
    assert cnibe_res["present"] is True
    assert cnibe_res["checks"]["document_number"] is True
    assert cnibe_res["checks"]["date_of_birth"] is True
    assert cnibe_res["checks"]["expiry_date"] is True
    assert cnibe_res["checks"]["composite"] is None
    assert cnibe_res["valid"] is True

    # Explicit wrong composite check digit must still be rejected
    wrong_comp = [lines[0], lines[1][:-1] + str((int(lines[1][-1]) + 1) % 10), lines[2]]
    assert id_card_video.parse_and_verify_td1_mrz(wrong_comp)["valid"] is False


def test_algerian_nin_format_validation():
    res_ok = id_card_video.validate_algerian_nin_format("109960016045210008", printed_dob="1996-05-14")
    assert res_ok["format_valid"] is True
    assert res_ok["inscription_year_hint"] == 1996
    assert res_ok["dob_year_consistent"] is True
    assert len(res_ok["nin"]) == 18

    res_bad_len = id_card_video.validate_algerian_nin_format("1234567890", printed_dob="1996-05-14")
    assert res_bad_len["format_valid"] is False

    res_bad_char = id_card_video.validate_algerian_nin_format("10996001604521000A")
    assert res_bad_char["format_valid"] is False


# ---------------------------------------------------------------------------
# 2. ID Card Quality Gate (Brightness, Blur, Glare, 4-Point Contour Warp)
# ---------------------------------------------------------------------------

def test_id_card_quality_gate_skewed_warp_and_rejects():
    gate = id_card_video.IDCardQualityGate()
    skewed_path = PROJECT_ROOT / "demo" / "synthetic_bea" / "cnibe_close_skewed.png"
    assert skewed_path.exists(), "Run demo/generate_synthetic_bea.py before tests"

    skewed = cv2.imread(str(skewed_path))
    res = gate.evaluate_frame(skewed, allow_full_frame=False)
    assert res["card_found"] is True
    assert res["warped_card"] is not None
    assert res["passed"] is True

    # Rounded / hand-held card edge fallback via minAreaRect + guide box aspect ratio
    gx1, gy1, gx2, gy2 = gate.guide_box_rect((720, 1280, 3))
    assert gx2 > gx1 and gy2 > gy1
    assert abs(((gx2 - gx1) / (gy2 - gy1)) - 1.586) < 0.05

    # Too dark -> fail brightness
    dark = np.full((400, 640, 3), 10, dtype=np.uint8)
    dark_res = gate.evaluate_frame(dark, allow_full_frame=True)
    assert dark_res["passed"] is False

    # Blurry -> fail sharpness
    flat = np.full((400, 640, 3), 150, dtype=np.uint8)
    blur_res = gate.evaluate_frame(flat, allow_full_frame=True)
    assert blur_res["passed"] is False

    # Overexposed white glare patch -> fail glare
    glare = cv2.imread(str(PROJECT_ROOT / "demo" / "synthetic_bea" / "cnibe_close_front.png"))
    glare[50:450, 100:800] = 255
    glare_res = gate.evaluate_frame(glare, allow_full_frame=True)
    assert glare_res["passed"] is False


def test_left_side_id_portrait_priority(monkeypatch, tmp_path: Path):
    from pipeline import face_biometrics

    card = np.full((300, 500, 3), 180, dtype=np.uint8)
    card_path = tmp_path / "card_front.png"
    cv2.imwrite(str(card_path), card)

    seen_widths = []

    def fake_detect(region_bgr, _backends):
        seen_widths.append(region_bgr.shape[1])
        return {"x": 40, "y": 60, "w": 80, "h": 100, "confidence": 0.95}, "yunet"

    monkeypatch.setattr(face_biometrics, "_detect_face_in_region", fake_detect)
    res = face_biometrics.extract_and_border_id_portrait(str(card_path), str(tmp_path), "u_left")
    assert res["found"] is True
    assert res["portrait_region"] == "left_side"
    assert seen_widths[0] == int(500 * 0.48)
    assert min(res["portrait_size"]["w"], res["portrait_size"]["h"]) >= 224


def test_audio_io_voice_blend_and_chunking():
    from pipeline import audio_io

    blend = audio_io.parse_voice_blend("af_heart:60, am_adam:40")
    assert len(blend) == 2
    assert blend[0][0] == "af_heart" and abs(blend[0][1] - 0.6) < 1e-6
    assert blend[1][0] == "am_adam" and abs(blend[1][1] - 0.4) < 1e-6

    chunks = audio_io.chunk_tts_text("Sentence one. Sentence two. Sentence three.", max_chars=28)
    assert len(chunks) >= 2 and all(len(c) <= 28 for c in chunks)


def test_pre_synthesized_mp3_interview_bundle(monkeypatch, tmp_path: Path):
    from pipeline import interview

    questions = [
        {"id": "iq1", "category": "birth_identity", "text": "Please confirm your date of birth."},
        {"id": "iq2", "category": "residence_context", "text": "What street do you live on?"},
    ]
    bundle = interview.prepare_interview_audio_bundle(
        user_id="u_karim",
        full_name="KARIM BENALI",
        questions=questions,
        audio_dir=tmp_path / "tts_cache",
        lang="en",
    )
    assert bundle["first_name"] == "Karim"
    assert Path(bundle["intro"]["mp3_path"]).exists()
    assert Path(bundle["questions"][0]["mp3_path"]).exists()
    assert "Thank you, Karim" in bundle["acks"][0]["text"]
    assert Path(bundle["acks"][0]["mp3_path"]).exists()

    played_clips = []
    monkeypatch.setattr(interview, "audio_available", lambda: True)
    monkeypatch.setattr(interview, "play_audio_file", lambda p: played_clips.append(Path(p).name))
    answers_iter = iter(["1996-05-14", "Didouche Mourad"])
    monkeypatch.setattr(interview, "listen", lambda timeout=45, **_kw: next(answers_iter))

    transcript = interview.run_identity_interview(
        user_id="u_karim",
        questions=questions,
        rag_context="Name: KARIM BENALI",
        use_real_audio=True,
        audio_bundle=bundle,
    )
    assert played_clips == ["intro.mp3", "q1.mp3", "ack_1.mp3", "q2.mp3", "ack_2.mp3"]
    assert len(transcript["turns"]) == 4


# ---------------------------------------------------------------------------
# 3. Bilingual Arabic & French NameMatcher
# ---------------------------------------------------------------------------

def test_bilingual_name_matcher():
    ok_fr, score_fr = name_matcher.match_names("BENALI Karim", "Karim Benali")
    assert ok_fr is True and score_fr >= 0.99

    ok_hyph, _ = name_matcher.match_names("Amina El-Mansouri", "AMINA EL MANSOURI")
    assert ok_hyph is True

    ok_ar, score_ar = name_matcher.match_names("مُحَمَّد أَحْمَد بن علي", "محمد احمد بن علي")
    assert ok_ar is True and score_ar >= 0.99

    mismatch, score_bad = name_matcher.match_names("Karim Benali", "Yacine Khelifi")
    assert mismatch is False and score_bad < 0.72


# ---------------------------------------------------------------------------
# 4. AES-256-GCM Encrypted Biometric Template Vault
# ---------------------------------------------------------------------------

def test_template_vault_aes256_gcm_roundtrip_and_tamper(tmp_path: Path):
    vault_dir = tmp_path / "vault"
    vec = np.arange(512, dtype=np.float32)
    vec = vec / np.linalg.norm(vec)

    enc_path = Path(template_vault.save_embedding("user_enc_1", vec, model_name="ArcFace", vault_dir=vault_dir))
    assert enc_path.exists()
    assert template_vault.has_enrolled_template("user_enc_1", vault_dir=vault_dir) is True

    loaded_vec, record = template_vault.load_embedding("user_enc_1", vault_dir=vault_dir)
    assert np.allclose(loaded_vec, vec, atol=1e-5)
    assert record["model_name"] == "ArcFace"

    # Tamper with ciphertext -> GCM authentication tag must fail
    envelope = json.loads(enc_path.read_text(encoding="utf-8"))
    raw_ct = bytearray(base64.b64decode(envelope["ciphertext_b64"]))
    raw_ct[0] ^= 0xFF
    envelope["ciphertext_b64"] = base64.b64encode(bytes(raw_ct)).decode("ascii")
    enc_path.write_text(json.dumps(envelope), encoding="utf-8")

    with pytest.raises(InvalidTag):
        template_vault.load_embedding("user_enc_1", vault_dir=vault_dir)

    assert template_vault.delete_embedding("user_enc_1", vault_dir=vault_dir) is True
    assert template_vault.has_enrolled_template("user_enc_1", vault_dir=vault_dir) is False


# ---------------------------------------------------------------------------
# 5. Age-Adaptive Routing (Similar Age vs 10-Yr Gap VLM vs Spoof Rejection)
# ---------------------------------------------------------------------------

def test_age_metadata_and_adaptive_routing(monkeypatch, tmp_path: Path):
    ref_today = date(2026, 11, 26)
    sim = age_gap_verifier.compute_age_metadata("1996-05-14", "2024-02-10", today=ref_today)
    assert sim["regime"] == "SIMILAR_AGE"

    youth = age_gap_verifier.compute_age_metadata("2001-09-22", "2015-06-15", today=ref_today)
    assert youth["regime"] == "YOUTH_TO_ADULT"
    assert youth["age_at_issue_years"] < 18.0

    aged = age_gap_verifier.compute_age_metadata("1970-01-01", "2016-01-01", today=ref_today)
    assert aged["regime"] == "AGED_ADULT"

    dummy_portrait = tmp_path / "portrait.png"
    dummy_img = np.zeros((160, 160, 3), dtype=np.uint8)
    cv2.imwrite(str(dummy_portrait), dummy_img)

    monkeypatch.setattr(
        age_gap_verifier,
        "extract_and_border_id_portrait",
        lambda *_a, **_kw: {"found": True, "portrait_path": str(dummy_portrait)},
    )

    vlm_called = {"count": 0}

    def fake_vlm(*_a, **_kw):
        vlm_called["count"] += 1
        return {
            "same_person_likely": True,
            "confidence": 0.84,
            "provider": "openrouter_vlm",
            "reasoning": "Consistent interpupillary spacing and nasal bridge.",
        }

    monkeypatch.setattr(age_gap_verifier, "vision_llm_age_gap_compare", fake_vlm)

    # Case A: Similar Age -> ML alone, VLM NOT invoked
    monkeypatch.setattr(
        age_gap_verifier,
        "verify_similar_age",
        lambda **_kw: {
            "status": "MATCH",
            "liveness_passed": True,
            "liveness_score": 0.96,
            "cosine_distance": 0.28,
            "cosine_similarity": 0.72,
            "periocular_cosine_distance": 0.25,
            "adult_embedding": np.ones(512, dtype=np.float32) * 0.04,
        },
    )
    res_sim = age_gap_verifier.verify_id_vs_selfie_age_adaptive(
        "u1", "front.png", [dummy_img], "1996-05-14", "2024-02-10", output_dir=str(tmp_path)
    )
    assert res_sim["verified_status"] == "MATCH"
    assert res_sim["mode"] == "ml_similar_age"
    assert vlm_called["count"] == 0

    # Case B: 10-Yr Child-to-Adult Gap + Gray ML distance -> invokes VLM -> GRAY_ZONE_AGE_GAP
    monkeypatch.setattr(
        age_gap_verifier,
        "verify_similar_age",
        lambda **_kw: {
            "status": "GRAY_ZONE",
            "liveness_passed": True,
            "liveness_score": 0.93,
            "cosine_distance": 0.71,
            "cosine_similarity": 0.29,
            "periocular_cosine_distance": 0.58,
            "adult_embedding": np.ones(512, dtype=np.float32) * 0.04,
        },
    )
    res_gap = age_gap_verifier.verify_id_vs_selfie_age_adaptive(
        "u2", "front.png", [dummy_img], "2001-09-22", "2015-06-15", output_dir=str(tmp_path)
    )
    assert vlm_called["count"] == 1
    assert res_gap["verified_status"] == "GRAY_ZONE_AGE_GAP"
    assert res_gap["mode"] == "age_gap_vlm_hybrid"

    # Case C: Anti-spoofing blocks photo/screen attack before age matching
    monkeypatch.setattr(
        age_gap_verifier,
        "verify_similar_age",
        lambda **_kw: {"status": "SPOOF_REJECTED", "liveness_passed": False, "liveness_score": 0.12},
    )
    res_spoof = age_gap_verifier.verify_id_vs_selfie_age_adaptive(
        "u3", "front.png", [dummy_img], "1996-05-14", "2024-02-10", output_dir=str(tmp_path)
    )
    assert res_spoof["verified_status"] == "SPOOF_REJECTED"
    assert res_spoof["liveness_passed"] is False


# ---------------------------------------------------------------------------
# 6. 3-Way Onboarding Evaluator Verdicts
# ---------------------------------------------------------------------------

def test_evaluator_three_way_verdicts(tmp_path: Path):
    clean_id = {
        "card_looks_authentic": True,
        "nin_validation": {"format_valid": True},
        "mrz_valid": True,
        "anomalies": [],
    }
    clean_kyc = {
        "declared_name_match": True,
        "document_flags": ["stamp_present", "signature_visible"],
        "anomalies": [],
    }

    r_accept = evaluator.evaluate_bea_onboarding(
        "u_acc", clean_id, clean_kyc,
        {"verified_status": "MATCH", "liveness_passed": True, "cosine_similarity": 0.82},
        {"truth_score": 0.92, "red_flags": []},
        reports_dir=str(tmp_path),
    )
    assert r_accept["verdict"] == "ACCEPTED"

    r_review = evaluator.evaluate_bea_onboarding(
        "u_rev", clean_id, clean_kyc,
        {"verified_status": "GRAY_ZONE_AGE_GAP", "liveness_passed": True, "vlm_forensics": {"confidence": 0.85}},
        {"truth_score": 0.85, "red_flags": []},
        reports_dir=str(tmp_path),
    )
    assert r_review["verdict"] == "NEEDS_MANUAL_REVIEW"

    bad_id = {**clean_id, "mrz_valid": False, "anomalies": ["invalid_mrz_checksum"]}
    r_reject = evaluator.evaluate_bea_onboarding(
        "u_rej", bad_id, clean_kyc,
        {"verified_status": "MATCH", "liveness_passed": True, "cosine_similarity": 0.9},
        {"truth_score": 1.0, "red_flags": []},
        reports_dir=str(tmp_path),
    )
    assert r_reject["verdict"] == "REJECTED"


# ---------------------------------------------------------------------------
# 7. FastAPI End-to-End: Onboarding + Biometric Challenge + Zero-Trust Payments
# ---------------------------------------------------------------------------

def test_fastapi_zero_trust_banking_flow(monkeypatch, tmp_path: Path):
    db_file = tmp_path / "bea_test.db"
    vault_dir = tmp_path / "vault"
    monkeypatch.setenv("BEA_DB_PATH", str(db_file))
    monkeypatch.setenv("BEA_VAULT_DIR", str(vault_dir))
    init_db(str(db_file))

    from backend.routers import auth, biometric, onboarding

    monkeypatch.setattr(onboarding, "PROJECT_ROOT", tmp_path)

    fixed_vec = np.ones(512, dtype=np.float32)
    fixed_vec /= np.linalg.norm(fixed_vec)

    # Mock heavy ML / External API calls in onboarding & biometric endpoints
    monkeypatch.setattr(
        onboarding,
        "extract_id_card_front_back",
        lambda _f, _b: {
            "card_looks_authentic": True,
            "full_name_latin": "KARIM BENALI",
            "full_name_arabic": None,
            "nin": "109960016045210008",
            "nin_validation": {"format_valid": True},
            "date_of_birth": "1996-05-14",
            "issue_date": "2024-02-10",
            "expiry_date": "2034-02-09",
            "mrz_valid": True,
            "anomalies": [],
        },
    )
    monkeypatch.setattr(
        onboarding,
        "verify_id_vs_selfie_age_adaptive",
        lambda **_kw: {
            "verified_status": "MATCH",
            "mode": "ml_similar_age",
            "liveness_passed": True,
            "liveness_score": 0.95,
            "cosine_distance": 0.22,
            "cosine_similarity": 0.78,
            "age_metadata": {"regime": "SIMILAR_AGE"},
            "adult_embedding": fixed_vec,
        },
    )
    monkeypatch.setattr(onboarding, "pdf_to_images", lambda _p, _u, _d: [])
    monkeypatch.setattr(onboarding, "run_ocr", lambda _imgs: "KARIM BENALI 16 Rue Didouche Mourad")
    monkeypatch.setattr(
        onboarding,
        "extract_kyc_profile",
        lambda **_kw: {
            "declared_name_match": True,
            "document_flags": ["stamp_present", "signature_visible"],
            "documents_valid": True,
            "anomalies": [],
        },
    )
    monkeypatch.setattr(onboarding, "visual_check_documents", lambda *_a: None)
    monkeypatch.setattr(
        onboarding,
        "generate_identity_questions",
        lambda *_a, **_kw: [{"id": "iq1", "category": "address", "text": "Confirm your residential address."}],
    )
    monkeypatch.setattr(onboarding, "ingest_customer_dossier", lambda *_a, **_kw: None)
    monkeypatch.setattr(onboarding, "get_customer_context", lambda _u: "Name: KARIM BENALI")
    monkeypatch.setattr(
        onboarding,
        "run_identity_interview",
        lambda **_kw: {"turns": [{"question": "Confirm address", "answer": "16 Rue Didouche Mourad"}]},
    )
    monkeypatch.setattr(
        onboarding,
        "grade_identity_answers",
        lambda *_a: {"truth_score": 0.95, "assessment": "truthful", "red_flags": []},
    )

    bio_ok = lambda **_kw: {"verified": True, "cosine_similarity": 0.88, "liveness_score": 0.96}
    monkeypatch.setattr(biometric, "verify_against_enrolled_embedding", bio_ok)
    monkeypatch.setattr(auth, "verify_against_enrolled_embedding", bio_ok)

    client = TestClient(app)

    # 1. Register payer & recipient
    reg_karim = client.post("/api/v1/auth/register", json={
        "full_name": "KARIM BENALI", "phone": "0550112233", "pin": "1234",
    })
    assert reg_karim.status_code == 200
    karim_id = reg_karim.json()["user_id"]
    karim_hdr = {"Authorization": f"Bearer {reg_karim.json()['session_token']}"}

    reg_meriem = client.post("/api/v1/auth/register", json={
        "full_name": "MERIEM HADDAD", "phone": "0550998877", "pin": "5678",
    })
    assert reg_meriem.status_code == 200
    meriem_id = reg_meriem.json()["user_id"]
    meriem_hdr = {"Authorization": f"Bearer {reg_meriem.json()['session_token']}"}

    # Payments blocked before Digital Identity becomes ACTIVE
    card_img = cv2.imread(str(PROJECT_ROOT / "demo" / "synthetic_bea" / "cnibe_close_front.png"))
    card_b64 = _bgr_to_b64(card_img)
    selfie_b64 = _bgr_to_b64(cv2.imread(str(PROJECT_ROOT / "demo" / "synthetic_bea" / "selfie_synthetic.png")))

    # 2. Onboarding 4 steps
    r_id = client.post("/api/v1/onboarding/id-card", headers=karim_hdr, json={
        "front_b64": card_b64, "back_b64": card_b64, "allow_full_frame": True,
    })
    assert r_id.status_code == 200 and r_id.json()["card_looks_authentic"] is True

    r_face = client.post("/api/v1/onboarding/face-match", headers=karim_hdr, json={
        "selfie_frames_b64": [selfie_b64], "anti_spoofing": True,
    })
    assert r_face.status_code == 200 and r_face.json()["verified_status"] == "MATCH"

    r_kyc = client.post("/api/v1/onboarding/kyc-dossier", headers=karim_hdr, json={
        "doc_images_b64": [card_b64], "declared_address": "16 Rue Didouche Mourad, Alger",
    })
    assert r_kyc.status_code == 200 and len(r_kyc.json()["minimum_identity_questions"]) >= 1
    assert r_kyc.json()["audio_clips"]["intro_url"] == "/api/v1/onboarding/interview-audio/intro.mp3"
    clip_resp = client.get("/api/v1/onboarding/interview-audio/intro.mp3", headers=karim_hdr)
    assert clip_resp.status_code == 200 and clip_resp.headers["content-type"].startswith("audio/mpeg")

    r_truth = client.post("/api/v1/onboarding/truth-check", headers=karim_hdr, json={
        "answers": ["16 Rue Didouche Mourad, Alger"],
    })
    assert r_truth.status_code == 200
    assert r_truth.json()["digital_id_status"] == "ACTIVE"

    # 3. Face login works once Digital ID template is enrolled
    r_face_login = client.post("/api/v1/auth/login/face", json={
        "phone": "0550112233", "frames_b64": [selfie_b64],
    })
    assert r_face_login.status_code == 200 and r_face_login.json()["auth_method"] == "ai_face"

    # 4. Zero-Trust guard: forged tx_auth_token is rejected (401)
    bad_pay = client.post("/api/v1/payments/qr/pay", headers=karim_hdr, json={
        "recipient_id": meriem_id, "amount_dzd": 1500.0, "tx_auth_token": "forged.jwt.token",
    })
    assert bad_pay.status_code == 401

    # 5. Challenge -> Verify -> Valid QR Payment
    chg = client.post("/api/v1/biometric/challenge", headers=karim_hdr, json={
        "recipient_id": meriem_id, "amount_dzd": 1500.0, "tx_type": "qr_pay",
    })
    assert chg.status_code == 200
    chg_data = chg.json()

    ver = client.post("/api/v1/biometric/verify", headers=karim_hdr, json={
        "challenge_id": chg_data["challenge_id"], "nonce": chg_data["nonce"], "frames_b64": [selfie_b64],
    })
    assert ver.status_code == 200
    tx_token = ver.json()["tx_auth_token"]

    # Replay of same challenge_id is rejected
    replay = client.post("/api/v1/biometric/verify", headers=karim_hdr, json={
        "challenge_id": chg_data["challenge_id"], "nonce": chg_data["nonce"], "frames_b64": [selfie_b64],
    })
    assert replay.status_code == 400

    # Token bound to 1500.0 DZD cannot be misused for 5000.0 DZD (tx_hash binding!)
    tampered_amt = client.post("/api/v1/payments/qr/pay", headers=karim_hdr, json={
        "recipient_id": meriem_id, "amount_dzd": 5000.0, "tx_auth_token": tx_token,
    })
    assert tampered_amt.status_code == 401

    # Exact authorized payment succeeds
    pay_ok = client.post("/api/v1/payments/qr/pay", headers=karim_hdr, json={
        "recipient_id": meriem_id, "amount_dzd": 1500.0, "tx_auth_token": tx_token,
    })
    assert pay_ok.status_code == 200
    assert pay_ok.json()["balance_dzd"] == 48500.0

    # Recipient credited & receipt exists
    m_bal = client.get("/api/v1/wallet/balance", headers=meriem_hdr)
    assert m_bal.json()["balance_dzd"] == 51500.0
    tx_id = pay_ok.json()["tx_id"]
    rec_resp = client.get(f"/api/v1/wallet/transactions/{tx_id}/receipt", headers=karim_hdr)
    assert rec_resp.status_code == 200 and rec_resp.json()["receipt"]["amount_dzd"] == 1500.0

    # 6. High-value >= 20000 DZD requires OTP
    chg_hv = client.post("/api/v1/biometric/challenge", headers=karim_hdr, json={
        "recipient_id": meriem_id, "amount_dzd": 25000.0, "tx_type": "p2p",
    }).json()
    hv_tok = client.post("/api/v1/biometric/verify", headers=karim_hdr, json={
        "challenge_id": chg_hv["challenge_id"], "nonce": chg_hv["nonce"], "frames_b64": [selfie_b64],
    }).json()["tx_auth_token"]

    no_otp = client.post("/api/v1/payments/p2p", headers=karim_hdr, json={
        "recipient_id": meriem_id, "amount_dzd": 25000.0, "tx_auth_token": hv_tok,
    })
    assert no_otp.status_code == 403

    with_otp = client.post("/api/v1/payments/p2p", headers=karim_hdr, json={
        "recipient_id": meriem_id, "amount_dzd": 25000.0, "tx_auth_token": hv_tok, "otp_code": "123456",
    })
    assert with_otp.status_code == 200 and with_otp.json()["balance_dzd"] == 23500.0

    # 7. Card freeze blocks payment
    frz = client.post("/api/v1/wallet/card-controls", headers=karim_hdr, json={"card_frozen": True})
    assert frz.status_code == 200 and frz.json()["card_frozen"] is True
    frozen_pay = client.post("/api/v1/payments/qr/pay", headers=karim_hdr, json={
        "recipient_id": meriem_id, "amount_dzd": 1500.0, "tx_auth_token": tx_token,
    })
    assert frozen_pay.status_code == 403

    # 8. Admin RBAC review endpoint & Lost-device remote deactivation
    unauth_q = client.get("/api/v1/admin/review?verdict=ALL")
    assert unauth_q.status_code == 401
    user_q = client.get("/api/v1/admin/review?verdict=ALL", headers=karim_hdr)
    assert user_q.status_code == 403
    adm_login = client.post("/api/v1/admin/login", json={"username": "admin", "password": "bea-admin-2026"})
    assert adm_login.status_code == 200 and adm_login.json()["role"] == "admin"
    adm_hdr = {"Authorization": f"Bearer {adm_login.json()['session_token']}"}
    admin_q = client.get("/api/v1/admin/review?verdict=ALL", headers=adm_hdr)
    assert admin_q.status_code == 200 and admin_q.json()["count"] >= 1

    deact = client.post("/api/v1/auth/devices/deactivate", headers=karim_hdr)
    assert deact.status_code == 200
    locked_bal = client.get("/api/v1/wallet/balance", headers=karim_hdr)
    assert locked_bal.status_code == 403

    # 9. Mobile Phone Camera Lab HTML route & live frame check work cleanly
    mob_page = client.get("/mobile")
    assert mob_page.status_code == 200 and "BEA Biometric KYC" in mob_page.text

    _, jpg_buf = cv2.imencode(".jpg", card_img)
    chk_resp = client.post(
        "/api/v1/mobile-demo/check-frame",
        data={"mode": "card", "side": "front"},
        files={"frame": ("card.jpg", jpg_buf.tobytes(), "image/jpeg")},
    )
    assert chk_resp.status_code == 200 and chk_resp.json()["passed"] is True

    # 10. Mobile Voice Bundle + Real French Whisper Transcription endpoint
    fr_intro = PROJECT_ROOT / "data" / "tts_cache" / "karim_demo_fr" / "intro.mp3"
    assert fr_intro.exists()
    vb_resp = client.get("/api/v1/mobile-demo/voice-bundle/karim_demo_fr")
    assert vb_resp.status_code == 200 and vb_resp.json()["lang"] == "fr"
    mp3_resp = client.get("/api/v1/mobile-demo/voice-bundle/karim_demo_fr/intro.mp3")
    assert mp3_resp.status_code == 200 and mp3_resp.headers["content-type"].startswith("audio/mpeg")

    stt_resp = client.post(
        "/api/v1/mobile-demo/stt/transcribe",
        data={"language": "fr"},
        files={"audio": ("intro.mp3", fr_intro.read_bytes(), "audio/mpeg")},
    )
    assert stt_resp.status_code == 200
    stt_json = stt_resp.json()
    assert stt_json["language"] == "fr" and "karim" in stt_json["text"].lower()


def test_double_auth_2fa_signin_flow(tmp_path: Path, monkeypatch):
    """Sign-in with require_2fa enforces PIN + OTP, PIN + Face, and Face + OTP before issuing JWT."""
    import cv2
    from fastapi.testclient import TestClient
    import numpy as np
    from backend.main import app
    from backend.routers import auth
    from pipeline.template_vault import save_embedding

    monkeypatch.setenv("BEA_DB_PATH", str(tmp_path / "2fa_test.db"))
    monkeypatch.setenv("BEA_VAULT_DIR", str(tmp_path / "vault_2fa"))

    selfie_path = PROJECT_ROOT / "demo" / "synthetic_bea" / "selfie_synthetic.png"
    _, buf = cv2.imencode(".png", cv2.imread(str(selfie_path)))
    import base64
    selfie_b64 = base64.b64encode(buf.tobytes()).decode("ascii")

    monkeypatch.setattr(
        auth,
        "verify_against_enrolled_embedding",
        lambda **_kw: {"verified": True, "cosine_similarity": 0.91, "liveness_score": 0.98},
    )

    client = TestClient(app)
    reg = client.post("/api/v1/auth/register", json={"full_name": "NADIR 2FA", "phone": "0550223344", "pin": "4321"})
    assert reg.status_code == 200
    uid = reg.json()["user_id"]
    save_embedding(uid, np.ones(512, dtype=np.float32), model_name="ArcFace")

    # 1. PIN login with require_2fa returns challenge with NO session_token yet
    step1 = client.post("/api/v1/auth/login/pin", json={"phone": "0550223344", "pin": "4321", "require_2fa": True})
    assert step1.status_code == 200
    s1 = step1.json()
    assert s1["requires_2fa"] is True and s1["session_token"] is None
    cid = s1["challenge_id"]

    # Wrong OTP rejected (401)
    bad_otp = client.post("/api/v1/auth/login/2fa/verify", json={"challenge_id": cid, "method": "otp", "otp_code": "999999"})
    assert bad_otp.status_code == 401

    # Valid OTP issues real JWT & marks challenge used
    good_otp = client.post("/api/v1/auth/login/2fa/verify", json={"challenge_id": cid, "method": "otp", "otp_code": "123456"})
    assert good_otp.status_code == 200
    g = good_otp.json()
    assert g["auth_method"] == "pin+otp" and g["session_token"]
    bal = client.get("/api/v1/wallet/balance", headers={"Authorization": f"Bearer {g['session_token']}"})
    assert bal.status_code == 200 and bal.json()["balance_dzd"] == 50000.0

    # Replay fails (400)
    replay = client.post("/api/v1/auth/login/2fa/verify", json={"challenge_id": cid, "method": "otp", "otp_code": "123456"})
    assert replay.status_code == 400

    # 2. PIN -> Face 2FA works
    step1_face = client.post("/api/v1/auth/login/pin", json={"phone": "0550223344", "pin": "4321", "require_2fa": True}).json()
    step2_face = client.post("/api/v1/auth/login/2fa/verify", json={
        "challenge_id": step1_face["challenge_id"], "method": "face", "frames_b64": [selfie_b64],
    })
    assert step2_face.status_code == 200 and step2_face.json()["auth_method"] == "pin+face"

    # 3. Face -> OTP 2FA works (and refuses Face+Face)
    f_step1 = client.post("/api/v1/auth/login/face", json={
        "phone": "0550223344", "frames_b64": [selfie_b64], "require_2fa": True,
    }).json()
    assert f_step1["requires_2fa"] is True and f_step1["session_token"] is None
    same_factor = client.post("/api/v1/auth/login/2fa/verify", json={
        "challenge_id": f_step1["challenge_id"], "method": "face", "frames_b64": [selfie_b64],
    })
    assert same_factor.status_code == 400
    f_step2 = client.post("/api/v1/auth/login/2fa/verify", json={
        "challenge_id": f_step1["challenge_id"], "method": "otp", "otp_code": "123456",
    })
    assert f_step2.status_code == 200 and f_step2.json()["auth_method"] == "ai_face+otp"


def test_kyc_per_doc_instant_ocr_and_cache_reuse(tmp_path: Path, monkeypatch):
    """Per-document Deep OCR executes once on upload and is reused via cached_hashes at dossier submit."""
    import cv2
    import numpy as np
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.routers import onboarding

    monkeypatch.setenv("BEA_DB_PATH", str(tmp_path / "cache_test.db"))
    monkeypatch.setenv("BEA_SKIP_TTS_CACHE", "1")
    monkeypatch.setattr(onboarding, "PROJECT_ROOT", tmp_path)

    sample_pdf_dir = tmp_path / "pdfs"
    sample_pdf_dir.mkdir(parents=True, exist_ok=True)
    dummy_pdf = sample_pdf_dir / "residence.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4\n%fake-residence-pdf-bytes\n")
    monkeypatch.setattr(onboarding, "SAMPLE_PDF_DOCS", {"residence": dummy_pdf})

    calls = {"pdf_to_images": 0, "run_ocr": 0, "visual_check": 0}

    def fake_pdf_to_images(pdf_paths, subject_id, out_dir):
        calls["pdf_to_images"] += 1
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        p = Path(out_dir) / "page_0.png"
        cv2.imwrite(str(p), np.full((80, 80, 3), 200, dtype=np.uint8))
        return [{"doc_name": "residence", "pages": [str(p)]}]

    def fake_run_ocr(image_paths):
        calls["run_ocr"] += 1
        return "MANSOURI NADIR 16 Rue Didouche Mourad"

    def fake_visual(image_paths, profile):
        calls["visual_check"] += 1
        profile["document_flags"] = ["stamp_present", "signature_visible"]
        profile["anomalies"] = []
        return {}

    monkeypatch.setattr(onboarding, "pdf_to_images", fake_pdf_to_images)
    monkeypatch.setattr(onboarding, "run_ocr", fake_run_ocr)
    monkeypatch.setattr(onboarding, "visual_check_documents", fake_visual)
    monkeypatch.setattr(
        onboarding,
        "extract_kyc_profile",
        lambda **_kw: {"declared_name_match": True, "ocr_text_seen": _kw.get("ocr_text", ""), "anomalies": []},
    )
    monkeypatch.setattr(onboarding, "generate_identity_questions", lambda *_a, **_kw: [{"id": "iq1", "text": "Confirm?"}])
    monkeypatch.setattr(onboarding, "ingest_customer_dossier", lambda *_a, **_kw: None)

    client = TestClient(app)
    reg = client.post("/api/v1/auth/register", json={"full_name": "NADIR MANSOURI", "phone": "0550334455", "pin": "1234"})
    assert reg.status_code == 200
    uid = reg.json()["user_id"]
    hdr = {"Authorization": f"Bearer {reg.json()['session_token']}"}

    # Seed required id_card + biometric prerequisite directly in SQLite
    from backend.database import upsert_onboarding
    upsert_onboarding(uid, id_card_json={"date_of_birth": "1994-03-15"}, biometric_json={"verified_status": "MATCH"})

    # 1. Immediate single-doc processing triggers Deep OCR + Visual Check right away
    r_one = client.post(
        "/api/v1/onboarding/kyc-doc/process",
        headers=hdr,
        data={"slot_id": "residence", "sample_key": "residence"},
    )
    assert r_one.status_code == 200, r_one.text
    one = r_one.json()
    assert one["status"] == "ready"
    assert one["cached"] is False
    assert calls == {"pdf_to_images": 1, "run_ocr": 1, "visual_check": 1}

    # 2. Final dossier upload with cached_hashes skips re-OCR and re-visual completely
    r_up = client.post(
        "/api/v1/onboarding/kyc-dossier/upload",
        headers=hdr,
        data={
            "cached_hashes": one["file_hash"],
            "declared_address": "16 Rue Didouche Mourad",
            "lang": "fr",
        },
    )
    assert r_up.status_code == 200, r_up.text
    assert calls == {"pdf_to_images": 1, "run_ocr": 1, "visual_check": 1}
    assert "MANSOURI NADIR" in r_up.json()["kyc_profile"]["ocr_text_seen"]


def test_confirmed_id_lock_and_selfie_check_frame(tmp_path, monkeypatch):
    """Confirmed ACTIVE Digital ID locks re-verification with 409, and /check-frame supports mode='selfie'."""
    from fastapi.testclient import TestClient
    import cv2
    import numpy as np
    from backend import database
    from backend.main import app

    monkeypatch.setenv("BEA_DB_PATH", str(tmp_path / "confirmed_lock.db"))
    monkeypatch.setenv("BEA_SKIP_TTS_CACHE", "1")
    database.init_db()

    client = TestClient(app)

    # 1. Verify /check-frame accepts mode='selfie' cleanly (not treating it as ID card)
    blank = np.full((180, 180, 3), 210, dtype=np.uint8)
    ok_enc, buf = cv2.imencode(".jpg", blank)
    assert ok_enc
    r_chk = client.post(
        "/api/v1/mobile-demo/check-frame",
        files={"frame": ("selfie.jpg", buf.tobytes(), "image/jpeg")},
        data={"mode": "selfie", "side": "front"},
    )
    assert r_chk.status_code == 200, r_chk.text
    chk = r_chk.json()
    assert chk["mode"] == "selfie"
    assert "face_found" in chk

    # 2. Register and check incomplete onboarding status before ACTIVE
    reg = client.post(
        "/api/v1/auth/register",
        json={"full_name": "NADIR MANSOURI", "phone": "0550998877", "pin": "1234"},
    )
    assert reg.status_code == 200
    uid = reg.json()["user_id"]
    hdr = {"Authorization": f"Bearer {reg.json()['session_token']}"}

    database.upsert_onboarding(
        uid,
        id_card_json={"full_name": "NADIR MANSOURI", "nin": "109940016033440002", "date_of_birth": "1994-03-15", "mrz_valid": True},
    )
    st_pending = client.get("/api/v1/onboarding/status", headers=hdr)
    assert st_pending.status_code == 200
    assert st_pending.json()["id_confirmed"] is True
    assert st_pending.json()["next_step"] == "face-verify"
    assert st_pending.json()["id_summary"]["nin"] == "109940016033440002"

    # 3. Promote Digital ID to ACTIVE and verify re-onboarding endpoints return 409 Conflict
    with database.get_conn() as conn:
        conn.execute("UPDATE users SET digital_id_status = 'ACTIVE' WHERE user_id = ?", (uid,))
    st_active = client.get("/api/v1/onboarding/status", headers=hdr)
    assert st_active.status_code == 200
    assert st_active.json()["digital_id_status"] == "ACTIVE"
    assert st_active.json()["id_confirmed"] is True
    assert st_active.json()["next_step"] == "home"

    r_re_id = client.post(
        "/api/v1/onboarding/id-card",
        headers=hdr,
        json={"front_b64": "dummy", "back_b64": "dummy"},
    )
    assert r_re_id.status_code == 409

    r_re_face = client.post(
        "/api/v1/onboarding/face-match",
        headers=hdr,
        json={"selfie_frames_b64": ["dummy"]},
    )
    assert r_re_face.status_code == 409


def test_extractor_reconciles_name_order_and_address_tokens():
    """Deterministic reconciliation fixes false LLM case/order/address-format rejections."""
    from pipeline.extractor import _reconcile_kyc_profile

    profile = {
        "full_name": "MANSOURI NADIR",
        "declared_name_match": False,
        "address": "22 Rue des Freres Bouadou, 16030 El Biar, Alger",
        "address_match": False,
        "anomalies": [
            "Declared full name 'Nadir mansouri' does not exactly match 'MANSOURI NADIR' (case and order mismatch).",
            "Declared address '22 Rue Bouadou, El Biar, Alger' incomplete compared to documents.",
        ],
    }
    out = _reconcile_kyc_profile(
        profile,
        declared_name="Nadir mansouri",
        declared_address="22 Rue Bouadou, El Biar, Alger",
        ocr_text="Adresse: 22 Rue des Freres Bouadou, 16030 El Biar, Alger",
    )
    assert out["declared_name_match"] is True
    assert out["address_match"] is True
    assert out["anomalies"] == []



def test_per_document_ocr_expression_fairness_and_admin_lifecycle(monkeypatch, tmp_path):
    """Verify per-doc OCR persistence, expression fairness guardrail, RBAC, and admin account lock/activate lifecycle."""
    import shutil
    from unittest.mock import patch
    import cv2
    import numpy as np
    from fastapi.testclient import TestClient

    from backend import database
    from backend.main import app
    from pipeline.evaluator import evaluate_bea_onboarding
    from pipeline.expression import summarize_emotion_counts
    from pipeline.extractor import extract_single_document_fields

    # 1. Per-document deterministic extraction for Algerian KYC slots
    doc_type_res, res_fields = extract_single_document_fields(
        "residence",
        "Commune de El Biar - Wilaya d'Alger\nCertificat de Residence\nNom et Prenom : MANSOURI NADIR\nAdresse : 22 Rue des Freres Bouadou, El Biar, Alger\nFait a El Biar le : 15/11/2026",
    )
    assert doc_type_res == "proof_of_address"
    assert "El Biar" in res_fields.get("address", "")

    doc_type_work, work_fields = extract_single_document_fields(
        "work_payslip",
        "ATTESTATION DE TRAVAIL ET FICHE DE PAIE\nEmployeur : Algeria Digital Corp\nPoste occupe : Software Engineer\nSalaire Net : 145000 DZD",
    )
    assert doc_type_work == "employment_and_payslip"
    assert "Algeria Digital Corp" in work_fields.get("employer_name", "")
    assert "145000" in work_fields.get("net_salary_dzd", "")

    # 2. Expression telemetry summary + fairness nervousness guardrail
    expr_agg = summarize_emotion_counts(["fear", "fear", "sad", "neutral"], total_frames=4)
    assert expr_agg["stress_level"] == "HIGH"
    assert expr_agg["stress_ratio"] == 0.5

    base_id = {"card_looks_authentic": True, "nin_validation": {"format_valid": True}, "mrz_valid": True, "anomalies": []}
    base_kyc = {"declared_name_match": True, "address_match": True, "document_flags": ["stamp_visible", "signature_visible"], "anomalies": []}
    base_bio = {"verified_status": "MATCH", "liveness_passed": True, "cosine_similarity": 0.88}

    # Accurate truthful applicant stays ACCEPTED despite high raw stress
    fair_rep = evaluate_bea_onboarding(
        user_id="test_fair",
        id_card_data=base_id,
        kyc_profile=base_kyc,
        biometric_result=base_bio,
        truth_grade={"truth_score": 0.92, "assessment": "truthful", "red_flags": []},
        expr_summary={"t1": expr_agg},
        reports_dir=str(tmp_path / "reports"),
    )
    assert fair_rep["verdict"] == "ACCEPTED"

    # Low factual truth + high stress triggers NEEDS_MANUAL_REVIEW
    flagged_rep = evaluate_bea_onboarding(
        user_id="test_flagged",
        id_card_data=base_id,
        kyc_profile=base_kyc,
        biometric_result=base_bio,
        truth_grade={"truth_score": 0.55, "assessment": "uncertain", "red_flags": ["hesitation"]},
        expr_summary={"t1": expr_agg},
        reports_dir=str(tmp_path / "reports"),
    )
    assert flagged_rep["verdict"] == "NEEDS_MANUAL_REVIEW"

    # 3. Full Admin API RBAC, document storage, protected page streaming & lifecycle controls
    db_file = str(tmp_path / "admin_portal_test.db")
    monkeypatch.setenv("BEA_DB_PATH", db_file)
    database.init_db(db_file)
    database.seed_demo_accounts(db_file)

    client = TestClient(app)

    reg = client.post("/api/v1/auth/register", json={"full_name": "Nadia Ouali", "phone": "0550887766", "pin": "1234"})
    assert reg.status_code == 200
    uid = reg.json()["user_id"]
    user_hdr = {"Authorization": f"Bearer {reg.json()['session_token']}"}

    # Store scanned CNIBE + KYC doc pages under PROJECT_ROOT/data so protected image route can stream them
    data_dir = PROJECT_ROOT / "data" / "kyc_docs" / uid
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        sample_img = np.full((120, 180, 3), 235, dtype=np.uint8)
        page_path = data_dir / "test_residence_p0.png"
        cv2.imwrite(str(page_path), sample_img)

        database.upsert_onboarding(
            uid,
            id_card_json={
                "full_name_latin": "Nadia Ouali",
                "nin": "109912345678900012",
                "nin_validation": {"format_valid": True},
                "card_looks_authentic": True,
                "mrz_valid": True,
                "date_of_birth": "1995-03-10",
            },
            biometric_json={"verified_status": "MATCH", "liveness_passed": True, "cosine_similarity": 0.89},
            kyc_profile_json={
                "address": "El Biar, Alger",
                "profession": "Engineer",
                "declared_name_match": True,
                "address_match": True,
                "document_flags": ["stamp_visible", "signature_visible"],
                "anomalies": [],
            },
            questions_json=[{"id": "t1", "category": "dob", "text": "Date de naissance ?"}],
        )
        doc_id = database.upsert_kyc_document(
            user_id=uid,
            slot_id="residence",
            doc_type="Certificat de Residence (APC)",
            file_name="01_certificat_residence_apc.pdf",
            file_hash="abc123def456",
            pages_count=1,
            image_paths=[str(page_path)],
            ocr_raw_text="Commune de El Biar Alger Adresse: Cite 20 Aout",
            extracted_fields={"full_name": "Nadia Ouali", "address": "Cite 20 Aout, El Biar, Alger"},
            document_flags=["stamp_visible"],
            anomalies=[],
            authentic=True,
        )

        # Expression capture endpoint + truth-check persistence
        ok_jpg, jpg_buf = cv2.imencode(".jpg", sample_img)
        assert ok_jpg
        b64_frame = base64.b64encode(jpg_buf.tobytes()).decode("ascii")
        with patch("backend.routers.onboarding.analyze_turn_expression_frames", return_value={
            "dominant_emotion": "neutral",
            "emotion_distribution": {"neutral": 1.0},
            "stress_ratio": 0.0,
            "stress_level": "low",
            "face_presence_ratio": 1.0,
            "sample_count": 1,
            "total_frames": 1,
        }):
            r_expr = client.post("/api/v1/onboarding/interview-expression", headers=user_hdr, json={"turn_id": "t1", "frames_b64": [b64_frame]})
            assert r_expr.status_code == 200 and r_expr.json()["dominant_emotion"] == "neutral"

        with patch("backend.routers.onboarding.grade_identity_answers", return_value={
            "truth_score": 0.94,
            "assessment": "truthful",
            "overall_stress_level": "low",
            "coherence_summary": "Consistent calm identity confirmation.",
            "behavioral_notes": "Calm expression observed.",
            "recommended_action": "APPROVE",
            "per_question_analysis": [{"question_id": "t1", "factual_match": True, "answer_summary": "Confirmed DOB"}],
            "red_flags": [],
        }), patch("backend.routers.onboarding.ingest_customer_dossier", return_value=None):
            r_truth = client.post("/api/v1/onboarding/truth-check", headers=user_hdr, json={"answers": ["10 mars 1995"]})
            assert r_truth.status_code == 200
            assert r_truth.json()["digital_id_status"] == "ACTIVE"

        # RBAC checks
        assert client.get("/api/v1/admin/stats").status_code == 401
        assert client.get("/api/v1/admin/stats", headers=user_hdr).status_code == 403
        assert client.post("/api/v1/admin/login", json={"username": "admin", "password": "wrong"}).status_code == 401

        adm_res = client.post("/api/v1/admin/login", json={"username": "admin", "password": "bea-admin-2026"})
        assert adm_res.status_code == 200
        adm_hdr = {"Authorization": f"Bearer {adm_res.json()['session_token']}"}

        # Admin endpoints read full customer dossier, per-doc OCR & protected image
        stats = client.get("/api/v1/admin/stats", headers=adm_hdr)
        assert stats.status_code == 200 and stats.json()["documents_count"] >= 1

        users_search = client.get("/api/v1/admin/users?q=Nadia", headers=adm_hdr)
        assert users_search.status_code == 200 and len(users_search.json()["items"]) == 1
        assert users_search.json()["items"][0]["nin"] == "109912345678900012"

        detail = client.get(f"/api/v1/admin/users/{uid}", headers=adm_hdr)
        assert detail.status_code == 200
        detail_json = detail.json()
        assert len(detail_json["documents"]) == 1
        assert detail_json["documents"][0]["extracted_fields"]["address"] == "Cite 20 Aout, El Biar, Alger"
        assert detail_json["onboarding"]["interview_analysis"]["coherence_summary"] == "Consistent calm identity confirmation."

        # Protected document page streaming
        page_resp = client.get(f"/api/v1/admin/users/{uid}/documents/{doc_id}/page/0", headers=adm_hdr)
        assert page_resp.status_code == 200 and page_resp.headers["content-type"].startswith("image/")
        assert client.get(f"/api/v1/admin/users/{uid}/documents/{doc_id}/page/0").status_code == 401

        # Officer STOP_LOCK, REJECT (verdict ACCEPTED -> REJECTED), and ACTIVATE (verdict REJECTED -> ACCEPTED)
        stop_res = client.post(f"/api/v1/admin/users/{uid}/status", headers=adm_hdr, json={"action": "STOP_LOCK", "reason": "Suspected SIM swap"})
        assert stop_res.status_code == 200 and stop_res.json()["new_state"]["is_locked"] is True
        assert client.get("/api/v1/wallet/balance", headers=user_hdr).status_code == 403

        rej_res = client.post(f"/api/v1/admin/users/{uid}/status", headers=adm_hdr, json={"action": "REJECT", "reason": "Escalated review reject"})
        assert rej_res.status_code == 200 and rej_res.json()["new_state"]["verdict"] == "REJECTED"

        act_res = client.post(f"/api/v1/admin/users/{uid}/status", headers=adm_hdr, json={"action": "ACTIVATE", "reason": "Cleared by compliance desk"})
        assert act_res.status_code == 200
        assert act_res.json()["new_state"]["is_locked"] is False
        assert act_res.json()["new_state"]["verdict"] == "ACCEPTED"

        # Confirm audit logs captured all three lifecycle events
        aud = client.get(f"/api/v1/admin/audit-logs?user_id={uid}", headers=adm_hdr)
        assert aud.status_code == 200 and aud.json()["count"] == 3
        actions_logged = [item["action"] for item in aud.json()["items"]]
        assert "ACTIVATE" in actions_logged and "REJECT" in actions_logged and "STOP_LOCK" in actions_logged
    finally:
        shutil.rmtree(data_dir, ignore_errors=True)


def test_extractor_stacked_two_column_tables():
    sonelgaz_ocr = """SONELGAZ - DISTRIBUTION ALGER
Facture N. 2026-Q4-91735

Titulaire du contrat :
Reference Client :
Adresse desservie :
Periode de facturation :
Date limite de paiement :

M. NADIR MANSOURI
16030-91408-04 | PDL : 160308209
22 Rue des Freres Bouadou, 16030 El Biar, Alger
01/09/2026 au 31/10/2026 (Date d'emission : 12/11/2026)
27/11/2026

TOTAL NET A PAYER TTC (DZD)

4,860.00 DZD
"""
    doc_type, sonelgaz_fields = extractor.extract_single_document_fields("sonelgaz", sonelgaz_ocr)
    assert doc_type == "utility_bill"
    assert sonelgaz_fields["subscriber_name"] == "M. NADIR MANSOURI"
    assert sonelgaz_fields["client_reference"] == "16030-91408-04"
    assert sonelgaz_fields["service_address"] == "22 Rue des Freres Bouadou, 16030 El Biar, Alger"
    assert sonelgaz_fields["invoice_number"] == "2026-Q4-91735"
    assert sonelgaz_fields["billing_period"] == "01/09/2026 au 31/10/2026"
    assert sonelgaz_fields["amount_ttc_dzd"] == "4,860.00 DZD"

    kyc_ocr = """BANQUE EXTERIEURE D'ALGERIE (BEA)
1. IDENTIFICATION DU CLIENT

Nom / Prenom :
NIN / CNIBE :
Date & Lieu de naissance :
Adresse actuelle :
Telephone mobile :

MANSOURI NADIR
109940016033440002 (Delivree le 18/05/2026)
15/03/1994 a El Biar, Alger (Wilaya 16)
22 Rue des Freres Bouadou, 16030 El Biar, Alger
+213 550 99 88 11

2. SITUATION FINANCIERE & ORIGINE DES FONDS (LAB/FT)

Activite professionnelle :
Revenu mensuel net :
Origine des fonds :
Objet du compte :
Personne Politiquement Exposee :
Beneficiaire effectif :

Salaire CDI - Software Engineer (Algeria Digital Corp)
140,000.00 DZD / mois
Domiciliation de salaire
Gestion courante, paiements QR marchands & virements P2P
[X] Non [ ] Oui
[X] Compte ouvert pour compte propre
"""
    kyc_type, kyc_fields = extractor.extract_single_document_fields("kyc_form", kyc_ocr)
    assert kyc_type == "bank_kyc_form"
    assert kyc_fields["declared_name"] == "MANSOURI NADIR"
    assert kyc_fields["nin"] == "109940016033440002"
    assert kyc_fields["birth_info"] == "15/03/1994 a El Biar, Alger (Wilaya 16)"
    assert kyc_fields["declared_address"] == "22 Rue des Freres Bouadou, 16030 El Biar, Alger"
    assert kyc_fields["phone"] == "+213 550 99 88 11"
    assert kyc_fields["occupation_summary"] == "Salaire CDI - Software Engineer (Algeria Digital Corp)"
    assert kyc_fields["monthly_income"] == "140,000.00 DZD / mois"
    assert kyc_fields["source_of_funds"] == "Domiciliation de salaire"
    assert kyc_fields["account_purpose"] == "Gestion courante, paiements QR marchands & virements P2P"


def test_extractor_inline_blank_does_not_leak_next_line():
    # Even when a value is blank (not a matching stacked column block), inline patterns must not jump '\n'.
    sparse_ocr = """Titulaire du contrat :
Reference Client : 16030-91408-04
"""
    _, fields = extractor.extract_single_document_fields("sonelgaz", sparse_ocr)
    assert "subscriber_name" not in fields
    assert fields["client_reference"] == "16030-91408-04"
