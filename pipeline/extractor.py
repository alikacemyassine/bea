"""
Document forensics & KYC structured extraction.

Adapted from the original pipeline/extractor.py to support BEA banking KYC
dossiers (ID cards, proof of address, salary/employment proofs) and use
OpenRouter Vision (`OPENROUTER_API_KEY`) with NVIDIA NIM fallback.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
import re
from pipeline.config_loader import get_nvidia_client, get_openrouter_client, parse_json_response
from pipeline.name_matcher import match_names
from pipeline.ocr import encode_image_b64


VISUAL_CHECK_PROMPT = """You are a document authenticity inspector for a digital bank (BEA Algeria).
Today's reference date is {today}. Look carefully at this document image and report ONLY what you see visually.

Important distinction between clean digital PDFs and camera-of-screen spoofs:
- Digital PDFs (utility bills such as Sonelgaz, pay slips, bank KYC forms, civil/administrative extracts) rendered directly to an image naturally have crisp vector table borders, barcode/QR lines, uniform background fills, and clean printed or electronic official stamps and signatures without heavy paper ink bleed.
- Do NOT set "is_screen_photo_or_reprint": true and do NOT flag "visual_anomalies" solely because a digital PDF looks clean, uses thin table grid lines, has mild PDF rasterization aliasing, or has a clean electronic stamp/signature.
- Set "is_screen_photo_or_reprint": true ONLY when there is clear photographic evidence of a picture taken of a monitor/phone screen (RGB pixel sub-grid, wavy rainbow moire interference across a photographed frame, glass screen glare/reflections, monitor bezels, or skewed perspective of a display) or an obvious low-grade photocopy/reprint.

