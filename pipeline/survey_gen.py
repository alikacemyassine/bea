"""
Minimum Identity Verification Question Generator.

Generates 3 short, grounded identity verification questions from the customer's
ID card and KYC documents so the live Q&A session can confirm truthfulness.
"""
import os
from pipeline.config_loader import get_nvidia_client, get_openrouter_client, parse_json_response


def generate_identity_questions(id_card_data: dict, kyc_profile: dict, lang: str = "en") -> list[dict]:
    """Generate 3 concise minimum identity verification questions."""
    name = id_card_data.get("full_name_latin") or kyc_profile.get("full_name") or "the applicant"
    dob = id_card_data.get("date_of_birth") or kyc_profile.get("date_of_birth") or "unknown"
    place = id_card_data.get("place_of_birth") or kyc_profile.get("city_or_wilaya") or "unknown"
    address = kyc_profile.get("address") or "unknown"
    employer = kyc_profile.get("employer") or "unknown"
    occupation = kyc_profile.get("occupation") or "unknown"
    income = kyc_profile.get("monthly_income_dzd") or "unknown"
    issue_date = id_card_data.get("issue_date") or "unknown"
    lang_label = {"fr": "French", "ar": "Arabic", "en": "English"}.get(lang.lower(), "English")

    prompt = f"""You are a KYC identity verification designer for Banque Exterieure d'Algerie (BEA).
Given the extracted ID card and KYC dossier data below, generate exactly 3 brief, natural
identity verification questions to ask the applicant live (voice or text) to verify they are
the legitimate document holder and telling the truth.

ID & KYC CONTEXT:
- Name: {name}
- Date of Birth: {dob}
- Place of Birth / Wilaya: {place}
- ID Issue Date: {issue_date}
- Address on KYC Document: {address}
- Employer / Institution: {employer}
- Occupation / Role: {occupation}
- Monthly Income (DZD): {income}

RULES:
- Q1 (birth_identity): Ask the applicant to confirm two independent facts (e.g., their date & place of birth, or when/where their ID card was issued).
- Q2 (residence_context): Ask for their street/apartment or commune/wilaya from their proof of residence.
- Q3 (purpose_or_employment): Ask for their employer name + role (or approximate monthly income) and why they are opening the BEA account.
- Keep each question to 1-2 short sentences in {lang_label}.
- Never reveal the exact values in the question (do not give away the answer!).

Return ONLY a JSON array (no markdown):
[
  {{"id": "iq1", "text": "...", "category": "birth_identity", "expected_fact": "..."}},
  {{"id": "iq2", "text": "...", "category": "residence_context", "expected_fact": "..."}},
  {{"id": "iq3", "text": "...", "category": "purpose_or_employment", "expected_fact": "..."}}
]"""

    for client, model in [
        (get_openrouter_client(), os.getenv("OPENROUTER_TEXT_MODEL", "google/gemini-2.5-flash")),
        (get_nvidia_client(), os.getenv("NVIDIA_SURVEY_MODEL", "meta/llama-3.3-70b-instruct")),
    ]:
        if not client:
            continue
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=768,
                temperature=0.3,
            )
            parsed = parse_json_response(resp.choices[0].message.content or "", default=[])
            if isinstance(parsed, list) and len(parsed) >= 3:
                return parsed[:3]
        except Exception as exc:
            print(f"  [survey_gen] Question generation failed on {model}: {exc}")

    return _default_identity_questions(dob, place, address, employer)


def _default_identity_questions(dob: str, place: str, address: str, employer: str) -> list[dict]:
    return [
        {
            "id": "iq1",
            "text": "Could you please state your full date of birth and the city or commune where you were born?",
            "category": "birth_identity",
            "expected_fact": f"DOB={dob}, Place={place}",
        },
        {
            "id": "iq2",
            "text": "What is your current residential address as shown on your submitted proof of residence?",
            "category": "residence_context",
            "expected_fact": f"Address={address}",
        },
        {
            "id": "iq3",
            "text": "Briefly tell me about your current profession or employer and why you are opening this BEA digital account.",
            "category": "purpose_or_employment",
            "expected_fact": f"Employer={employer}",
        },
    ]
