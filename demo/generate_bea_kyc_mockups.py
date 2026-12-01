"""
Generate realistic 100% synthetic (zero real PII) Algerian BEA banking KYC
mockup PDFs + high-DPI PNG previews, including authentic-looking APC municipal
stamps, corporate seals, handwritten signatures, utility invoices, payslips,
and one deliberate anomalous sample for fraud testing.

Supports both default Karim Benali demo fixtures (`mockups/`) and parameterized
CLI generation (`--given NADIR --surname MANSOURI --out-dir ...`).
"""
import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import random
import re
import fitz  # PyMuPDF
from fpdf import FPDF, XPos, YPos
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MOCKUP_DIR = PROJECT_ROOT / "demo" / "synthetic_bea" / "mockups"


@dataclass
class KycMockupProfile:
    surname: str = "BENALI"
    given: str = "KARIM"
    nin: str = "109960016045210008"
    cnibe_issue_date: str = "10/02/2024"
    dob_short: str = "14/05/1996"
    dob_long: str = "14/05/1996 (Quatorze mai 1996) a 09h30"
    dob_year: str = "1996"
    act_number: str = "01482"
    birth_wilaya: str = "ALGER (16)"
    birth_place: str = "Alger Centre (Wilaya 16)"
    birth_commune: str = "ALGER CENTRE"
    birth_hospital: str = "Maternite Mustapha Bacha, Alger Centre"
    birth_stamp_wilaya: str = "WILAYA 16"
    res_wilaya_header: str = "WILAYA D'ALGER  -  DAIRA DE SIDI M'HAMED"
    res_commune: str = "ALGER CENTRE"
    res_stamp_wilaya: str = "WILAYA 16"
    footer_text: str = "DOCUMENT SPECIMEN FACTICE - DEMONSTRATION HACKATHON BEA (DONNEES SYNTHETIQUES)"
    father_name: str = "Mohamed BENALI"
    mother_name: str = "Fatima Zohra MANSOUR"
    sex: str = "Masculin"
    profession: str = "Ingenieur Informatique"
    job_title: str = "Ingenieur Logiciel Senior"
    address_full: str = "16 Rue Didouche Mourad, Appt 04, 16000 Alger Centre"
    address_utility: str = "16 Rue Didouche Mourad, Appt 04, Alger Centre 16000"
    address_short: str = "16 Rue Didouche Mourad, Alger Centre"
    phone_display: str = "+213 550 11 22 33 (Demo)"
    employer_name: str = "EL DJAZAIR TECH SOLUTIONS SARL"
    employer_title: str = "El Djazair Tech Solutions SARL"
    employer_short: str = "El Djazair Tech SARL"
    employer_addr: str = "12 Parc Paradou, Hydra, Alger  |  RC: 16/00-0984512B19  |  NIF: 001916098451234"
    employer_city: str = "Hydra"
    hr_stamp_location: str = "HYDRA - ALGER"
    sonelgaz_dist: str = "SONELGAZ - DISTRIBUTION ALGER"
    sonelgaz_agency: str = "Direction de Distribution d'Alger Centre - Agence Didouche Mourad"
    sonelgaz_stamp_agency: str = "AGENCE ALGER CENTRE"
    bea_stamp_agency: str = "AGENCE 016 ALGER"
    cnas_num: str = "960514160042"
    hire_date: str = "01/03/2022"
    net_salary_str: str = "125,000.00 DZD"
    net_salary_words: str = "125,000.00 DZD (Cent vingt-cinq mille dinars)"
    sonelgaz_client_ref: str = "16004-89231-04   |   PDL : 160112045"
    sonelgaz_invoice_num: str = "2026-Q4-88412"
    apc_ref: str = "2026/0482/APC-AC"
    apc_verif: str = "APC-1601-0482"
    hr_ref: str = "RH/2026/AT-1194"
    sig_seed_offset: int = 0

    @property
    def res_commune_title(self) -> str:
        return self.res_commune.title()

    @property
    def res_commune_phrase(self) -> str:
        title = self.res_commune_title
        return f"d'{title}" if title[:1].lower() in {"a", "e", "i", "o", "u", "y", "h"} else f"de {title}"

    @property
    def full_upper_surname_first(self) -> str:
        return f"{self.surname.upper()} {self.given.upper()}"

    @property
    def full_upper_given_first(self) -> str:
        return f"{self.given.upper()} {self.surname.upper()}"

    @property
    def mr_name(self) -> str:
        prefix = "Mme." if self.sex.lower().startswith("f") else "M."
        return f"{prefix} {self.full_upper_given_first}"


def _load_pil_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibrib.ttf" if bold else r"C:\Windows\Fonts\calibri.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _draw_curved_text(
    base_img: Image.Image,
    text: str,
    radius: float,
    start_angle_deg: float,
    step_deg: float,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ink: tuple[int, int, int, int],
    top: bool = True,
) -> None:
    """Place each character rotated tangentially along a circular ring."""
    cx = cy = base_img.width // 2
    total_span = step_deg * max(len(text) - 1, 0)
    a0 = start_angle_deg - (total_span / 2.0) if top else start_angle_deg + (total_span / 2.0)
    for idx, ch in enumerate(text):
        angle_deg = a0 + idx * step_deg if top else a0 - idx * step_deg
        rad = math.radians(angle_deg)
        glyph = Image.new("RGBA", (44, 44), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glyph)
        gd.text((22, 22), ch, fill=ink, font=font, anchor="mm")
        rot_deg = -(angle_deg + 90) if top else -(angle_deg - 90)
        glyph_rot = glyph.rotate(rot_deg, resample=Image.BICUBIC, expand=True)
        gx = int(cx + radius * math.cos(rad) - glyph_rot.width / 2)
        gy = int(cy + radius * math.sin(rad) - glyph_rot.height / 2)
        base_img.alpha_composite(glyph_rot, (gx, gy))