Return ONLY this JSON object (no markdown, no explanation):
{{
  "stamp_present": true or false,
  "stamp_description": "brief description (colour, official seal, text, shape) or null",
  "signature_present": true or false,
  "signature_description": "brief description (handwritten/printed, location) or null",
  "seal_present": true or false,
  "document_looks_authentic": true or false,
  "is_screen_photo_or_reprint": true or false,
  "visual_anomalies": ["list genuine visual red flags only: pasted cutout borders, mismatched overlaid fonts, erasures, or photographed monitor bezels/RGB pixel grid"]
}}"""


def _vision_chat(prompt: str, image_paths: list[str], max_tokens: int = 1024, temperature: float = 0.0) -> str:
    """Call OpenRouter Vision first, falling back to NVIDIA Vision if needed."""
    b64_images = [encode_image_b64(p) for p in image_paths]

    or_client = get_openrouter_client()
    if or_client:
        try:
            content = [{"type": "text", "text": prompt}]
            for b64 in b64_images:
                content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
            resp = or_client.chat.completions.create(
                model=os.getenv("OPENROUTER_VISION_MODEL", "google/gemini-2.5-flash"),
                messages=[{"role": "user", "content": content}],
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return resp.choices[0].message.content or ""
        except Exception as exc:
            print(f"  [extractor/openrouter] Vision call failed: {exc}")

    nv_client = get_nvidia_client()
    if nv_client and b64_images:
        content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_images[0]}"}},
        ]
        resp = nv_client.chat.completions.create(
            model="meta/llama-3.2-90b-vision-instruct",
            messages=[{"role": "user", "content": content}],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return resp.choices[0].message.content or ""

    return ""


def _inspect_single_doc_image(img_path: str, today_iso: str) -> tuple[str, dict]:
    img_name = os.path.basename(img_path)
    print(f"  [extractor/visual] Checking {img_name} for stamp/signature/tampering...")
    try:
        prompt = VISUAL_CHECK_PROMPT.format(today=today_iso)
        raw = _vision_chat(prompt, [img_path], max_tokens=512, temperature=0.0)
        result = parse_json_response(raw, default={})
        if not result:
            return img_name, {"parse_error": True}
        print(
            f"  [extractor/visual] {img_name} -> "
            f"stamp={result.get('stamp_present')} | "
            f"signature={result.get('signature_present')} | "
            f"authentic={result.get('document_looks_authentic')}"
        )
        return img_name, result
    except Exception as exc:
        print(f"  [extractor/visual] ERROR on {img_name}: {exc}")
        return img_name, {"error": str(exc)}


def visual_check_documents(image_paths: list[str], profile: dict) -> dict:
    """
    Check each document image (concurrently across pages) for official stamp,
    signature, seal, and visual tampering. Merges findings into `profile`.
    """
    all_results = {}
    merged_flags = list(profile.get("document_flags", []))
    merged_anomalies = list(profile.get("anomalies", []))
    if not image_paths:
        return all_results

    today_iso = date.today().isoformat()
    if len(image_paths) == 1:
        inspected = [_inspect_single_doc_image(image_paths[0], today_iso)]
    else:
        with ThreadPoolExecutor(max_workers=min(4, len(image_paths))) as pool:
            inspected = list(pool.map(lambda p: _inspect_single_doc_image(p, today_iso), image_paths))

    for img_name, result in inspected:
        all_results[img_name] = result
        if result.get("parse_error") or result.get("error"):
            continue

        if result.get("stamp_present") and "stamp_present" not in merged_flags:
            merged_flags.append("stamp_present")
        if result.get("signature_present") and "signature_visible" not in merged_flags:
            merged_flags.append("signature_visible")
        if result.get("seal_present") and "seal_present" not in merged_flags:
            merged_flags.append("seal_present")

        if result.get("document_looks_authentic") is False:
            _append_unique(merged_anomalies, f"visual_anomaly_{img_name}")
        if result.get("is_screen_photo_or_reprint"):
            _append_unique(merged_anomalies, f"screen_reprint_suspected_{img_name}")
        for va in result.get("visual_anomalies") or []:
            if va and str(va).lower() != "null":
                _append_unique(merged_anomalies, f"visual:{va}")

        if not result.get("stamp_present") and not result.get("seal_present"):
            _append_unique(merged_anomalies, f"missing_stamp_{img_name}")
        if not result.get("signature_present"):
            _append_unique(merged_anomalies, f"missing_signature_{img_name}")

    profile["document_flags"] = merged_flags
    profile["anomalies"] = merged_anomalies
    return all_results


def extract_kyc_profile(
    image_paths: list[str],
    ocr_text: str,
    declared_name: str,
    declared_dob: str | None = None,
    declared_address: str | None = None,
) -> dict:
    """Extract structured banking KYC dossier fields from supporting documents."""
    prompt = f"""You are a KYC document verification analyst for Banque Exterieure d'Algerie (BEA).
Analyze the submitted supporting banking documents (proof of address, salary/employment attestation, etc.) and OCR text.

DECLARED FULL NAME: "{declared_name}"
DECLARED DOB: "{declared_dob or 'unknown'}"
DECLARED ADDRESS: "{declared_address or 'unknown'}"

OCR TEXT:
---
{(ocr_text or '')[:8000]}
---

