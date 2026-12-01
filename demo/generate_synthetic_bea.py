"""
Generate 100% synthetic (zero real PII) BEA hackathon fixtures:
- Algerian-style synthetic CNIBE Front & Back PNGs with valid ICAO TD1 MRZ 7,3,1 check digits
  - Close-age card (issued 2024, adult age at issue)
  - 10-year age-gap card (issued 2015 at age 13 -> triggers VLM forensic mode)
  - Skewed desktop capture for 4-corner contour + homography warp testing
- Clean synthetic portrait/selfie placeholder
- Synthetic French proof-of-residence & income PDF (via fpdf2)
"""
from pathlib import Path
import sys
import cv2
import numpy as np
from fpdf import FPDF

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipeline.id_card_video import compute_mrz_check_digit


OUT_DIR = PROJECT_ROOT / "demo" / "synthetic_bea"


def build_td1_mrz(
    doc_num: str,
    dob_yymmdd: str,
    sex: str,
    expiry_yymmdd: str,
    nin: str,
    surname: str,
    given: str,
) -> list[str]:
    """Construct a valid 3x30 ICAO Doc 9303 TD1 MRZ with authentic 7,3,1 check digits."""
    doc_padded = (doc_num.upper() + "<" * 9)[:9]
    doc_cd = compute_mrz_check_digit(doc_padded)
    opt1 = (nin[:15] + "<" * 15)[:15]
    line1 = f"IDDZA{doc_padded}{doc_cd}{opt1}"

    dob_cd = compute_mrz_check_digit(dob_yymmdd)
    exp_cd = compute_mrz_check_digit(expiry_yymmdd)
    opt2 = (nin[15:] + "<" * 11)[:11]
    comp_src = f"{doc_padded}{doc_cd}{opt1}{dob_yymmdd}{dob_cd}{expiry_yymmdd}{exp_cd}{opt2}"
    comp_cd = compute_mrz_check_digit(comp_src)
    line2 = f"{dob_yymmdd}{dob_cd}{sex}{expiry_yymmdd}{exp_cd}DZA{opt2}{comp_cd}"

    names = f"{surname.upper().replace(' ', '<')}<<{given.upper().replace(' ', '<')}"
    line3 = (names + "<" * 30)[:30]
    assert len(line1) == 30 and len(line2) == 30 and len(line3) == 30
    return [line1, line2, line3]


def _draw_synthetic_face(canvas: np.ndarray, cx: int, cy: int, scale: float = 1.0, seed_tint: int = 0) -> None:
    """Draw a structured synthetic geometric face inside a card portrait or selfie canvas."""
    skin = (182 - seed_tint, 198 - seed_tint, 224)
    cv2.ellipse(canvas, (cx, cy), (int(62 * scale), int(78 * scale)), 0, 0, 360, skin, -1)
    cv2.ellipse(canvas, (cx, cy), (int(62 * scale), int(78 * scale)), 0, 0, 360, (110, 110, 120), 2)
    # Hair arc
    cv2.ellipse(canvas, (cx, int(cy - 34 * scale)), (int(60 * scale), int(46 * scale)), 0, 180, 360, (45, 42, 48), -1)
    # Eyes + pupils + eyebrows
    for sign in (-1, 1):
        ex = int(cx + sign * 24 * scale)
        ey = int(cy - 12 * scale)
        cv2.ellipse(canvas, (ex, ey), (int(11 * scale), int(6 * scale)), 0, 0, 360, (245, 245, 245), -1)
        cv2.circle(canvas, (ex, ey), int(4 * scale), (50, 40, 35), -1)
        cv2.line(canvas, (ex - int(12 * scale), ey - int(12 * scale)), (ex + int(12 * scale), ey - int(12 * scale)), (45, 40, 40), 3)
    # Nose & mouth
    cv2.line(canvas, (cx, int(cy - 6 * scale)), (cx, int(cy + 14 * scale)), (135, 130, 150), 2)
    cv2.ellipse(canvas, (cx, int(cy + 34 * scale)), (int(18 * scale), int(7 * scale)), 0, 0, 180, (115, 95, 145), 2)