def _apply_ink_distress(img: Image.Image, seed_key: str, margin: int = 10, dots: int = 950) -> None:
    """Simulate natural wet-ink texture variation so stamps do not appear flat."""
    rng = random.Random(hash(seed_key) & 0xFFFF)
    px = img.load()
    w, h = img.size
    for _ in range(dots):
        rx = rng.randint(margin, max(margin, w - margin - 1))
        ry = rng.randint(margin, max(margin, h - margin - 1))
        r, g, b, a = px[rx, ry]
        if a > 0:
            px[rx, ry] = (r, g, b, max(40, a - rng.randint(40, 140)))


def _make_circular_stamp(
    out_path: Path,
    top_text: str,
    center_text: str,
    bottom_text: str,
    rgb: tuple[int, int, int] = (24, 62, 168),
    angle: float = -8.0,
) -> Path:
    """Create a transparent circular wet-ink official stamp PNG with curved ring lettering."""
    size = 340
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx = cy = size // 2
    ink = (*rgb, 210)

    draw.ellipse((14, 14, size - 14, size - 14), outline=ink, width=6)
    draw.ellipse((24, 24, size - 24, size - 24), outline=ink, width=2)
    draw.ellipse((78, 78, size - 78, size - 78), outline=ink, width=3)

    f_ring = _load_pil_font(18, bold=True)
    f_center = _load_pil_font(22, bold=True)

    _draw_curved_text(img, top_text, radius=118.0, start_angle_deg=-90.0, step_deg=7.5, font=f_ring, ink=ink, top=True)
    _draw_curved_text(img, bottom_text, radius=118.0, start_angle_deg=90.0, step_deg=6.5, font=f_ring, ink=ink, top=False)

    draw = ImageDraw.Draw(img)
    for line_idx, line in enumerate(center_text.split("\n")):
        y_off = cy - 16 + line_idx * 28 if "\n" in center_text else cy
        draw.text((cx, y_off), line, fill=ink, font=f_center, anchor="mm")

    draw.text((48, cy), "*", fill=ink, font=_load_pil_font(28, bold=True), anchor="mm")
    draw.text((size - 48, cy), "*", fill=ink, font=_load_pil_font(28, bold=True), anchor="mm")

    _apply_ink_distress(img, top_text, margin=14, dots=950)

    rotated = img.rotate(angle, resample=Image.BICUBIC, expand=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rotated.save(out_path)
    return out_path


def _make_rect_stamp(
    out_path: Path,
    lines: list[str],
    rgb: tuple[int, int, int] = (20, 110, 58),
    angle: float = 4.0,
) -> Path:
    w, h = 420, 150
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    ink = (*rgb, 210)
    draw.rounded_rectangle((8, 8, w - 8, h - 8), radius=12, outline=ink, width=6)
    draw.rounded_rectangle((16, 16, w - 16, h - 16), radius=8, outline=ink, width=2)
    font = _load_pil_font(22, bold=True)
    step = (h - 44) // max(len(lines), 1)
    for i, line in enumerate(lines):
        draw.text((w // 2, 34 + i * step), line, fill=ink, font=font, anchor="mm")
    _apply_ink_distress(img, "|".join(lines), margin=8, dots=650)
    rotated = img.rotate(angle, resample=Image.BICUBIC, expand=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rotated.save(out_path)
    return out_path


def _make_signature_png(out_path: Path, seed: int = 1, rgb: tuple[int, int, int] = (15, 34, 96)) -> Path:
    """Draw a natural asymmetric handwritten fountain-pen signature PNG."""
    w, h = 380, 140
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    rng = random.Random(seed * 97)
    ink = (*rgb, 235)

    anchors = [
        (26, 98), (44, 34), (62, 18), (54, 88), (82, 46), (92, 90),
        (114, 62), (130, 82), (148, 52), (166, 84), (192, 64), (218, 78),
        (246, 56), (275, 76), (344, 64),
    ]
    dense_pts = []
    for i in range(len(anchors) - 1):
        x0, y0 = anchors[i]
        x1, y1 = anchors[i + 1]
        dx = rng.uniform(-6, 6)
        dy = rng.uniform(-7, 7)
        for s in range(10):
            t = s / 10.0
            px = x0 + (x1 - x0) * t + math.sin(t * math.pi) * dx
            py = y0 + (y1 - y0) * t + math.sin(t * math.pi) * dy
            dense_pts.append((px, py))
    dense_pts.append(anchors[-1])
    draw.line(dense_pts, fill=ink, width=4, joint="curve")

    slash = [(38 + i * 15, 112 - i * 1.1 + math.sin(i * 0.3) * 2.5) for i in range(17)]
    draw.line(slash, fill=ink, width=3, joint="curve")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    return out_path


def _new_pdf(watermark_footer: str = "DOCUMENT SPECIMEN FACTICE - DEMONSTRATION HACKATHON BEA (DONNEES SYNTHETIQUES)") -> FPDF:
    class MockupPDF(FPDF):
        def footer(self):
            self.set_y(-13)
            self.set_font("Helvetica", "I", 7.5)
            self.set_text_color(130, 135, 145)
            self.cell(0, 8, watermark_footer, align="C")

    pdf = MockupPDF()
    pdf.set_auto_page_break(auto=True, margin=16)
    return pdf


def _kv_row(pdf: FPDF, label: str, value: str, label_w: float = 68.0) -> None:
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(55, 65, 80)
    pdf.cell(label_w, 7.5, label)
    pdf.set_font("Helvetica", "", 10.5)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7.5, value, new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _draw_qr_matrix(pdf: FPDF, x: float, y: float, size: float = 24.0, seed: int = 42) -> None:
    rng = random.Random(seed)
    n = 15
    cell = size / n
    pdf.set_fill_color(20, 25, 35)
    for r in range(n):
        for c in range(n):
            in_tl = r < 4 and c < 4
            in_tr = r < 4 and c >= n - 4
            in_bl = r >= n - 4 and c < 4
            if in_tl or in_tr or in_bl or rng.random() < 0.46:
                pdf.rect(x + c * cell, y + r * cell, cell, cell, style="F")


def build_certificat_residence(profile: KycMockupProfile, out_dir: Path, stamps: dict, sigs: dict) -> Path:
    out = out_dir / "01_certificat_residence_apc.pdf"
    pdf = _new_pdf(profile.footer_text)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 11.5)
    pdf.set_text_color(15, 70, 45)
    pdf.cell(0, 6.5, "REPUBLIQUE ALGERIENNE DEMOCRATIQUE ET POPULAIRE", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(35, 45, 55)
    pdf.cell(0, 6, profile.res_wilaya_header, align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.cell(0, 6, f"COMMUNE D'{profile.res_commune}  (SERVICE ETAT CIVIL)" if profile.res_commune.startswith("A") else f"COMMUNE DE {profile.res_commune}  (SERVICE ETAT CIVIL)", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)
    pdf.set_draw_color(15, 95, 55)
    pdf.set_line_width(0.8)
    pdf.line(15, pdf.get_y(), 195, pdf.get_y())
    pdf.ln(6)

    pdf.set_fill_color(236, 245, 240)
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(12, 65, 38)
    pdf.cell(0, 12, "CERTIFICAT DE RESIDENCE", border=1, fill=True, align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(80, 90, 100)
    pdf.cell(0, 7, f"Ref. N. {profile.apc_ref}  |  Valable 3 mois a compter de la date de delivrance", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(5)

    pdf.set_font("Helvetica", "", 10.5)
    pdf.set_text_color(20, 25, 35)
    pdf.multi_cell(
        0,
        6.5,
        f"Le President de l'Assemblee Populaire Communale {profile.res_commune_phrase}, officier d'etat civil, "
        "certifie sur la foi des registres communaux et pieces justificatives produites que :",
    )
    pdf.ln(4)

    _kv_row(pdf, "Nom et Prenom :", profile.full_upper_surname_first)
    _kv_row(pdf, "NIN (18 chiffres) :", profile.nin)
    _kv_row(pdf, "Ne(e) le :", f"{profile.dob_short}   a : {profile.birth_place}")
    _kv_row(pdf, "Fils / Fille de :", f"{profile.father_name}   et de : {profile.mother_name}")
    _kv_row(pdf, "Nationalite :", "Algerienne")
    _kv_row(pdf, "Profession :", profile.profession)
    _kv_row(pdf, "Adresse de residence :", profile.address_full)
    pdf.ln(4)

    pdf.set_font("Helvetica", "I", 10)
    pdf.set_text_color(55, 65, 80)
    pdf.multi_cell(
        0,
        6,
        "En foi de quoi, le present certificat est delivre a l'interesse(e) pour servir et valoir ce que de droit "
        "(Dossier ouverture de compte bancaire / KYC).",
    )
    pdf.ln(8)

    y_sig = pdf.get_y()
    _draw_qr_matrix(pdf, 18, y_sig + 4, size=24, seed=101 + profile.sig_seed_offset)
    pdf.set_xy(18, y_sig + 30)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.cell(35, 5, f"Code Verif: {profile.apc_verif}")

    pdf.set_xy(112, y_sig)
    pdf.set_font("Helvetica", "B", 10.5)
    pdf.set_text_color(20, 25, 35)
    pdf.cell(78, 6, f"Fait a {profile.res_commune_title}, le : 20/11/2026", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_xy(112, y_sig + 8)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(78, 6, "P/ Le President de l'APC & Cachet Officiel", align="C")

    pdf.image(str(stamps["res_apc"]), x=104, y=y_sig + 14, w=44)
    pdf.image(str(sigs["apc"]), x=136, y=y_sig + 20, w=50)

    pdf.output(str(out))
    return out


def build_extrait_naissance_s12(profile: KycMockupProfile, out_dir: Path, stamps: dict, sigs: dict) -> Path:
    out = out_dir / "02_extrait_naissance_s12.pdf"
    pdf = _new_pdf(profile.footer_text)
    pdf.add_page()

    pdf.set_draw_color(18, 105, 62)
    pdf.set_line_width(1.2)
    pdf.rect(10, 10, 190, 266)
    pdf.set_line_width(0.3)
    pdf.rect(13, 13, 184, 260)

    pdf.set_xy(16, 18)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 75, 45)
    pdf.cell(0, 6, "REPUBLIQUE ALGERIENNE DEMOCRATIQUE ET POPULAIRE", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(45, 55, 65)
    pdf.cell(0, 5.5, "MINISTERE DE L'INTERIEUR, DES COLLECTIVITES LOCALES ET DE L'AMENAGEMENT DU TERRITOIRE", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)

    pdf.set_fill_color(22, 108, 64)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_x(18)
    pdf.cell(174, 11, "EXTRAIT DES REGISTRES DES ACTES DE NAISSANCE (N. 12)", fill=True, align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(5)

    rows = [
        ("Wilaya de naissance :", profile.birth_wilaya),
        ("Commune de naissance :", profile.birth_commune),
        ("Annee / N. d'Acte :", f"{profile.dob_year}  /  Acte N. {profile.act_number}"),
        ("NIN (National ID) :", profile.nin),
        ("Nom de famille :", profile.surname.upper()),
        ("Prenom(s) :", profile.given.upper()),
        ("Sexe :", profile.sex),
        ("Date de naissance :", profile.dob_long),
        ("Lieu de naissance :", profile.birth_hospital),
        ("Prenom & Nom du Pere :", profile.father_name),
        ("Prenom & Nom de la Mere :", profile.mother_name),
        ("Mentions marginales :", "Neant (Aucune mention)"),
    ]
    for k, v in rows:
        pdf.set_x(20)
        _kv_row(pdf, k, v, label_w=64)
        pdf.set_draw_color(225, 232, 228)
        pdf.line(20, pdf.get_y(), 190, pdf.get_y())
        pdf.ln(1.5)

    pdf.ln(8)
    y_sig = pdf.get_y()
    _draw_qr_matrix(pdf, 22, y_sig + 4, size=24, seed=202 + profile.sig_seed_offset)
    pdf.set_xy(22, y_sig + 30)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(70, 80, 90)
    s12_prefix = "09-22" if "09" in profile.birth_wilaya else "16-01"
    pdf.cell(42, 5, f"ID S12: {s12_prefix}-{profile.dob_year}-{profile.act_number}")

    pdf.set_xy(105, y_sig)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(20, 25, 35)
    pdf.cell(82, 6, f"Delivre a {profile.birth_commune.title()}, le : 18/11/2026", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_xy(105, y_sig + 8)
    pdf.cell(82, 6, "L'Officier de l'Etat Civil", align="C")

    pdf.image(str(stamps["apc"]), x=98, y=y_sig + 14, w=42)
    pdf.image(str(sigs["apc"]), x=132, y=y_sig + 18, w=50)

    pdf.output(str(out))
    return out


def build_facture_sonelgaz(profile: KycMockupProfile, out_dir: Path, stamps: dict, sigs: dict) -> Path:
    out = out_dir / "03_facture_sonelgaz_domicile.pdf"
    pdf = _new_pdf(profile.footer_text)
    pdf.add_page()

    pdf.set_fill_color(12, 62, 130)
    pdf.rect(10, 10, 190, 24, style="F")
    pdf.set_fill_color(235, 132, 24)
    pdf.rect(10, 34, 190, 3, style="F")

    pdf.set_xy(15, 14)
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(110, 8, profile.sonelgaz_dist, new_x=XPos.RIGHT, new_y=YPos.TOP)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, "FACTURE BIMESTRIELLE", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(15)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(110, 6, profile.sonelgaz_agency, new_x=XPos.RIGHT, new_y=YPos.TOP)
    pdf.cell(0, 6, f"Facture N. {profile.sonelgaz_invoice_num}", align="R")

    pdf.set_y(44)
    pdf.set_text_color(20, 25, 35)
    _kv_row(pdf, "Titulaire du contrat :", profile.mr_name)
    _kv_row(pdf, "Reference Client :", profile.sonelgaz_client_ref)
    _kv_row(pdf, "Adresse desservie :", profile.address_utility)
    _kv_row(pdf, "Periode de facturation :", "01/09/2026 au 31/10/2026   (Date d'emission : 12/11/2026)")
    _kv_row(pdf, "Date limite de paiement :", "27/11/2026")
    pdf.ln(5)

    headers = [("Energie / Rubrique", 68), ("Index / Qte", 42), ("Tarif Unitaire", 38), ("Montant HT (DZD)", 42)]
    pdf.set_fill_color(230, 238, 248)
    pdf.set_font("Helvetica", "B", 9.5)
    for title, width in headers:
        pdf.cell(width, 8, title, border=1, fill=True, align="C")
    pdf.ln()

    rows = [
        ("Electricite BT (Tranche 1+2)", "428 kWh", "4.18 DZD", "1,789.04"),
        ("Gaz Naturel (Tranche 1+2)", "1,180 th", "1.68 DZD", "1,982.40"),
        ("Prime Fixe & Entretien", "Bimestre", "-", "350.00"),
        ("TVA (9% / 19%) + Timbre", "Taxes", "-", "738.56"),
    ]
    pdf.set_font("Helvetica", "", 9.5)
    for r in rows:
        pdf.cell(68, 8, r[0], border=1)
        pdf.cell(42, 8, r[1], border=1, align="C")
        pdf.cell(38, 8, r[2], border=1, align="C")
        pdf.cell(42, 8, r[3], border=1, align="R")
        pdf.ln()

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(238, 246, 239)
    pdf.cell(148, 10, "TOTAL NET A PAYER TTC (DZD)", border=1, fill=True, align="R")
    pdf.cell(42, 10, "4,860.00 DZD", border=1, fill=True, align="R")
    pdf.ln(14)

    y_sig = pdf.get_y()
    _draw_qr_matrix(pdf, 16, y_sig, size=24, seed=303 + profile.sig_seed_offset)
    pdf.image(str(stamps["sonelgaz"]), x=65, y=y_sig - 2, w=62)
    pdf.set_xy(140, y_sig + 2)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(52, 6, "Visa Caissier Agence", align="C")
    pdf.image(str(sigs["agent"]), x=142, y=y_sig + 10, w=48)

    pdf.output(str(out))
    return out


def build_attestation_travail_fiche_paie(profile: KycMockupProfile, out_dir: Path, stamps: dict, sigs: dict) -> Path:
    out = out_dir / "04_attestation_travail_fiche_paie.pdf"
    pdf = _new_pdf(profile.footer_text)

    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_text_color(18, 48, 102)
    pdf.cell(0, 8, profile.employer_name, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(85, 95, 110)
    pdf.cell(0, 5.5, profile.employer_addr, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_draw_color(18, 48, 102)
    pdf.set_line_width(0.7)
    pdf.line(12, pdf.get_y() + 2, 198, pdf.get_y() + 2)
    pdf.ln(10)

    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 10, "ATTESTATION DE TRAVAIL & DE SALAIRE", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.cell(0, 6, f"Ref: {profile.hr_ref}  |  {profile.employer_city}, le 24/11/2026", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(8)

    pdf.set_font("Helvetica", "", 10.5)
    pdf.multi_cell(
        0,
        6.5,
        f"Nous soussignes, Direction des Ressources Humaines d'{profile.employer_title}, "
        "certifions par la presente que l'employe(e) ci-apres designe(e) fait partie de nos effectifs :",
    )
    pdf.ln(5)

    _kv_row(pdf, "Nom et Prenom :", profile.mr_name)
    _kv_row(pdf, "Ne(e) le :", f"{profile.dob_short} a {profile.birth_place}")
    _kv_row(pdf, "NIN :", profile.nin)
    _kv_row(pdf, "N. Immatriculation CNAS :", profile.cnas_num)
    _kv_row(pdf, "Adresse :", profile.address_short)
    _kv_row(pdf, "Poste occupe :", profile.job_title)
    _kv_row(pdf, "Type de contrat :", "CDI (Contrat a Duree Indeterminee)")
    _kv_row(pdf, "Date d'entree :", f"{profile.hire_date} (Toujours en poste a ce jour)")
    _kv_row(pdf, "Salaire Net Mensuel :", profile.net_salary_words)
    pdf.ln(6)

    pdf.multi_cell(
        0,
        6.5,
        "Cette attestation est delivree a l'interesse(e) sur sa demande pour servir a la constitution de son dossier "
        "bancaire aupres de la Banque Exterieure d'Algerie (BEA).",
    )
    pdf.ln(10)

    y_sig = pdf.get_y()
    pdf.set_xy(112, y_sig)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(75, 6, "Le Directeur des Ressources Humaines", align="C")
    pdf.image(str(stamps["hr"]), x=95, y=y_sig + 10, w=46)
    pdf.image(str(sigs["hr"]), x=132, y=y_sig + 16, w=50)

    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_text_color(18, 48, 102)
    pdf.cell(0, 9, "BULLETIN DE PAIE  -  MOIS DE NOVEMBRE 2026", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(60, 70, 85)
    pdf.cell(
        0,
        6,
        f"Employeur : {profile.employer_title}  |  Employe : {profile.full_upper_surname_first} (NIN: {profile.nin})",
        align="C",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.ln(6)

    pdf.set_fill_color(232, 238, 248)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(85, 8, "Rubrique", border=1, fill=True)
    pdf.cell(35, 8, "Base / Taux", border=1, fill=True, align="C")
    pdf.cell(35, 8, "Gains (DZD)", border=1, fill=True, align="R")
    pdf.cell(35, 8, "Retenues (DZD)", border=1, fill=True, align="R")
    pdf.ln()

    pay_rows = [
        ("Salaire de base mensuel", "173.33 h", "110,000.00", "-"),
        ("Indemnite d'experience prof. (IEP)", "16%", "18,000.00", "-"),
        ("Prime de panier et transport", "22 j", "12,000.00", "-"),
        ("Cotisation Securite Sociale (CNAS)", "9.00%", "-", "12,600.00"),
        ("Impot sur le Revenu Global (IRG)", "Bareme", "-", "2,400.00"),
    ]
    pdf.set_font("Helvetica", "", 9.5)
    for rub, base, gain, ret in pay_rows:
        pdf.cell(85, 8, rub, border=1)
        pdf.cell(35, 8, base, border=1, align="C")
        pdf.cell(35, 8, gain, border=1, align="R")
        pdf.cell(35, 8, ret, border=1, align="R")
        pdf.ln()

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(235, 246, 239)
    pdf.cell(120, 10, "SALAIRE NET A PAYER (VIREMENT BEA)", border=1, fill=True, align="R")
    pdf.cell(70, 10, profile.net_salary_str, border=1, fill=True, align="R")
    pdf.ln(14)

    y_p2 = pdf.get_y()
    pdf.image(str(stamps["hr"]), x=100, y=y_p2, w=45)
    pdf.image(str(sigs["hr"]), x=138, y=y_p2 + 6, w=48)

    pdf.output(str(out))
    return out


def build_bea_kyc_form(profile: KycMockupProfile, out_dir: Path, stamps: dict, sigs: dict) -> Path:
    out = out_dir / "05_formulaire_kyc_bea.pdf"
    pdf = _new_pdf(profile.footer_text)
    pdf.add_page()

    pdf.set_fill_color(13, 88, 52)
    pdf.rect(10, 10, 190, 22, style="F")
    pdf.set_xy(15, 13)
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(120, 8, "BANQUE EXTERIEURE D'ALGERIE (BEA)", new_x=XPos.RIGHT, new_y=YPos.TOP)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 8, "FORMULAIRE KYC PARTICULIER", align="R")
    pdf.set_xy(15, 22)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.cell(0, 6, "Ouverture de Compte Cheque DZD & Enrolement Identite Numerique")

    pdf.set_y(38)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(236, 244, 240)
    pdf.cell(0, 8, "1. IDENTIFICATION DU CLIENT", border=1, fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)
    _kv_row(pdf, "Nom / Prenom :", profile.full_upper_surname_first)
    _kv_row(pdf, "NIN / CNIBE :", f"{profile.nin}   (Delivree le {profile.cnibe_issue_date})")
    _kv_row(pdf, "Date & Lieu de naissance :", f"{profile.dob_short} a {profile.birth_place}")
    _kv_row(pdf, "Adresse actuelle :", profile.address_utility)
    _kv_row(pdf, "Telephone mobile :", profile.phone_display)
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, "2. SITUATION FINANCIERE & ORIGINE DES FONDS (LAB/FT)", border=1, fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)
    _kv_row(pdf, "Activite professionnelle :", f"Salarie CDI - {profile.job_title} ({profile.employer_short})")
    _kv_row(pdf, "Revenu mensuel net :", f"{profile.net_salary_str} / mois")
    _kv_row(pdf, "Origine des fonds :", "Domiciliation de salaire")
    _kv_row(pdf, "Objet du compte :", "Gestion courante, paiements QR marchands & virements P2P")
    _kv_row(pdf, "Personne Politiquement Exposee :", "[X] Non   [ ] Oui")
    _kv_row(pdf, "Beneficiaire effectif :", "[X] Compte ouvert pour compte propre")
    pdf.ln(4)

    pdf.set_font("Helvetica", "", 9.5)
    pdf.multi_cell(
        0,
        5.5,
        "Je declare sur l'honneur l'exactitude des renseignements fournis ci-dessus et autorise la BEA "
        "a proceder a la verification biometrique et documentaire de mon dossier conformement aux exigences reglementaires.",
    )
    pdf.ln(8)

    y_sig = pdf.get_y()
    pdf.set_xy(16, y_sig)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(80, 6, "Signature du Client (Lu et approuve) :", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(16)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(80, 5, f"{profile.res_commune_title}, le 26/11/2026")
    pdf.image(str(sigs["client"]), x=16, y=y_sig + 14, w=56)

    pdf.set_xy(112, y_sig)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(80, 6, "Visa Conformite & Agence BEA :", align="C")
    pdf.image(str(stamps["bea"]), x=116, y=y_sig + 12, w=66)

    pdf.output(str(out))
    return out


def build_anomalous_fraud_sample(profile: KycMockupProfile, out_dir: Path) -> Path:
    """Deliberately suspicious KYC document (no stamp, no signature, mismatched city & edited font color)."""
    out = out_dir / "06_anomalous_fraud_test.pdf"
    pdf = _new_pdf("MOCKUP DE FRAUDE / ANOMALIE POUR TEST DE REJET KYC (NE PAS VALIDER)")
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(0, 10, "CERTIFICAT DE RESIDENCE & SALAIRE", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(6)

    _kv_row(pdf, "Nom complet :", profile.full_upper_given_first)
    _kv_row(pdf, "NIN :", profile.nin)
    pdf.set_font("Courier", "B", 11)
    pdf.set_text_color(185, 25, 25)
    pdf.cell(0, 8, "Adresse : 99 Rue Inconnue, ORAN (Modifie manuellement)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10.5)
    pdf.set_text_color(20, 20, 20)
    _kv_row(pdf, "Salaire Net Declare :", "950,000.00 DZD / mois (Aucun justificatif joint)")
    _kv_row(pdf, "Date du document :", "14/01/2023 (Expire > 3 mois)")
    pdf.ln(14)
    pdf.set_font("Helvetica", "I", 9.5)
    pdf.set_text_color(140, 140, 140)
    pdf.cell(0, 8, "[Aucun cachet officiel ni signature manuscrite - Cas test anomalie KYC]")

    pdf.output(str(out))
    return out


def render_previews(pdf_paths: list[Path], preview_dir: Path) -> list[Path]:
    preview_dir.mkdir(parents=True, exist_ok=True)
    png_paths = []
    for pdf_path in pdf_paths:
        doc = fitz.open(str(pdf_path))
        for page_idx, page in enumerate(doc):
            pix = page.get_pixmap(dpi=150)
            out_png = preview_dir / f"{pdf_path.stem}_p{page_idx + 1}.png"
            pix.save(str(out_png))
            png_paths.append(out_png)
        doc.close()
    return png_paths


def generate_mockups_for_profile(profile: KycMockupProfile, out_dir: Path) -> tuple[list[Path], list[Path]]:
    assets_dir = out_dir / "_assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    stamps = {
        "res_apc": _make_circular_stamp(
            assets_dir / "stamp_res_apc.png",
            f"APC {profile.res_commune}",
            f"ETAT CIVIL\n{profile.res_stamp_wilaya}",
            "REPUBLIQUE ALGERIENNE",
            rgb=(24, 58, 165),
            angle=-9.0,
        ),
        "apc": _make_circular_stamp(
            assets_dir / "stamp_apc.png",
            f"APC {profile.birth_commune}",
            f"ETAT CIVIL\n{profile.birth_stamp_wilaya}",
            "REPUBLIQUE ALGERIENNE",
            rgb=(24, 58, 165),
            angle=-9.0,
        ),
        "hr": _make_circular_stamp(
            assets_dir / "stamp_hr.png",
            profile.employer_short.upper(),
            "DIRECTION\nRH",
            profile.hr_stamp_location,
            rgb=(18, 46, 118),
            angle=6.0,
        ),
        "sonelgaz": _make_rect_stamp(
            assets_dir / "stamp_sonelgaz.png",
            ["SONELGAZ - PAYE", profile.sonelgaz_stamp_agency, "22 NOV 2026"],
            rgb=(22, 112, 62),
            angle=-5.0,
        ),
        "bea": _make_rect_stamp(
            assets_dir / "stamp_bea.png",
            ["BEA - CONFORMITE KYC", "DOSSIER VERIFIE", profile.bea_stamp_agency],
            rgb=(14, 95, 52),
            angle=3.0,
        ),
    }

    off = profile.sig_seed_offset
    sigs = {
        "apc": _make_signature_png(assets_dir / "sig_apc.png", seed=11 + off, rgb=(18, 42, 110)),
        "agent": _make_signature_png(assets_dir / "sig_agent.png", seed=23 + off, rgb=(25, 35, 85)),
        "hr": _make_signature_png(assets_dir / "sig_hr.png", seed=37 + off, rgb=(16, 36, 98)),
        "client": _make_signature_png(assets_dir / "sig_client.png", seed=51 + off, rgb=(20, 28, 70)),
    }

    pdfs = [
        build_certificat_residence(profile, out_dir, stamps, sigs),
        build_extrait_naissance_s12(profile, out_dir, stamps, sigs),
        build_facture_sonelgaz(profile, out_dir, stamps, sigs),
        build_attestation_travail_fiche_paie(profile, out_dir, stamps, sigs),
        build_bea_kyc_form(profile, out_dir, stamps, sigs),
        build_anomalous_fraud_sample(profile, out_dir),
    ]
    previews_local = render_previews(pdfs, out_dir / "previews")
    return pdfs, previews_local


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic BEA KYC PDF mockups")
    parser.add_argument("--surname", default="BENALI")
    parser.add_argument("--given", default="KARIM")
    parser.add_argument("--nin", default=None)
    parser.add_argument("--dob", default=None, help="DD/MM/YYYY")
    parser.add_argument("--issue-date", default=None, help="DD/MM/YYYY")
    parser.add_argument("--birth-wilaya", default=None)
    parser.add_argument("--birth-place", default=None)
    parser.add_argument("--birth-commune", default=None)
    parser.add_argument("--birth-hospital", default=None)
    parser.add_argument("--birth-stamp-wilaya", default=None)
    parser.add_argument("--res-commune", default=None)
    parser.add_argument("--res-wilaya-header", default=None)
    parser.add_argument("--res-stamp-wilaya", default=None)
    parser.add_argument("--address", default=None)
    parser.add_argument("--phone", default=None)
    parser.add_argument("--profession", default=None)
    parser.add_argument("--job", default=None)
    parser.add_argument("--employer", default=None)
    parser.add_argument("--employer-title", default=None)
    parser.add_argument("--employer-short", default=None)
    parser.add_argument("--employer-addr", default=None)
    parser.add_argument("--employer-city", default=None)
    parser.add_argument("--hr-stamp-loc", default=None)
    parser.add_argument("--hire-date", default=None)
    parser.add_argument("--sonelgaz-dist", default=None)
    parser.add_argument("--sonelgaz-agency", default=None)
    parser.add_argument("--sonelgaz-stamp", default=None)
    parser.add_argument("--bea-stamp", default=None)
    parser.add_argument("--salary", default=None)
    parser.add_argument("--clean-footer", action="store_true")
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()

    surname = args.surname.strip().upper()
    given = args.given.strip().upper()
    is_default_karim = surname == "BENALI" and given == "KARIM" and not any(
        [
            args.nin,
            args.dob,
            args.issue_date,
            args.birth_wilaya,
            args.birth_place,
            args.birth_commune,
            args.birth_hospital,
            args.birth_stamp_wilaya,
            args.res_commune,
            args.res_wilaya_header,
            args.res_stamp_wilaya,
            args.address,
            args.phone,
            args.profession,
            args.job,
            args.employer,
            args.employer_title,
            args.employer_short,
            args.employer_addr,
            args.employer_city,
            args.hr_stamp_loc,
            args.hire_date,
            args.sonelgaz_dist,
            args.sonelgaz_agency,
            args.sonelgaz_stamp,
            args.bea_stamp,
            args.salary,
            args.clean_footer,
            args.out_dir,
        ]
    )

    if is_default_karim:
        profile = KycMockupProfile()
        out_dir = DEFAULT_MOCKUP_DIR
    else:
        slug = re.sub(r"[^a-z0-9]+", "_", f"{given}_{surname}".lower()).strip("_")
        dob_short = args.dob or "15/03/1994"
        dob_year = dob_short.split("/")[-1] if "/" in dob_short else "1994"
        nin_year_code = dob_year[1:4] if len(dob_year) == 4 else "994"
        res_commune = (args.res_commune or "EL BIAR").upper()
        is_oran = "ORAN" in (args.res_wilaya_header or "ALGER").upper() or res_commune == "ORAN"
        profile = KycMockupProfile(
            surname=surname,
            given=given,
            nin=args.nin or f"10{nin_year_code}0016033440002",
            cnibe_issue_date=args.issue_date or "18/05/2026",
            dob_short=dob_short,
            dob_long=f"{dob_short} a 09h30",
            dob_year=dob_year,
            act_number="01427",
            birth_wilaya=args.birth_wilaya or "ALGER (16)",
            birth_place=args.birth_place or "El Biar, Alger (Wilaya 16)",
            birth_commune=(args.birth_commune or "EL BIAR").upper(),
            birth_hospital=args.birth_hospital or "CHU Mustapha Pacha, Alger",
            birth_stamp_wilaya=(args.birth_stamp_wilaya or "WILAYA 16").upper(),
            res_wilaya_header=args.res_wilaya_header or ("WILAYA D'ORAN  -  DAIRA D'ORAN" if is_oran else "WILAYA D'ALGER  -  DAIRA DE BOUZAREAH"),
            res_commune=res_commune,
            res_stamp_wilaya=(args.res_stamp_wilaya or ("WILAYA 31" if is_oran else "WILAYA 16")).upper(),
            father_name=f"Kamel {surname}",
            mother_name="Nadia MERABET",
            profession=args.profession or args.job or "Ingenieur Logiciel Senior (Software Engineer)",
            job_title=args.job or "Software Engineer (Ingenieur Logiciel)",
            address_full=args.address or "22 Rue des Freres Bouadou, 16030 El Biar, Alger",
            address_utility=args.address or "22 Rue des Freres Bouadou, El Biar, Alger 16030",
            address_short=args.address or "22 Rue des Freres Bouadou, Alger",
            phone_display=args.phone or "+213 550 99 88 11",
            employer_name=args.employer or "ALGERIA DIGITAL CORP SARL",
            employer_title=args.employer_title or args.employer or "Algeria Digital Corp SARL",
            employer_short=args.employer_short or "Algeria Digital Corp",
            employer_addr=args.employer_addr or "14 Rue Hassiba Ben Bouali, 16000 Alger  |  NIF: 400016000998877  |  Tel: +213 21 65 44 10",
            employer_city=args.employer_city or "Alger",
            hr_stamp_location=(args.hr_stamp_loc or "ALGER CENTRE - ALGER").upper(),
            sonelgaz_dist=(args.sonelgaz_dist or ("SONELGAZ - DISTRIBUTION ORAN" if is_oran else "SONELGAZ - DISTRIBUTION ALGER")).upper(),
            sonelgaz_agency=args.sonelgaz_agency or ("Direction de Distribution d'Oran - Agence Es Senia" if is_oran else "Direction de Distribution d'Alger Centre - Agence El Biar"),
            sonelgaz_stamp_agency=(args.sonelgaz_stamp or ("AGENCE ORAN CENTRE" if is_oran else "AGENCE EL BIAR ALGER")).upper(),
            bea_stamp_agency=(args.bea_stamp or ("AGENCE 031 ORAN" if is_oran else "AGENCE 016 ALGER")).upper(),
            cnas_num="940315160022",
            hire_date=args.hire_date or "01/04/2023",
            net_salary_str=args.salary or "140,000.00 DZD",
            net_salary_words=f"{args.salary} (Salaire net mensuel)" if args.salary else "140,000.00 DZD (Cent quarante mille dinars)",
            sonelgaz_client_ref="31002-88410-07   |   PDL : 310028410" if is_oran else "16030-91408-04   |   PDL : 160308209",
            sonelgaz_invoice_num="2026-Q4-91735",
            apc_ref="2026/0412/APC-OR" if is_oran else "2026/0412/APC-EB",
            apc_verif="APC-3101-0412" if is_oran else "APC-1603-0412",
            hr_ref="RH/2026/AT-1342",
            footer_text="" if args.clean_footer else "Banque Exterieure d'Algerie (BEA) - Dossier KYC Digital (Demo)",
            sig_seed_offset=10,
        )
        out_dir = Path(args.out_dir) if args.out_dir else PROJECT_ROOT / "demo" / "synthetic_bea" / f"mockups_{slug}"

    pdfs, previews_local = generate_mockups_for_profile(profile, out_dir)
    print(f"Generated {len(pdfs)} mockup PDFs and {len(previews_local)} preview PNGs in: {out_dir}")
    for p in pdfs:
        print(" PDF:", p.name)


if __name__ == "__main__":
    main()