Return ONLY this JSON object (no markdown, no explanation):
{{
  "full_name": "name found in documents",
  "declared_name_match": true or false,
  "date_of_birth": "YYYY-MM-DD or null",
  "address": "full address extracted or null",
  "address_match": true or false or null,
  "city_or_wilaya": "city or wilaya or null",
  "employer": "employer / company / institution or null",
  "occupation": "role / job title or null",
  "monthly_income_dzd": "numeric string or null",
  "document_types": ["proof_of_address", "employment_certificate", "salary_slip", "national_id", "other"],
  "document_flags": ["stamp_present", "signature_visible", "structure_match", "seal_present"],
  "anomalies": ["list any suspicious findings or mismatches"],
  "ocr_confidence": 0.0 to 1.0
}}"""

    try:
        raw = _vision_chat(prompt, image_paths[:2], max_tokens=1500, temperature=0.1)
        result = parse_json_response(raw, default={})
        if result:
            return _reconcile_kyc_profile(result, declared_name, declared_address, ocr_text)
    except Exception as exc:
        print(f"  [extractor] Vision extraction error: {exc}")

    return _reconcile_kyc_profile(
        _fallback_kyc_from_text(ocr_text, declared_name, declared_dob, declared_address),
        declared_name,
        declared_address,
        ocr_text,
    )


def _reconcile_kyc_profile(
    profile: dict,
    declared_name: str,
    declared_address: str | None,
    ocr_text: str,
) -> dict:
    """Reconcile LLM JSON flags using deterministic bilingual name and address normalization."""
    doc_name = profile.get("full_name") or ""
    if declared_name and doc_name:
        matched, _score = match_names(declared_name, doc_name, threshold=0.75)
        if matched:
            profile["declared_name_match"] = True
            anomalies = list(profile.get("anomalies") or [])
            profile["anomalies"] = [
                a for a in anomalies
                if not (
                    ("name" in a.lower() or "nom" in a.lower())
                    and any(w in a.lower() for w in ("match", "order", "capital", "case", "correspond"))
                )
            ]

    if declared_address and profile.get("address") and not profile.get("address_match"):
        decl_tokens = {t for t in re.findall(r"[a-z0-9]{3,}", declared_address.lower())}
        doc_addr_blob = f"{profile.get('address', '')} {ocr_text or ''}".lower()
        doc_tokens = {t for t in re.findall(r"[a-z0-9]{3,}", doc_addr_blob)}
        if decl_tokens and len(decl_tokens & doc_tokens) / len(decl_tokens) >= 0.70:
            profile["address_match"] = True
            anomalies = list(profile.get("anomalies") or [])
            profile["anomalies"] = [
                a for a in anomalies
                if not (
                    ("address" in a.lower() or "adresse" in a.lower())
                    and any(w in a.lower() for w in ("match", "incomplete", "incomplet", "correspond"))
                )
            ]

    return profile


def _fallback_kyc_from_text(
    ocr_text: str,
    declared_name: str,
    declared_dob: str | None,
    declared_address: str | None,
) -> dict:
    """Deterministic fallback when external Vision API is unavailable."""
    text = ocr_text or ""
    upper = text.upper()
    flags = []
    if "CACHET" in upper or "STAMP" in upper:
        flags.append("stamp_present")
    if "SIGNATURE" in upper or "SIGNE" in upper:
        flags.append("signature_visible")
    if "ATTESTATION" in upper or "RESIDENCE" in upper or "SALAIRE" in upper:
        flags.append("structure_match")

    name_tokens = [t.lower() for t in re.split(r"\s+", declared_name) if len(t) > 2]
    name_match = bool(name_tokens) and all(tok in text.lower() for tok in name_tokens)

    return {
        "full_name": declared_name,
        "declared_name_match": name_match,
        "date_of_birth": declared_dob,
        "address": declared_address,
        "address_match": bool(declared_address and declared_address.lower().split(",")[0] in text.lower()) if declared_address else None,
        "city_or_wilaya": None,
        "employer": None,
        "occupation": None,
        "monthly_income_dzd": None,
        "document_types": ["other"],
        "document_flags": flags,
        "anomalies": [] if text.strip() else ["empty_ocr_text"],
        "ocr_confidence": 0.7 if text.strip() else 0.0,
    }


def _append_unique(items: list, value: str) -> None:
    if value not in items:
        items.append(value)


_SLOT_DOC_TYPES = {
    "id_front": "national_id_front",
    "id_back": "national_id_back",
    "residence": "proof_of_address",
    "birth_s12": "birth_extract_s12",
    "sonelgaz": "utility_bill",
    "work_payslip": "employment_and_payslip",
    "kyc_form": "bank_kyc_form",
}


def _extract_column_table_pairs(text: str) -> dict[str, str]:
    """Pair stacked 'Label :' column blocks with their stacked value column lines."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    pairs: dict[str, str] = {}
    i = 0
    n = len(lines)
    while i < n:
        if lines[i].endswith(":") and len(lines[i]) >= 3:
            labels: list[str] = []
            while i < n and lines[i].endswith(":") and len(lines[i]) >= 3:
                labels.append(lines[i][:-1].strip())
                i += 1
            if len(labels) < 2:
                continue
            j = i
            while j < n and not lines[j]:
                j += 1
            values: list[str] = []
            while j < n and lines[j] and not lines[j].endswith(":") and len(values) < len(labels):
                values.append(lines[j])
                j += 1
            if len(values) == len(labels):
                for lbl, val in zip(labels, values):
                    pairs[lbl] = val
                i = j
                continue
        i += 1
    return pairs


