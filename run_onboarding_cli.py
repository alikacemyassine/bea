"""
Standalone BEA Digital Identity & Biometric Onboarding CLI Runner.

Supports `--mode synthetic` (uses synthetic CNIBE + proof-of-residence PDF in demo/synthetic_bea/)
or `--mode webcam` (live camera capture for ID front/back, selfie liveness, and expression monitoring).
"""
import argparse
import json
from pathlib import Path
import sys
import cv2

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipeline.age_gap_verifier import verify_id_vs_selfie_age_adaptive
from pipeline.config_loader import init_env
from pipeline.evaluator import evaluate_bea_onboarding
from pipeline.expression import ExpressionStream
from pipeline.extractor import extract_kyc_profile, visual_check_documents
from pipeline.id_card_video import (
    IDCardQualityGate,
    capture_card_front_back_webcam,
    extract_id_card_front_back,
)
from pipeline.interview import grade_identity_answers, prepare_interview_audio_bundle, run_identity_interview
from pipeline.ocr import run_ocr
from pipeline.pdf_to_images import pdf_to_images
from pipeline.rag import get_customer_context, ingest_customer_dossier
from pipeline.survey_gen import generate_identity_questions
from pipeline.template_vault import save_embedding
from pipeline.face_biometrics import capture_selfie_webcam