def generate_cnibe_pair(
    prefix: str,
    surname: str,
    given: str,
    dob_iso: str,
    dob_yymmdd: str,
    issue_iso: str,
    expiry_iso: str,
    expiry_yymmdd: str,
    sex: str,
    nin: str,
    doc_num: str,
    address: str,
    wilaya: str,
) -> tuple[Path, Path]:
    w, h = 1000, 630

    # --- FRONT ---
    front = np.full((h, w, 3), (196, 205, 198), dtype=np.uint8)
    cv2.rectangle(front, (0, 0), (w, 84), (24, 108, 62), -1)
    cv2.rectangle(front, (16, 16), (w - 16, h - 16), (35, 95, 58), 3)
    cv2.putText(front, "REPUBLIQUE ALGERIENNE DEMOCRATIQUE ET POPULAIRE", (40, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (255, 255, 255), 2)
    cv2.putText(front, "CARTE NATIONALE D'IDENTITE BIOMETRIQUE (SYNTHETIC DEMO)", (40, 68), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (220, 245, 225), 2)

    # Portrait box on left
    cv2.rectangle(front, (44, 128), (304, 468), (210, 220, 225), -1)
    cv2.rectangle(front, (44, 128), (304, 468), (60, 110, 75), 2)
    _draw_synthetic_face(front, 174, 295, scale=1.35)

    # Fields
    fields = [
        f"NIN: {nin}",
        f"Nom / Surname: {surname}",
        f"Prenom / Given: {given}",
        f"Sexe: {sex}   Wilaya: {wilaya}",
        f"Date de naissance: {dob_iso}",
        f"Date de delivrance: {issue_iso}",
        f"Date d'expiration: {expiry_iso}",
        f"No Document: {doc_num}",
    ]
    y = 148
    for line in fields:
        cv2.putText(front, line, (340, y), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (25, 35, 30), 2)
        y += 50

    front_path = OUT_DIR / f"{prefix}_front.png"
    cv2.imwrite(str(front_path), front)

    # --- BACK ---
    back = np.full((h, w, 3), (196, 204, 198), dtype=np.uint8)
    cv2.rectangle(back, (16, 16), (w - 16, h - 16), (35, 95, 58), 3)
    cv2.putText(back, "AUTORITE DE DELIVRANCE: WILAYA D'ALGER - SYNTHETIC", (44, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.68, (30, 55, 40), 2)
    cv2.putText(back, f"Adresse: {address}", (44, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (25, 35, 30), 2)
    cv2.putText(back, f"NIN: {nin}", (44, 190), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (25, 35, 30), 2)

    mrz_lines = build_td1_mrz(doc_num, dob_yymmdd, sex, expiry_yymmdd, nin, surname, given)
    cv2.rectangle(back, (30, 390), (w - 30, 590), (216, 220, 218), -1)
    cv2.rectangle(back, (30, 390), (w - 30, 590), (140, 155, 145), 2)
    for i, mline in enumerate(mrz_lines):
        cv2.putText(back, mline, (48, 450 + i * 52), cv2.FONT_HERSHEY_PLAIN, 2.05, (20, 20, 20), 2)

    back_path = OUT_DIR / f"{prefix}_back.png"
    cv2.imwrite(str(back_path), back)
    return front_path, back_path


def generate_skewed_scene(card_front_path: Path, out_path: Path) -> Path:
    """Place the front CNIBE with mild perspective tilt on a dark desk background for contour warp testing."""
    card = cv2.imread(str(card_front_path))
    h_c, w_c = card.shape[:2]
    bg = np.full((900, 1280, 3), (45, 50, 58), dtype=np.uint8)
    src = np.array([[0, 0], [w_c - 1, 0], [w_c - 1, h_c - 1], [0, h_c - 1]], dtype=np.float32)
    dst = np.array([[180, 140], [1080, 165], [1045, 760], [160, 735]], dtype=np.float32)
    M = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(card, M, (1280, 900))
    mask = cv2.warpPerspective(np.ones((h_c, w_c), dtype=np.uint8) * 255, M, (1280, 900))
    bg[mask > 0] = warped[mask > 0]
    cv2.imwrite(str(out_path), bg)
    return out_path


def generate_synthetic_selfie(out_path: Path) -> Path:
    selfie = np.full((640, 640, 3), (225, 228, 232), dtype=np.uint8)
    _draw_synthetic_face(selfie, 320, 310, scale=2.1, seed_tint=4)
    cv2.imwrite(str(out_path), selfie)
    return out_path


def generate_kyc_pdf(
    out_path: Path,
    full_name: str,
    dob: str,
    nin: str,
    address: str,
    salary: str,
    ref_code: str,
) -> Path:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 12, "BANQUE EXTERIEURE D'ALGERIE - DOSSIER KYC SYNTHETIQUE", ln=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.ln(4)
    lines = [
        f"Reference Dossier: {ref_code}",
        f"Nom complet / Full Name: {full_name}",
        f"Date de naissance: {dob}",
        f"Numero d'Identification Nationale (NIN): {nin}",
        f"Adresse de residence certifiee: {address}",
        "Piece jointe 1: Certificat de Residence N. 2026/16 (APC Alger Centre)",
        f"Piece jointe 2: Attestation de Travail & Salaire Net Mensuel: {salary}",
        "Statut Documentaire: ORIGINAL CERTIFIE CONFORME (SYNTHETIC DEMO)",
    ]
    for line in lines:
        pdf.cell(0, 9, line, ln=True)

    pdf.ln(10)
    # Draw simulated circular/rectangular APC official stamp + handwritten-style signature block
    pdf.set_draw_color(20, 75, 160)
    pdf.set_line_width(0.8)
    pdf.rect(20, 125, 78, 28)
    pdf.set_xy(22, 130)
    pdf.set_text_color(20, 75, 160)
    pdf.set_font("Helvetica", "B", 9)
    pdf.multi_cell(74, 5, "CACHET OFFICIEL\nAPC / SERVICE RH\nVALIDE - SYNTHETIC")

    pdf.set_xy(120, 130)
    pdf.set_text_color(30, 30, 30)
    pdf.set_font("Helvetica", "I", 12)
    pdf.cell(65, 10, "Signature: M. Le Directeur", border="B", ln=True)

    pdf.output(str(out_path))
    return out_path


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    close_front, close_back = generate_cnibe_pair(
        prefix="cnibe_close",
        surname="BENALI",
        given="KARIM",
        dob_iso="1996-05-14",
        dob_yymmdd="960514",
        issue_iso="2024-02-10",
        expiry_iso="2034-02-09",
        expiry_yymmdd="340209",
        sex="M",
        nin="109960016045210008",
        doc_num="140892315",
        address="16 RUE DIDOUCHE MOURAD, ALGER",
        wilaya="ALGER (16)",
    )
    generate_skewed_scene(close_front, OUT_DIR / "cnibe_close_skewed.png")

    generate_cnibe_pair(
        prefix="cnibe_age_gap",
        surname="MANSOURI",
        given="AMINA",
        dob_iso="2001-09-22",
        dob_yymmdd="010922",
        issue_iso="2015-06-15",
        expiry_iso="2025-06-14",
        expiry_yymmdd="250614",
        sex="F",
        nin="200101604123450002",
        doc_num="110458901",
        address="42 BD ZIGHOUD YOUCEF, ORAN",
        wilaya="ORAN (31)",
    )

    generate_synthetic_selfie(OUT_DIR / "selfie_synthetic.png")

    generate_kyc_pdf(
        OUT_DIR / "proof_of_residence.pdf",
        full_name="KARIM BENALI",
        dob="1996-05-14",
        nin="109960016045210008",
        address="16 Rue Didouche Mourad, Alger",
        salary="95,000 DZD",
        ref_code="BEA-KYC-2026-001",
    )
    generate_kyc_pdf(
        OUT_DIR / "proof_of_residence_amina.pdf",
        full_name="AMINA MANSOURI",
        dob="2001-09-22",
        nin="200101604123450002",
        address="42 Boulevard Zighoud Youcef, Oran",
        salary="78,000 DZD",
        ref_code="BEA-KYC-2026-002",
    )
    print(f"Generated synthetic BEA fixtures in: {OUT_DIR}")


if __name__ == "__main__":
    main()
