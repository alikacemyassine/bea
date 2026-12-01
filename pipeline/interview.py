"""
Live identity truth-check interview loop (CLI/Voice & API-compatible).

Asks the minimum identity questions generated from the customer's ID card & KYC
dossier, compares spoken/typed answers against grounded dossier facts, and saves
the transcript.
"""
from datetime import datetime
import json
import os
from pathlib import Path
import time
from pipeline.audio_io import audio_available, listen, play_audio_file, speak, synthesize_mp3_file
from pipeline.config_loader import get_nvidia_client, get_openrouter_client, parse_json_response
from pipeline.runtime_state import clear_active_turn, set_active_turn


def extract_first_name(full_name: str | None) -> str:
    """Extract spoken first name from e.g. 'KARIM BENALI' or default gracefully."""
    tokens = [t.strip(" ,.") for t in (full_name or "").split() if t.strip(" ,.")]
    if not tokens:
        return "there"
    return tokens[0].capitalize()


def prepare_interview_audio_bundle(
    user_id: str,
    full_name: str | None,
    questions: list[dict],
    audio_dir: str | Path = "data/tts_cache",
    lang: str = "en",
    voice: str | None = None,
) -> dict:
    """
    Pre-synthesize all interview voice clips to `.mp3` right after document reading:
    - personalized greeting (`intro.mp3`)
    - each minimum identity question (`q1.mp3`..`q3.mp3`)
    - personalized thank-you transition after each answer (`ack_1.mp3`..`ack_3.mp3`)
    """
    first_name = extract_first_name(full_name)
    is_fr = (lang or "en").lower().startswith("fr")
    tts_lang = "fr-fr" if is_fr else "en-us"
    out_dir = Path(audio_dir) / user_id
    out_dir.mkdir(parents=True, exist_ok=True)

    if is_fr:
        intro_text = f"Bonjour {first_name}, merci pour vos documents. Passons rapidement à quelques questions de vérification."
        ack_templates = [
            f"Merci {first_name}. Passons à la question suivante.",
            f"Merci {first_name}. Voici la dernière question.",
            f"Merci beaucoup {first_name}. Vos réponses sont enregistrées, nous finalisons votre vérification.",
        ]
    else:
        intro_text = f"Hello {first_name}, thank you for submitting your BEA documents. Let's quickly confirm a few details."
        ack_templates = [
            f"Thank you, {first_name}. Let's move to the next question.",
            f"Thank you, {first_name}. Just one final question.",
            f"Thank you very much, {first_name}. All your answers are recorded and we are completing your verification now.",
        ]

    clips: dict = {
        "user_id": user_id,
        "first_name": first_name,
        "lang": lang,
        "intro": {
            "text": intro_text,
            "mp3_path": synthesize_mp3_file(intro_text, out_dir / "intro.mp3", voice=voice, lang=tts_lang),
        },
        "questions": [],
        "acks": [],
    }

    q_list = list(questions[:3])
    for idx, q in enumerate(q_list, start=1):
        q_text = (q.get("text") or "").strip()
        q_mp3 = synthesize_mp3_file(q_text, out_dir / f"q{idx}.mp3", voice=voice, lang=tts_lang)
        clips["questions"].append({
            "id": q.get("id", f"iq{idx}"),
            "category": q.get("category", "identity"),
            "text": q_text,
            "mp3_path": q_mp3,
        })

        ack_idx = min(idx - 1, len(ack_templates) - 1) if idx < len(q_list) else len(ack_templates) - 1
        ack_text = ack_templates[ack_idx]
        ack_mp3 = synthesize_mp3_file(ack_text, out_dir / f"ack_{idx}.mp3", voice=voice, lang=tts_lang)
        clips["acks"].append({"turn": idx, "text": ack_text, "mp3_path": ack_mp3})

    manifest_path = out_dir / "bundle.json"
    manifest_path.write_text(json.dumps(clips, ensure_ascii=False, indent=2), encoding="utf-8")
    clips["manifest_path"] = str(manifest_path)
    return clips


def _ask_llm_next_question(messages: list[dict], fallback_text: str) -> str:
    for client, model in [
        (get_openrouter_client(), os.getenv("OPENROUTER_TEXT_MODEL", "google/gemini-2.5-flash")),
        (get_nvidia_client(), os.getenv("NVIDIA_INTERVIEW_MODEL", "meta/llama-3.3-70b-instruct")),
    ]:
        if not client:
            continue
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=220,
                temperature=0.4,
            )
            text = (resp.choices[0].message.content or "").strip()
            if text:
                return text
        except Exception as exc:
            print(f"  [interview] LLM call failed ({model}): {exc}")
    return fallback_text