def main():
    init_env()
    parser = argparse.ArgumentParser(description="BEA AI Biometric Onboarding & Digital Identity CLI")
    parser.add_argument("--mode", choices=["synthetic", "webcam"], default="synthetic")
    parser.add_argument("--case", choices=["close_age", "age_gap_10y"], default="close_age")
    parser.add_argument("--user-id", default="bea_demo_cli_001")
    parser.add_argument("--pdf", default=None, help="Optional path to KYC supporting PDF")
    parser.add_argument("--lang", choices=["en", "fr"], default="en", help="Interview & TTS language")
    parser.add_argument("--non-interactive", action="store_true", help="Supply synthetic answers without blocking on stdin/mic")
    args = parser.parse_args()

    demo_dir = PROJECT_ROOT / "demo" / "synthetic_bea"
    out_id_dir = PROJECT_ROOT / "data" / "id_cards"
    out_kyc_dir = PROJECT_ROOT / "data" / "kyc_docs" / args.user_id

    print("\n=== BEA DIGITAL IDENTITY & BIOMETRIC ONBOARDING ===")

    if args.mode == "webcam":
        front_path, back_path = capture_card_front_back_webcam(args.user_id, str(out_id_dir))
        selfie_paths = capture_selfie_webcam(args.user_id, str(out_id_dir))
        selfie_frames = [cv2.imread(p) for p in selfie_paths]
        pdf_path = args.pdf or str(demo_dir / "proof_of_residence.pdf")
        declared_name = "KARIM BENALI"
        declared_addr = "16 Rue Didouche Mourad, Alger"
    else:
        if args.case == "close_age":
            front_path = str(demo_dir / "cnibe_close_front.png")
            back_path = str(demo_dir / "cnibe_close_back.png")
            pdf_path = args.pdf or str(demo_dir / "proof_of_residence.pdf")
            declared_name = "KARIM BENALI"
            declared_addr = "16 Rue Didouche Mourad, Alger"
        else:
            front_path = str(demo_dir / "cnibe_age_gap_front.png")
            back_path = str(demo_dir / "cnibe_age_gap_back.png")
            pdf_path = args.pdf or str(demo_dir / "proof_of_residence_amina.pdf")
            declared_name = "AMINA MANSOURI"
            declared_addr = "42 Boulevard Zighoud Youcef, Oran"

        selfie_img = cv2.imread(str(demo_dir / "selfie_synthetic.png"))
        selfie_frames = [selfie_img] if selfie_img is not None else []
        if not Path(front_path).exists() or not Path(back_path).exists():
            print("ERROR: Synthetic fixtures not found. Run: python demo/generate_synthetic_bea.py")
            sys.exit(1)

    print(f"\n[1/6] Quality Gate & Front/Back ID Deep OCR ({args.case})...")
    gate = IDCardQualityGate()
    for label, p in (("Front", front_path), ("Back", back_path)):
        img = cv2.imread(p)
        q = gate.evaluate_frame(img, allow_full_frame=True)
        print(f"  - {label} Quality Gate passed={q['passed']} metrics={q.get('metrics')}")

    id_card_data = extract_id_card_front_back(front_path, back_path)
    print(f"  - Extracted Name: {id_card_data.get('full_name_latin')} | NIN Valid: {id_card_data.get('nin_validation', {}).get('format_valid')} | MRZ Valid: {id_card_data.get('mrz_valid')}")

    print("\n[2/6] Age-Adaptive Biometric Match + Liveness...")
    bio_res = verify_id_vs_selfie_age_adaptive(
        user_id=args.user_id,
        card_front_path=front_path,
        selfie_frames=selfie_frames,
        dob_str=id_card_data.get("date_of_birth"),
        issue_date_str=id_card_data.get("issue_date"),
        output_dir=str(out_id_dir),
        anti_spoofing=True,
    )
    adult_emb = bio_res.pop("adult_embedding", None)
    print(f"  - Regime: {bio_res.get('age_metadata', {}).get('regime')} | Status: {bio_res.get('verified_status')}")

    print("\n[3/6] Digital Identity Vault Enrollment (AES-256-GCM)...")
    if adult_emb is not None:
        vault_path = save_embedding(args.user_id, adult_emb, model_name=bio_res.get("model_name", "ArcFace"))
        print(f"  - Encrypted biometric template stored at: {vault_path}")
    else:
        print("  - No adult face embedding extracted on this input (would require clear real selfie).")

    print("\n[4/6] Supporting KYC Document Extraction & Stamp/Signature Forensics...")
    docs = pdf_to_images([pdf_path], args.user_id, str(out_kyc_dir))
    doc_imgs = [p for d in docs for p in d["pages"]]
    ocr_text = run_ocr(doc_imgs)
    kyc_profile = extract_kyc_profile(
        image_paths=doc_imgs,
        ocr_text=ocr_text,
        declared_name=id_card_data.get("full_name_latin") or declared_name,
        declared_dob=id_card_data.get("date_of_birth"),
        declared_address=declared_addr,
    )
    visual_check_documents(doc_imgs, kyc_profile)
    questions = generate_identity_questions(id_card_data, kyc_profile, lang=args.lang)
    ingest_customer_dossier(args.user_id, id_card_data, kyc_profile, bio_res)
    audio_bundle = None
    try:
        audio_bundle = prepare_interview_audio_bundle(
            user_id=args.user_id,
            full_name=id_card_data.get("full_name_latin") or declared_name,
            questions=questions,
            audio_dir=PROJECT_ROOT / "data" / "tts_cache",
            lang=args.lang,
        )
        print(f"  - Pre-synthesized {len(audio_bundle['questions'])} question + ack MP3 clips for {audio_bundle['first_name']} ({args.lang})")
    except Exception as exc:
        print(f"  - TTS pre-synthesis skipped: {exc}")
    print(
        f"  - Supporting docs name_match={kyc_profile.get('declared_name_match')} "
        f"| flags={kyc_profile.get('document_flags')} | Questions generated={len(questions)}"
    )

    print("\n[5/6] Live Minimum Identity Truth Check...")
    rag_ctx = get_customer_context(args.user_id)
    expr_stream = None
    canned = None
    if args.non_interactive:
        dob_ans = id_card_data.get("date_of_birth") or "1996-05-14"
        place_ans = id_card_data.get("place_of_birth") or "Alger Centre (Wilaya 16)"
        addr_ans = kyc_profile.get("address") or declared_addr
        job_ans = kyc_profile.get("occupation") or "Ingenieur Informatique"
        if args.lang == "fr":
            canned = [
                f"Je suis né le {dob_ans} à {place_ans}.",
                f"J'habite au {addr_ans}.",
                f"Je travaille comme {job_ans} et j'ouvre ce compte BEA pour la domiciliation de salaire et mes paiements quotidiens.",
            ]
        else:
            canned = [
                f"I was born on {dob_ans} in {place_ans}.",
                f"I live at {addr_ans}.",
                f"I work as {job_ans} and I am opening this BEA account for personal banking and salary domiciliation.",
            ]
    elif args.mode == "webcam":
        expr_stream = ExpressionStream(show_window=False)
        expr_stream.start()

    try:
        transcript = run_identity_interview(
            user_id=args.user_id,
            questions=questions,
            rag_context=rag_ctx,
            expr_stream=expr_stream,
            use_real_audio=False if args.non_interactive else None,
            canned_answers=canned,
            audio_bundle=audio_bundle,
            applicant_name=id_card_data.get("full_name_latin") or declared_name,
        )
    finally:
        if expr_stream:
            expr_stream.stop()

    expr_summary = expr_stream.get_summary() if expr_stream else {}
    truth_grade = grade_identity_answers(rag_ctx, questions, transcript)
    print(f"  - Truth Check Assessment={truth_grade.get('assessment')} | Score={truth_grade.get('truth_score')}")

    print("\n[6/6] Evaluating 3-Way BEA Risk Verdict...")
    report = evaluate_bea_onboarding(
        user_id=args.user_id,
        id_card_data=id_card_data,
        kyc_profile=kyc_profile,
        biometric_result=bio_res,
        truth_grade=truth_grade,
        expr_summary=expr_summary,
        reports_dir=str(PROJECT_ROOT / "reports"),
    )
    print(json.dumps({
        "verdict": report["verdict"],
        "confidence_score": report["confidence_score"],
        "score_breakdown": report["score_breakdown"],
    }, indent=2))


if __name__ == "__main__":
    main()
