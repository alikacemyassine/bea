"""
Video ID Card Capture, Quality Gating, Deep OCR, NIN & ICAO TD1 MRZ Validation.

Handles filming/checking both the front and back of an ID card (e.g. Algerian
biometric CNIBE), verifying lighting, blur, glare, 4-corner framing, homography
rectification, Deep OCR extraction, 18-digit NIN format checks, and ICAO Doc
9303 TD1 MRZ check digits.
"""
from datetime import datetime
import os
import re
import time
import cv2
import numpy as np
from pipeline.config_loader import parse_json_response
from pipeline.extractor import _vision_chat
from pipeline.name_matcher import match_names
from pipeline.ocr import run_ocr


# ─────────────────────────────────────────────────────────────────────────────
# 1. OpenCV Quality Gates & Perspective Rectification
# ─────────────────────────────────────────────────────────────────────────────

def _order_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]   # top-left
    rect[2] = pts[np.argmax(s)]   # bottom-right
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]  # top-right
    rect[3] = pts[np.argmax(diff)]  # bottom-left
    return rect


def four_point_transform(image: np.ndarray, pts: np.ndarray, expand_ratio: float = 0.03) -> np.ndarray:
    """Warp a 4-corner ID card region into a flat landscape rectangle with slight edge margin."""
    rect = _order_points(pts.astype("float32"))
    if expand_ratio > 0:
        center = rect.mean(axis=0)
        rect = center + (rect - center) * (1.0 + expand_ratio)
        h_img, w_img = image.shape[:2]
        rect[:, 0] = np.clip(rect[:, 0], 0, max(w_img - 1, 0))
        rect[:, 1] = np.clip(rect[:, 1], 0, max(h_img - 1, 0))
    tl, tr, br, bl = rect

    width_a = np.linalg.norm(br - bl)
    width_b = np.linalg.norm(tr - tl)
    max_w = max(int(width_a), int(width_b), 1)

    height_a = np.linalg.norm(tr - br)
    height_b = np.linalg.norm(tl - bl)
    max_h = max(int(height_a), int(height_b), 1)

    dst = np.array(
        [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
        dtype="float32",
    )
    matrix = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(image, matrix, (max_w, max_h))
    if warped.shape[0] > warped.shape[1] * 1.15:
        warped = cv2.rotate(warped, cv2.ROTATE_90_CLOCKWISE)
    return warped


class IDCardQualityGate:
    """Evaluates lighting, blur, specular glare, and 4-corner ID framing."""

    def __init__(
        self,
        min_brightness: float = 55.0,
        max_brightness: float = 215.0,
        min_laplacian_var: float = 65.0,
        max_glare_ratio: float = 0.035,
        min_area_ratio: float = 0.08,
    ):
        self.min_brightness = min_brightness
        self.max_brightness = max_brightness
        self.min_laplacian_var = min_laplacian_var
        self.max_glare_ratio = max_glare_ratio
        self.min_area_ratio = min_area_ratio

    def check_brightness(self, img_bgr: np.ndarray) -> tuple[bool, float, str]:
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        mean_val = float(np.mean(gray))
        if mean_val < self.min_brightness:
            return False, round(mean_val, 2), "Too dark — move to brighter light"
        if mean_val > self.max_brightness:
            return False, round(mean_val, 2), "Overexposed — reduce direct light"
        return True, round(mean_val, 2), "Brightness OK"

    def check_blur(self, img_bgr: np.ndarray) -> tuple[bool, float, str]:
        h, w = img_bgr.shape[:2]
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        if w > 640:
            scale = 640.0 / float(w)
            gray = cv2.resize(gray, (640, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        if var < self.min_laplacian_var:
            return False, round(var, 2), f"Blurry ({var:.1f}) — hold steady"
        return True, round(var, 2), f"Sharp ({var:.1f})"

    def check_glare(self, img_bgr: np.ndarray, threshold: int = 245) -> tuple[bool, float, str]:
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        ratio = float(np.sum(gray > threshold)) / max(gray.size, 1)
        if ratio > self.max_glare_ratio:
            return False, round(ratio, 4), f"Glare detected ({ratio*100:.1f}%) — tilt card"
        return True, round(ratio, 4), "Glare OK"

    @staticmethod
    def guide_box_rect(frame_shape: tuple[int, ...], width_fraction: float = 0.62) -> tuple[int, int, int, int]:
        """Compute an ISO ID-1 (1.586:1) centered target box `(x1, y1, x2, y2)`."""
        h, w = frame_shape[:2]
        box_w = int(w * width_fraction)
        box_h = int(box_w / 1.586)
        if box_h > int(h * 0.72):
            box_h = int(h * 0.72)
            box_w = int(box_h * 1.586)
        x1 = max(0, (w - box_w) // 2)
        y1 = max(0, (h - box_h) // 2)
        return x1, y1, min(w, x1 + box_w), min(h, y1 + box_h)

    def detect_card_quad(self, frame_bgr: np.ndarray) -> np.ndarray | None:
        """
        Detect an ID card quadrilateral using LAB luminance/chrominance edge maps +
        convexHull + multi-epsilon approxPolyDP with minAreaRect extent fallback.
        """
        h, w = frame_bgr.shape[:2]
        proc_scale = 640.0 / max(w, 1) if w > 800 else 1.0
        small = (
            cv2.resize(frame_bgr, (max(1, int(w * proc_scale)), max(1, int(h * proc_scale))), interpolation=cv2.INTER_AREA)
            if proc_scale < 1.0
            else frame_bgr
        )
        sh, sw = small.shape[:2]
        frame_area = sh * sw

        lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
        l_ch, _a_ch, b_ch = cv2.split(lab)
        l_clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l_ch)
        b_clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(b_ch)

        maps = (
            cv2.Canny(cv2.GaussianBlur(l_clahe, (5, 5), 0), 40, 130),
            cv2.Canny(cv2.GaussianBlur(l_clahe, (5, 5), 0), 22, 85),
            cv2.Canny(cv2.GaussianBlur(b_clahe, (5, 5), 0), 30, 100),
            cv2.threshold(cv2.GaussianBlur(b_ch, (7, 7), 0), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1],
            cv2.adaptiveThreshold(
                cv2.GaussianBlur(l_clahe, (5, 5), 0),
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY_INV,
                21,
                5,
            ),
        )
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))

        best_poly = None
        best_poly_area = 0.0
        best_rect = None
        best_rect_area = 0.0

        for edge_map in maps:
            closed = cv2.morphologyEx(edge_map, cv2.MORPH_CLOSE, kernel, iterations=2)
            contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            contours = sorted(contours, key=cv2.contourArea, reverse=True)

            for cnt in contours[:15]:
                hull = cv2.convexHull(cnt)
                area = cv2.contourArea(hull)
                if area < frame_area * self.min_area_ratio or area > frame_area * 0.90:
                    continue

                peri = cv2.arcLength(hull, True)
                matched_4 = None
                for eps in (0.02, 0.03, 0.04, 0.05):
                    approx = cv2.approxPolyDP(hull, eps * peri, True)
                    if len(approx) == 4 and cv2.isContourConvex(approx):
                        pts = approx.reshape(4, 2)
                        _, _, bw, bh = cv2.boundingRect(pts)
                        aspect = max(bw, bh) / max(min(bw, bh), 1)
                        if 1.25 <= aspect <= 1.95:
                            matched_4 = pts
                            break

                rect = cv2.minAreaRect(hull)
                rw, rh = rect[1]
                rect_area = rw * rh
                if rw <= 0 or rh <= 0 or rect_area <= 0:
                    continue
                r_aspect = max(rw, rh) / max(min(rw, rh), 1.0)
                extent = cv2.contourArea(cnt) / rect_area

                if matched_4 is not None and extent >= 0.72 and area > best_poly_area:
                    best_poly = matched_4
                    best_poly_area = area
                elif 1.30 <= r_aspect <= 1.90 and extent >= 0.75 and rect_area > best_rect_area:
                    best_rect = np.int32(cv2.boxPoints(rect))
                    best_rect_area = rect_area

        chosen = best_poly if best_poly is not None else best_rect
        if chosen is not None and proc_scale < 1.0:
            chosen = np.int32(np.round(chosen / proc_scale))
        return chosen

    def evaluate_frame(self, frame_bgr: np.ndarray, allow_full_frame: bool = False) -> dict:
        """Run all quality gates and rectify the ID card when detected."""
        quad = self.detect_card_quad(frame_bgr)
        if quad is not None:
            warped = four_point_transform(frame_bgr, quad)
            card_found = True
        elif allow_full_frame:
            warped = frame_bgr.copy()
            card_found = True
        else:
            return {
                "passed": False,
                "card_found": False,
                "warped_card": None,
                "quad": None,
                "messages": ["Position all 4 corners of ID card inside frame"],
            }

        ok_b, b_val, b_msg = self.check_brightness(warped)
        ok_s, s_val, s_msg = self.check_blur(warped)
        ok_g, g_val, g_msg = self.check_glare(warped)
        passed = bool(card_found and ok_b and ok_s and ok_g)

        return {
            "passed": passed,
            "card_found": card_found,
            "warped_card": warped,
            "quad": quad.tolist() if quad is not None else None,
            "metrics": {
                "brightness": b_val,
                "sharpness": s_val,
                "glare_ratio": g_val,
            },
            "messages": [m for ok, m in [(ok_b, b_msg), (ok_s, s_msg), (ok_g, g_msg)] if not ok] or ["Card quality OK"],
        }


# ─────────────────────────────────────────────────────────────────────────────
# 2. ICAO Doc 9303 TD1 MRZ Checksum & Algerian 18-Digit NIN Format Check
# ─────────────────────────────────────────────────────────────────────────────

_MRZ_WEIGHTS = (7, 3, 1)


def _mrz_char_value(ch: str) -> int:
    if ch == "<":
        return 0
    if "0" <= ch <= "9":
        return ord(ch) - ord("0")
    if "A" <= ch <= "Z":
        return ord(ch) - ord("A") + 10
    return 0


def compute_mrz_check_digit(field: str) -> str:
    """Compute ICAO Doc 9303 weighted (7, 3, 1) mod-10 check digit."""
    total = sum(_mrz_char_value(ch) * _MRZ_WEIGHTS[i % 3] for i, ch in enumerate(field))
    return str(total % 10)


def _parse_mrz_yymmdd(yymmdd: str, is_expiry: bool = False) -> str | None:
    if not re.fullmatch(r"\d{6}", yymmdd):
        return None
    yy, mm, dd = int(yymmdd[0:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    current_yy = datetime.now().year % 100
    if is_expiry:
        year = 2000 + yy if yy <= 60 else 1900 + yy
    else:
        year = 2000 + yy if yy <= current_yy else 1900 + yy
    try:
        return datetime(year, mm, dd).strftime("%Y-%m-%d")
    except ValueError:
        return None


def parse_and_verify_td1_mrz(mrz_lines: list[str] | str) -> dict:
    """
    Parse and mathematically verify a 3-line ICAO TD1 MRZ (30 chars/line).
    Used on the back of biometric national ID cards (including Algerian CNIBE).
    """
    if isinstance(mrz_lines, str):
        lines = [ln.strip().upper().replace(" ", "") for ln in mrz_lines.splitlines() if ln.strip()]
    else:
        lines = [str(ln).strip().upper().replace(" ", "") for ln in mrz_lines if str(ln).strip()]

    lines = [ln for ln in lines if len(ln) >= 28]
    if len(lines) < 3:
        return {"present": False, "valid": False, "error": "TD1 MRZ requires 3 lines of 30 chars"}

    l1_raw, l2_raw, l3_raw = lines[:3]
    l1 = l1_raw.ljust(30, "<")[:30]
    # Vision OCR frequently inserts/drops 1 filler '<' in TD1 line 2 before the final composite digit.
    if len(l2_raw) != 30 and re.fullmatch(r"\d{7}[MF<]\d{7}[A-Z<]{3}.+\d", l2_raw):
        opt2_body = l2_raw[18:-1].ljust(11, "<")[:11]
        l2 = l2_raw[:18] + opt2_body + l2_raw[-1]
    else:
        l2 = l2_raw.ljust(30, "<")[:30]
    l3 = l3_raw.ljust(30, "<")[:30]

    doc_num_raw = l1[5:14]
    doc_num_cd = l1[14]
    doc_num_ok = compute_mrz_check_digit(doc_num_raw) == doc_num_cd

    dob_raw = l2[0:6]
    dob_cd = l2[6]
    dob_ok = compute_mrz_check_digit(dob_raw) == dob_cd

    sex = l2[7] if l2[7] in {"M", "F", "<"} else None

    exp_raw = l2[8:14]
    exp_cd = l2[14]
    exp_ok = compute_mrz_check_digit(exp_raw) == exp_cd

    composite_str = l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29]
    composite_cd = l2[29]
    if composite_cd.isdigit():
        composite_ok: bool | None = compute_mrz_check_digit(composite_str) == composite_cd
    else:
        # Some real CNIBE scans crop or omit the trailing pos-30 composite digit ('<');
        # only accept without it when all 3 primary ICAO check digits strictly pass.
        composite_ok = None

    name_parts = l3.split("<<", 1)
    surname = name_parts[0].replace("<", " ").strip()
    given_names = name_parts[1].replace("<", " ").strip() if len(name_parts) > 1 else ""

    return {
        "present": True,
        "valid": bool(doc_num_ok and dob_ok and exp_ok and (composite_ok if composite_ok is not None else True)),
        "checks": {
            "document_number": doc_num_ok,
            "date_of_birth": dob_ok,
            "expiry_date": exp_ok,
            "composite": composite_ok,
        },
        "document_code": l1[0:2].replace("<", ""),
        "issuing_country": l1[2:5].replace("<", ""),
        "document_number": doc_num_raw.replace("<", ""),
        "optional_data_l1": l1[15:30].replace("<", ""),
        "date_of_birth": _parse_mrz_yymmdd(dob_raw, is_expiry=False),
        "sex": sex,
        "expiry_date": _parse_mrz_yymmdd(exp_raw, is_expiry=True),
        "nationality": l2[15:18].replace("<", ""),
        "surname": surname,
        "given_names": given_names,
        "full_name": f"{given_names} {surname}".strip(),
    }


def validate_algerian_nin_format(nin: str | None, printed_dob: str | None = None) -> dict:
    """
    Validate 18-digit Algerian NIN format without inventing proprietary checksums.
    Positions 3-5 encode birth-register inscription year (soft consistency hint).
    """
    cleaned = re.sub(r"[\s-]+", "", nin or "")
    if not re.fullmatch(r"\d{18}", cleaned):
        return {
            "nin": cleaned,
            "format_valid": False,
            "inscription_year_hint": None,
            "dob_year_consistent": None,
            "error": "Algerian NIN must contain exactly 18 digits",
        }

    year_code = cleaned[2:5]
    year_num = int(year_code)
    if year_code[0] == "0":
        inscription_year = 2000 + year_num
    elif year_code[0] in ("8", "9"):
        inscription_year = 1000 + year_num
    else:
        inscription_year = None

    dob_consistent = None
    if inscription_year and printed_dob and re.match(r"^\d{4}", printed_dob):
        dob_year = int(printed_dob[:4])
        # Registration year usually matches birth year (allow tolerance for late/presumed acts)
        dob_consistent = abs(inscription_year - dob_year) <= 3

    return {
        "nin": cleaned,
        "format_valid": True,
        "prefix_code": cleaned[0:2],
        "inscription_year_hint": inscription_year,
        "commune_or_country_code": cleaned[5:9],
        "dob_year_consistent": dob_consistent,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 3. Front + Back Deep OCR & Cross-Side Consistency
# ─────────────────────────────────────────────────────────────────────────────

ID_CARD_EXTRACTION_PROMPT = """You are a specialized Algerian & international ID card Deep OCR analyst for BEA Bank.
You receive the FRONT and BACK images of a National Identity Card (e.g., Algerian biometric CNIBE) plus raw OCR text.

RAW OCR TEXT:
---
{ocr_text}
---

Extract the fields carefully. If a field is in Arabic and/or French/Latin, extract both where shown.
Return ONLY valid JSON (no markdown, no explanation):
{{
  "full_name_latin": "Given Name Surname in Latin/French or null",
  "full_name_arabic": "Full name in Arabic or null",
  "nin": "18-digit National Identification Number or null",
  "document_number": "card / passport number or null",
  "date_of_birth": "YYYY-MM-DD or null",
  "place_of_birth": "city / commune / wilaya or null",
  "issue_date": "YYYY-MM-DD or null",
  "expiry_date": "YYYY-MM-DD or null",
  "sex": "M or F or null",
  "issuing_authority": "authority / daira / wilaya or null",
  "mrz_lines": ["30-char line 1", "30-char line 2", "30-char line 3"],
  "front_looks_authentic": true or false,
  "back_looks_authentic": true or false,
  "anomalies": ["list any signs of tampering, pasted photo, altered fonts, or screen photo"]
}}"""


def extract_id_card_front_back(front_image_path: str, back_image_path: str) -> dict:
    """
    Run Deep OCR + structured Vision extraction across ID front and back,
    then verify 18-digit NIN format, ICAO TD1 MRZ checksums, and front/back parity.
    """
    image_paths = [p for p in (front_image_path, back_image_path) if p and os.path.exists(p)]
    if not image_paths:
        raise FileNotFoundError("Front and/or back ID card image path does not exist")

    ocr_text = run_ocr(image_paths, prefer_openrouter=True)
    prompt = ID_CARD_EXTRACTION_PROMPT.format(ocr_text=(ocr_text or "")[:6000])
    raw = _vision_chat(prompt, image_paths, max_tokens=1500, temperature=0.0)
    data = parse_json_response(raw, default={})

    if not data:
        data = {"anomalies": ["id_card_vision_extraction_failed"]}

    mrz_info = parse_and_verify_td1_mrz(data.get("mrz_lines") or ocr_text or "")
    if mrz_info.get("present"):
        data["date_of_birth"] = data.get("date_of_birth") or mrz_info.get("date_of_birth")
        data["expiry_date"] = data.get("expiry_date") or mrz_info.get("expiry_date")
        data["document_number"] = data.get("document_number") or mrz_info.get("document_number")
        data["full_name_latin"] = data.get("full_name_latin") or mrz_info.get("full_name")

    nin_info = validate_algerian_nin_format(data.get("nin"), data.get("date_of_birth"))
    anomalies = list(data.get("anomalies") or [])

    if data.get("nin") and not nin_info["format_valid"]:
        anomalies.append("invalid_18_digit_nin_format")
    if mrz_info.get("present") and not mrz_info.get("valid"):
        anomalies.append("invalid_mrz_checksum")
    if mrz_info.get("present") and mrz_info.get("valid"):
        if data.get("date_of_birth") and mrz_info.get("date_of_birth") and data["date_of_birth"] != mrz_info["date_of_birth"]:
            anomalies.append("front_mrz_dob_mismatch")
        if data.get("full_name_latin") and mrz_info.get("full_name"):
            ok_name, _ = match_names(data["full_name_latin"], mrz_info["full_name"], threshold=0.65)
            if not ok_name:
                anomalies.append("front_mrz_name_mismatch")

    expiry = data.get("expiry_date")
    is_expired = None
    if expiry:
        try:
            is_expired = datetime.strptime(expiry[:10], "%Y-%m-%d").date() < datetime.now().date()
        except ValueError:
            is_expired = None

    data["ocr_raw_text"] = ocr_text
    data["nin_validation"] = nin_info
    data["mrz_validation"] = mrz_info
    data["mrz_valid"] = bool(mrz_info.get("valid")) if mrz_info.get("present") else None
    data["is_expired"] = is_expired
    data["anomalies"] = anomalies
    data["card_looks_authentic"] = bool(
        data.get("front_looks_authentic", True)
        and data.get("back_looks_authentic", True)
        and "invalid_mrz_checksum" not in anomalies
        and "front_mrz_dob_mismatch" not in anomalies
    )
    return data


# ─────────────────────────────────────────────────────────────────────────────
# 4. Interactive Webcam Capture (Front + Back)
# ─────────────────────────────────────────────────────────────────────────────

def _draw_guide_corners(
    img: np.ndarray,
    box: tuple[int, int, int, int],
    color: tuple[int, int, int],
    thickness: int = 3,
    corner_len: int = 28,
) -> None:
    x1, y1, x2, y2 = box
    cv2.rectangle(img, (x1, y1), (x2, y2), color, 1)
    for (cx, cy, dx, dy) in [
        (x1, y1, 1, 1),
        (x2, y1, -1, 1),
        (x1, y2, 1, -1),
        (x2, y2, -1, -1),
    ]:
        cv2.line(img, (cx, cy), (cx + dx * corner_len, cy), color, thickness)
        cv2.line(img, (cx, cy), (cx, cy + dy * corner_len), color, thickness)


def _quad_overlaps_guide(quad: list | None, box: tuple[int, int, int, int]) -> bool:
    if not quad:
        return False
    pts = np.asarray(quad, dtype=np.float32)
    cx, cy = float(np.mean(pts[:, 0])), float(np.mean(pts[:, 1]))
    gx1, gy1, gx2, gy2 = box
    return gx1 <= cx <= gx2 and gy1 <= cy <= gy2


def _capture_single_side(
    cap,
    gate: IDCardQualityGate,
    user_id: str,
    side: str,
    step_label: str,
    output_dir: str,
    stable_frames_required: int,
) -> tuple[str, np.ndarray]:
    streak = 0
    best_frame = None
    best_sharp = -1.0
    print(f"[ID Capture] Place the {side.upper()} of your ID card inside the box...")

    while True:
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.05)
            continue

        gx1, gy1, gx2, gy2 = gate.guide_box_rect(frame.shape)
        res = gate.evaluate_frame(frame, allow_full_frame=False)
        roi_crop = frame[gy1:gy2, gx1:gx2]
        roi_q = gate.evaluate_frame(roi_crop, allow_full_frame=True)
        centered_lock = bool(res["passed"] and _quad_overlaps_guide(res.get("quad"), (gx1, gy1, gx2, gy2)))

        display = frame.copy()
        if res["quad"]:
            pts = np.array(res["quad"], dtype=np.int32)
            quad_color = (0, 230, 0) if centered_lock else (0, 180, 255)
            cv2.polylines(display, [pts], True, quad_color, 3)
            box_color = (0, 180, 0) if centered_lock else (200, 200, 200)
        else:
            box_color = (0, 200, 255) if roi_q["passed"] else (0, 80, 255)

        _draw_guide_corners(display, (gx1, gy1, gx2, gy2), box_color, thickness=3)

        active_metrics = res.get("metrics") or roi_q.get("metrics") or {}
        b_val = active_metrics.get("brightness", 0.0)
        s_val = active_metrics.get("sharpness", 0.0)
        status_text = (
            f"CARD LOCKED - Hold steady ({streak}/{stable_frames_required})"
            if centered_lock
            else "Align card INSIDE box | " + " | ".join(res["messages"])
        )

        cv2.putText(
            display,
            f"{step_label}   [SPACE/C: snap box | F: full frame | Q: quit]",
            (20, 36),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.66,
            (255, 255, 255),
            2,
        )
        cv2.putText(
            display,
            f"{status_text}  [Light:{b_val:.0f} Sharp:{s_val:.0f}]",
            (20, 68),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 255, 0) if centered_lock else (0, 210, 255),
            2,
        )
        cv2.imshow("BEA Video ID Capture", display)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            raise KeyboardInterrupt("User cancelled ID capture")
        if key in (ord(" "), ord("c"), ord("f")):
            if key == ord("f"):
                snap = frame
            elif centered_lock and res["warped_card"] is not None:
                snap = res["warped_card"]
            else:
                snap = roi_crop
            out_path = os.path.join(output_dir, f"{user_id}_{side}.png")
            cv2.imwrite(out_path, snap)
            print(f"[ID Capture] Manual snapshot saved {side}: {out_path}")
            return out_path, snap

        if centered_lock:
            streak += 1
            sharp = res["metrics"]["sharpness"]
            if sharp > best_sharp:
                best_sharp = sharp
                best_frame = res["warped_card"]
            if streak >= stable_frames_required and best_frame is not None:
                out_path = os.path.join(output_dir, f"{user_id}_{side}.png")
                cv2.imwrite(out_path, best_frame)
                print(f"[ID Capture] Auto-captured {side}: {out_path}")
                return out_path, best_frame
        else:
            streak = 0


def _wait_flip_to_back(cap, front_img: np.ndarray, wait_seconds: float = 5.5) -> bool:
    """Pause with live FRONT preview thumbnail so user can flip to BACK (returns False to retake FRONT)."""
    print(f"[ID Capture] FRONT captured! Turn card to BACK side ({wait_seconds:.1f}s wait, R=retake, SPACE=start back now)...")
    end_t = time.time() + wait_seconds
    thumb_w = 240
    thumb_h = max(1, int(front_img.shape[0] * (thumb_w / max(front_img.shape[1], 1))))
    thumb = cv2.resize(front_img, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)

    while time.time() < end_t:
        ret, frame = cap.read()
        if ret:
            disp = frame.copy()
            h_d, w_d = disp.shape[:2]
            if w_d > thumb_w + 20 and h_d > thumb_h + 20:
                disp[16 : 16 + thumb_h, w_d - thumb_w - 16 : w_d - 16] = thumb
                cv2.rectangle(disp, (w_d - thumb_w - 16, 16), (w_d - 16, 16 + thumb_h), (0, 230, 0), 2)
            rem = max(0.0, end_t - time.time())
            cv2.putText(
                disp,
                f"FRONT SAVED! Flip card to BACK... ({rem:.1f}s)",
                (20, 42),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.82,
                (0, 230, 255),
                2,
            )
            cv2.putText(
                disp,
                "[SPACE: start BACK now | R: retake FRONT | Q: quit]",
                (20, 76),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.60,
                (255, 255, 255),
                2,
            )
            cv2.imshow("BEA Video ID Capture", disp)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            raise KeyboardInterrupt("User cancelled ID capture")
        if key == ord("r"):
            return False
        if key in (ord(" "), ord("c")):
            return True
    return True


def capture_card_front_back_webcam(
    user_id: str,
    output_dir: str = "data/id_cards",
    camera_index: int = 0,
    stable_frames_required: int = 10,
    flip_pause_seconds: float = 5.5,
) -> tuple[str, str]:
    """Open live webcam UI with guided ID ROI box, 5.5s flip pause + retake option, and auto-snap."""
    os.makedirs(output_dir, exist_ok=True)
    gate = IDCardQualityGate()
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open webcam at index {camera_index}")

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    try:
        while True:
            front_path, front_img = _capture_single_side(
                cap, gate, user_id, "front", "Step 1/2: Show ID FRONT", output_dir, stable_frames_required
            )
            if _wait_flip_to_back(cap, front_img, wait_seconds=flip_pause_seconds):
                break

        back_path, _ = _capture_single_side(
            cap, gate, user_id, "back", "Step 2/2: Show ID BACK (MRZ)", output_dir, stable_frames_required
        )
    finally:
        cap.release()
        cv2.destroyAllWindows()

    return front_path, back_path


def _has_face_on_left(card_bgr: np.ndarray) -> bool:
    """Fast check whether a warped card image has a face portrait in its left half."""
    try:
        from deepface import DeepFace

        h, w = card_bgr.shape[:2]
        left_crop = card_bgr[:, : max(1, int(w * 0.50))]
        faces = DeepFace.extract_faces(
            img_path=left_crop,
            detector_backend="yunet",
            enforce_detection=True,
            align=False,
            color_face="bgr",
            normalize_face=False,
        )
        return bool(faces)
    except Exception:
        return False


def extract_front_back_from_single_video(
    video_path: str,
    output_dir: str,
    user_id: str,
    sample_every: int = 5,
) -> dict:
    """
    Extract sharpest FRONT and BACK card frames from a single continuous video clip
    where the holder films one side, flips the card, and films the second side.
    Automatically detects which half contains the portrait (FRONT) vs MRZ (BACK).
    """
    os.makedirs(output_dir, exist_ok=True)
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Could not open video file: {video_path}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    gate = IDCardQualityGate()
    sampled: list[dict] = []
    idx = 0
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if idx % sample_every == 0:
                q_quad = gate.evaluate_frame(frame, allow_full_frame=False)
                if q_quad["card_found"] and q_quad["warped_card"] is not None:
                    img_cand = q_quad["warped_card"]
                    metrics = q_quad["metrics"]
                    passed = q_quad["passed"]
                    has_quad = True
                else:
                    q_full = gate.evaluate_frame(frame, allow_full_frame=True)
                    img_cand = frame
                    metrics = q_full["metrics"]
                    passed = False
                    has_quad = False

                sampled.append({
                    "frame_idx": idx,
                    "has_quad": has_quad,
                    "passed": passed,
                    "sharpness": float((metrics or {}).get("sharpness", 0.0)),
                    "brightness": float((metrics or {}).get("brightness", 0.0)),
                    "image": img_cand,
                })
            idx += 1
    finally:
        cap.release()

    if len(sampled) < 2:
        raise ValueError(f"Video {video_path} had too few frames to extract front and back")

    midpoint = (total_frames // 2) if total_frames > 0 else sampled[len(sampled) // 2]["frame_idx"]
    first_half = [s for s in sampled if s["frame_idx"] < midpoint] or sampled[: len(sampled) // 2]
    second_half = [s for s in sampled if s["frame_idx"] >= midpoint] or sampled[len(sampled) // 2 :]

    def _pick_best(cands: list[dict]) -> dict:
        return max(cands, key=lambda c: (int(c["passed"]), int(c["has_quad"]), c["sharpness"]))

    best_a = _pick_best(first_half)
    best_b = _pick_best(second_half)

    # Verify which half holds the portrait photo (FRONT) vs MRZ (BACK)
    a_has_face = _has_face_on_left(best_a["image"])
    b_has_face = _has_face_on_left(best_b["image"])
    if not a_has_face and b_has_face:
        front_item, back_item = best_b, best_a
    else:
        front_item, back_item = best_a, best_b

    front_path = os.path.join(output_dir, f"{user_id}_front.png")
    back_path = os.path.join(output_dir, f"{user_id}_back.png")
    cv2.imwrite(front_path, front_item["image"])
    cv2.imwrite(back_path, back_item["image"])

    return {
        "front_path": front_path,
        "back_path": back_path,
        "front_meta": {k: v for k, v in front_item.items() if k != "image"},
        "back_meta": {k: v for k, v in back_item.items() if k != "image"},
        "frames_scanned": idx,
    }