def run_identity_interview(
    user_id: str,
    questions: list[dict],
    rag_context: str,
    expr_stream=None,
    use_real_audio: bool | None = None,
    canned_answers: list[str] | None = None,
    audio_bundle: dict | None = None,
    applicant_name: str | None = None,
) -> dict:
    """
    Run the 3-turn minimum identity truth-check interview.

    When pre-synthesized `.mp3` clips (`audio_bundle` or `data/tts_cache/{user_id}/bundle.json`)
    exist, plays the cached MP3 questions and personalized `'Thank you, <Name>...'`
    transitions immediately with zero per-turn TTS/LLM delay.
    """
    if use_real_audio is None:
        use_real_audio = os.getenv("USE_REAL_AUDIO", "1").lower() not in {"0", "false", "no"}
    use_real_audio = bool(use_real_audio and audio_available() and canned_answers is None)

    if audio_bundle is None:
        cached_manifest = Path("data/tts_cache") / user_id / "bundle.json"
        if cached_manifest.exists():
            audio_bundle = json.loads(cached_manifest.read_text(encoding="utf-8"))

    first_name = (audio_bundle or {}).get("first_name") or extract_first_name(applicant_name)
    transcript = {
        "user_id": user_id,
        "started_at": datetime.now().isoformat(),
        "turns": [],
    }

    if use_real_audio and audio_bundle and audio_bundle.get("intro", {}).get("mp3_path"):
        try:
            print(f"\n[AI (intro)]: {audio_bundle['intro']['text']}")
            play_audio_file(audio_bundle["intro"]["mp3_path"])
        except Exception as exc:
            print(f"  [interview] Intro MP3 playback skipped: {exc}")

    messages = [{
        "role": "system",
        "content": (
            "You are a polite digital-banking KYC verification officer at BEA (Banque Exterieure d'Algerie). "
            "Ask concise, natural verification questions based strictly on the customer dossier below. "
            "Do NOT reveal the exact facts stored in the dossier. Keep each prompt to 1-2 sentences.\n\n"
            f"DOSSIER CONTEXT:\n{rag_context}"
        ),
    }]

    q_slice = list(questions[:3])
    for idx, q in enumerate(q_slice, start=1):
        turn_id = f"t{idx}"
        set_active_turn(user_id, turn_id)
        if expr_stream:
            expr_stream.active_turn_id = turn_id

        bundled_q = (audio_bundle or {}).get("questions", [])
        q_clip = bundled_q[idx - 1] if idx - 1 < len(bundled_q) else None
        bundled_acks = (audio_bundle or {}).get("acks", [])
        ack_clip = bundled_acks[idx - 1] if idx - 1 < len(bundled_acks) else None

        if q_clip:
            ai_text = q_clip.get("text") or q.get("text", "")
        else:
            messages.append({
                "role": "user",
                "content": (
                    f"Turn {idx}: Ask the applicant to answer this verification point naturally: "
                    f"'{q.get('text', '')}'"
                ),
            })
            ai_text = _ask_llm_next_question(messages, q.get("text", "Please confirm your identity details."))
        messages.append({"role": "assistant", "content": ai_text})

        transcript["turns"].append({
            "role": "interviewer",
            "text": ai_text,
            "turn_id": turn_id,
            "question_id": q.get("id", f"iq{idx}"),
            "timestamp": datetime.now().isoformat(),
        })

        if canned_answers is not None:
            user_answer = canned_answers[idx - 1] if idx - 1 < len(canned_answers) else ""
        elif use_real_audio:
            try:
                if q_clip and q_clip.get("mp3_path") and os.path.exists(q_clip["mp3_path"]):
                    print(f"\n[AI ({turn_id})]: {ai_text}")
                    play_audio_file(q_clip["mp3_path"])
                else:
                    speak(ai_text)
            except Exception as exc:
                print(f"  [interview] TTS fallback: {exc}\n[AI]: {ai_text}")
            time.sleep(0.25)
            stt_lang = "fr" if (audio_bundle or {}).get("lang", "en").startswith("fr") else "en"
            try:
                user_answer = listen(timeout=45, language=stt_lang)
            except Exception as exc:
                print(f"  [interview] STT fallback: {exc}")
                user_answer = input(">>> Applicant: ")

            # Immediate personalized transition right after applicant finishes replying
            if ack_clip and ack_clip.get("mp3_path") and os.path.exists(ack_clip["mp3_path"]):
                try:
                    print(f"[AI (ack)]: {ack_clip['text']}")
                    play_audio_file(ack_clip["mp3_path"])
                except Exception as exc:
                    print(f"  [interview] Ack MP3 fallback: {exc}")
            elif idx < len(q_slice):
                ack_msg = f"Thank you, {first_name}. Let's move to the next question."
                try:
                    speak(ack_msg)
                except Exception:
                    pass
        else:
            print(f"\n[AI ({turn_id})]: {ai_text}")
            user_answer = input(">>> Applicant (type answer): ")
            if ack_clip:
                print(f"[AI]: {ack_clip['text']}")
            elif idx < len(q_slice):
                print(f"[AI]: Thank you, {first_name}. Let's move to the next question.")

        messages.append({"role": "user", "content": f"Applicant answered: {user_answer}"})
        transcript["turns"].append({
            "role": "applicant",
            "text": user_answer,
            "turn_id": turn_id,
            "timestamp": datetime.now().isoformat(),
        })

    clear_active_turn(user_id)
    if expr_stream:
        expr_stream.active_turn_id = None

    transcript["completed_at"] = datetime.now().isoformat()
    os.makedirs("transcripts", exist_ok=True)
    out_path = os.path.join("transcripts", f"{user_id}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(transcript, f, indent=2)
    return transcript


def grade_identity_answers(
    rag_context: str,
    questions: list[dict],
    transcript: dict,
    expr_summary: dict | None = None,
) -> dict:
    """Compare applicant live answers against grounded ID/KYC dossier facts and facial expression telemetry."""
    expr_block = json.dumps(expr_summary or {}, ensure_ascii=False, indent=2)
    prompt = f"""You are a senior fraud & KYC compliance evaluator for BEA Bank.
Compare the applicant's LIVE ANSWERS against the GROUNDED DOSSIER extracted from their ID card and KYC documents, and incorporate the facial expression / stress telemetry observed during each turn.

GROUNDED DOSSIER:
{rag_context}

QUESTIONS ASKED:
{json.dumps(questions, ensure_ascii=False, indent=2)}

LIVE TRANSCRIPT:
{json.dumps(transcript.get("turns", []), ensure_ascii=False, indent=2)}

FACIAL EXPRESSION & STRESS TELEMETRY (PER TURN):
{expr_block}

Rules:
- Factual truth (0.0 to 1.0): Did the applicant accurately confirm their DOB, place of birth/issue, address, and occupation/purpose without contradicting the ID/KYC dossier?
- Stress & facial signals are supportive context ONLY: mild nervousness alone must NOT falsely fail a factually accurate applicant, while strong factual contradictions combined with high stress or repeated absent face should be flagged clearly.
- Provide a concise per-question breakdown and clear compliance notes for the human officer.

Return ONLY JSON:
{{
  "truth_score": 0.0 to 1.0,
  "assessment": "truthful" | "uncertain" | "contradictory",
  "overall_stress_level": "low" | "moderate" | "high" | "unavailable",
  "coherence_summary": "1-2 sentence executive summary for compliance officers",
  "behavioral_notes": "short observation about facial expression, stress, and presence across turns",
  "recommended_action": "APPROVE" | "MANUAL_REVIEW" | "REJECT",
  "per_question_analysis": [
    {{
      "question_id": "t1",
      "factual_match": true,
      "answer_summary": "short summary of what applicant stated",
      "stress_level": "low" | "moderate" | "high" | "unavailable",
      "dominant_emotion": "neutral",
      "flag": null
    }}
  ],
  "red_flags": ["list any factual contradictions, evasive answers, or behavioral anomalies"]
}}"""

    for client, model in [
        (get_openrouter_client(), os.getenv("OPENROUTER_TEXT_MODEL", "google/gemini-2.5-flash")),
        (get_nvidia_client(), os.getenv("NVIDIA_EVALUATOR_MODEL", "meta/llama-3.3-70b-instruct")),
    ]:
        if not client:
            continue
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=900,
                temperature=0.0,
            )
            parsed = parse_json_response(resp.choices[0].message.content or "", default={})
            if "truth_score" in parsed:
                parsed.setdefault("overall_stress_level", "unavailable")
                parsed.setdefault("coherence_summary", "")
                parsed.setdefault("behavioral_notes", "")
                parsed.setdefault("recommended_action", "MANUAL_REVIEW")
                parsed.setdefault("per_question_analysis", [])
                parsed.setdefault("red_flags", [])
                return parsed
        except Exception as exc:
            print(f"  [interview] Grade error ({model}): {exc}")

    return {
        "truth_score": 0.5,
        "assessment": "uncertain",
        "overall_stress_level": "unavailable",
        "coherence_summary": "Automated LLM interview grader was unavailable; manual review recommended.",
        "behavioral_notes": "Telemetry recorded without LLM synthesis.",
        "recommended_action": "MANUAL_REVIEW",
        "per_question_analysis": [],
        "red_flags": ["llm_eval_unavailable"],
    }