def _match_field(
    text: str,
    patterns: list[str],
    column_pairs: dict[str, str] | None = None,
) -> str | None:
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE | re.MULTILINE)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip(" |:-")
            if val and not val.endswith(":"):
                return val
    if column_pairs:
        for lbl, raw_val in column_pairs.items():
            synthetic_line = f"{lbl} : {raw_val}"
            for pat in patterns:
                m = re.search(pat, synthetic_line, re.IGNORECASE)
                if m:
                    val = re.sub(r"\s+", " ", m.group(1)).strip(" |:-")
                    if val and not val.endswith(":"):
                        return val
    return None


def extract_single_document_fields(slot_id: str, ocr_text: str) -> tuple[str, dict]:
    """Deterministically extract clean per-document structured JSON from raw OCR text."""
    text = ocr_text or ""
    doc_type = _SLOT_DOC_TYPES.get(slot_id, "supporting_document")
    pairs = _extract_column_table_pairs(text)
    nin = _match_field(text, [r"\b(10\d{16})\b", r"NIN[^:\n]*:[ \t]*(\d{14,20})"], pairs)

    if slot_id == "residence":
        fields = {
            "holder_name": _match_field(text, [r"Nom et Pr[eé]nom[ \t]*:[ \t]*([^\n]+)"], pairs),
            "nin": nin,
            "date_of_birth": _match_field(text, [r"N[eé]\(?e\)?[ \t]*le[ \t]*:[ \t]*([0-9./-]+)"], pairs),
            "wilaya": _match_field(text, [r"(WILAYA[^\n|-]+)"], pairs),
            "commune": _match_field(text, [r"COMMUNE[ \t]+D[E']?[ \t]*([A-Z0-9 \t'-]+?)(?:\(|\n|$)"], pairs),
            "address": _match_field(text, [r"Adresse(?:[ \t]+de[ \t]+r[eé]sidence)?[ \t]*:[ \t]*([^\n]+)"], pairs),
            "reference_number": _match_field(text, [r"Ref\.?[ \t]*N\.?[ \t]*([A-Za-z0-9/_-]+)"], pairs),
            "verification_code": _match_field(text, [r"Code Verif[ \t]*:[ \t]*([A-Za-z0-9-]+)"], pairs),
            "issued_date": _match_field(text, [r"Fait [àa][^\n:]*:[ \t]*([0-9./-]+)"], pairs),
        }
    elif slot_id == "birth_s12":
        fields = {
            "surname": _match_field(text, [r"Nom de famille[ \t]*:[ \t]*([^\n]+)"], pairs),
            "given_names": _match_field(text, [r"Pr[eé]nom\(?s\)?[ \t]*:[ \t]*([^\n]+)"], pairs),
            "nin": nin,
            "act_number": _match_field(text, [r"Acte N\.?[ \t]*([0-9]+)"], pairs),
            "s12_id": _match_field(text, [r"ID S12[ \t]*:[ \t]*([A-Za-z0-9-]+)"], pairs),
            "date_of_birth": _match_field(text, [r"Date de naissance[ \t]*:[ \t]*([^\n]+)"], pairs),
            "birth_wilaya": _match_field(text, [r"Wilaya de naissance[ \t]*:[ \t]*([^\n]+)"], pairs),
            "birth_commune": _match_field(text, [r"Commune de naissance[ \t]*:[ \t]*([^\n]+)"], pairs),
            "father_name": _match_field(text, [r"P[eè]re[ \t]*:[ \t]*([^\n]+)"], pairs),
            "mother_name": _match_field(text, [r"M[eè]re[ \t]*:[ \t]*([^\n]+)"], pairs),
        }
    elif slot_id == "sonelgaz":
        fields = {
            "subscriber_name": _match_field(text, [r"Titulaire du contrat[ \t]*:[ \t]*([^\n]+)"], pairs),
            "client_reference": _match_field(text, [r"R[eé]f[eé]rence Client[ \t]*:[ \t]*([^\n|]+)"], pairs),
            "service_address": _match_field(text, [r"Adresse desservie[ \t]*:[ \t]*([^\n]+)"], pairs),
            "invoice_number": _match_field(text, [r"Facture N\.?[ \t]*([A-Za-z0-9-]+)"], pairs),
            "billing_period": _match_field(text, [r"P[eé]riode de facturation[ \t]*:[ \t]*([^\n(]+)"], pairs),
            "amount_ttc_dzd": _match_field(text, [r"TOTAL NET A PAYER TTC[^\d]*([0-9,.]+\s*DZD)"], pairs),
        }
    elif slot_id == "work_payslip":
        fields = {
            "employee_name": _match_field(text, [r"Nom et Pr[eé]nom[ \t]*:[ \t]*([^\n]+)", r"Employ[eé][ \t]*:[ \t]*([^(\n]+)"], pairs),
            "nin": nin,
            "employer_name": _match_field(text, [r"Employeur[ \t]*:[ \t]*([^|\n]+)", r"Ressources Humaines[ \t]+d['e]?([^,\n]+)"], pairs),
            "occupation": _match_field(text, [r"Poste occup[eé][ \t]*:[ \t]*([^\n]+)"], pairs),
            "contract_type": _match_field(text, [r"Type de contrat[ \t]*:[ \t]*([^\n]+)"], pairs),
            "hire_date": _match_field(text, [r"Date d['’]entr[eé]e[ \t]*:[ \t]*([0-9./-]+)"], pairs),
            "cnas_number": _match_field(text, [r"CNAS[ \t]*:[ \t]*([0-9]+)"], pairs),
            "net_salary_dzd": _match_field(text, [r"Salaire Net[^\d]*([0-9,.]+\s*DZD)", r"SALAIRE NET[^\d]*([0-9,.]+\s*DZD)"], pairs),
        }
    elif slot_id == "kyc_form":
        fields = {
            "declared_name": _match_field(text, [r"Nom[ \t]*/[ \t]*Pr[eé]nom[ \t]*:[ \t]*([^\n]+)"], pairs),
            "nin": nin,
            "birth_info": _match_field(text, [r"Date & Lieu de naissance[ \t]*:[ \t]*([^\n]+)"], pairs),
            "declared_address": _match_field(text, [r"Adresse actuelle[ \t]*:[ \t]*([^\n]+)"], pairs),
            "phone": _match_field(text, [r"T[eé]l[eé]phone mobile[ \t]*:[ \t]*([^\n]+)"], pairs),
            "occupation_summary": _match_field(text, [r"Activit[eé] professionnelle[ \t]*:[ \t]*([^\n]+)"], pairs),
            "monthly_income": _match_field(text, [r"Revenu mensuel net[ \t]*:[ \t]*([^\n]+)"], pairs),
            "source_of_funds": _match_field(text, [r"Origine des fonds[ \t]*:[ \t]*([^\n]+)"], pairs),
            "account_purpose": _match_field(text, [r"Objet du compte[ \t]*:[ \t]*([^\n]+)"], pairs),
        }
    else:
        fields = {"nin": nin, "snippet": text[:280].strip()}

    cleaned = {k: v for k, v in fields.items() if v is not None}
    return doc_type, cleaned
