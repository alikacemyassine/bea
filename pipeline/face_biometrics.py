"""
Face Biometrics Engine: ID Portrait Bordering, Live Selfie Quality, Liveness (PAD),
and Similar-Age / Per-Transaction Verification.

Uses libraries pre-installed in the environment via DeepFace 0.0.99:
- ID Portrait Detection: RetinaFace (fallback YuNet/OpenCV)
- Live Video Detection: YuNet (OpenCV FaceDetectorYN) / RetinaFace
- Passive Anti-Spoofing: MiniFASNetV2 + MiniFASNetV1SE (`anti_spoofing=True`)
- Primary Similar-Age Model: ArcFace (512-d, cosine threshold 0.68)
- Strict Co-Verifier: Facenet512 (512-d, cosine threshold 0.30)
- Fast Per-Transaction Option: GhostFaceNet (512-d, ~16.5MB, cosine threshold 0.65)
"""
import os
import time
import cv2
import numpy as np
from pipeline.config_loader import init_env

init_env()

from deepface import DeepFace
from deepface.config.threshold import thresholds as DEEPFACE_THRESHOLDS
from deepface.modules.exceptions import SpoofDetected


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    a = np.asarray(vec_a, dtype=np.float32).flatten()
    b = np.asarray(vec_b, dtype=np.float32).flatten()
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(a, b) / denom)


def cosine_distance(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    return round(1.0 - cosine_similarity(vec_a, vec_b), 4)


def l2_normalize(vec: np.ndarray | list[float]) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32).flatten()
    norm = float(np.linalg.norm(arr))
    return arr / norm if norm > 0.0 else arr


# ─────────────────────────────────────────────────────────────────────────────
# 1. ID Card Portrait Bordering & Extraction
# ─────────────────────────────────────────────────────────────────────────────

def _detect_face_in_region(
    region_bgr: np.ndarray,
    backends: tuple[str, ...],
) -> tuple[dict | None, str | None]:
    """Run face detection on a cropped BGR region (upscaling small ID regions for precision)."""
    rh, rw = region_bgr.shape[:2]
    scale = 2.0 if min(rh, rw) < 320 else 1.0
    probe = (
        cv2.resize(region_bgr, (int(rw * scale), int(rh * scale)), interpolation=cv2.INTER_CUBIC)
        if scale > 1.0
        else region_bgr
    )

    for backend in backends:
        try:
            faces = DeepFace.extract_faces(
                img_path=probe,
                detector_backend=backend,
                enforce_detection=True,
                align=False,
                color_face="bgr",
                normalize_face=False,
            )
            if faces:
                best = max(faces, key=lambda f: f["facial_area"]["w"] * f["facial_area"]["h"])
                area = best["facial_area"]
                return {
                    "x": int(round(area["x"] / scale)),
                    "y": int(round(area["y"] / scale)),
                    "w": int(round(area["w"] / scale)),
                    "h": int(round(area["h"] / scale)),
                    "confidence": float(best.get("confidence", 0.0)),
                }, backend
        except Exception:
            continue
    return None, None


def extract_and_border_id_portrait(
    card_front_path: str,
    output_dir: str,
    user_id: str,
    detector_backend: str = "yunet",
) -> dict:
    """
    Detect the portrait photo on the front ID card (prioritizing the left half
    where standard CNIBE / national ID portraits live), draw a green border box,
    crop & upscale small portraits cleanly, and measure sharpness/glare.
    """
    os.makedirs(output_dir, exist_ok=True)
    img_bgr = cv2.imread(card_front_path)
    if img_bgr is None:
        raise FileNotFoundError(f"Could not read ID card image: {card_front_path}")

    img_h, img_w = img_bgr.shape[:2]
    backends = tuple(dict.fromkeys((detector_backend, "retinaface", "yunet", "opencv")))

    # 1. Prioritize left portrait zone (x in 0..48% width) to avoid right-side hologram ghost faces
    left_end_x = max(1, int(img_w * 0.48))
    left_roi = img_bgr[:, :left_end_x]
    detected, detector_used = _detect_face_in_region(left_roi, backends)
    portrait_region = "left_side"

    # 2. Fallback to full card if rotated/non-standard layout
    if detected is None:
        detected, detector_used = _detect_face_in_region(img_bgr, backends)
        portrait_region = "full_card"

    if detected is None:
        return {
            "found": False,
            "error": "No portrait face detected on ID card",
            "portrait_path": None,
            "bordered_card_path": None,
        }

    x, y, w, h = detected["x"], detected["y"], detected["w"], detected["h"]
    pad_x, pad_y = int(w * 0.20), int(h * 0.22)
    x1, y1 = max(0, x - pad_x), max(0, y - pad_y)
    x2, y2 = min(img_w, x + w + pad_x), min(img_h, y + h + pad_y)
    portrait_crop = img_bgr[y1:y2, x1:x2]

    # Measure portrait glare & sharpness on native crop pixels
    p_gray = cv2.cvtColor(portrait_crop, cv2.COLOR_BGR2GRAY)
    portrait_glare = float(np.sum(p_gray > 245)) / max(p_gray.size, 1)
    portrait_sharpness = float(cv2.Laplacian(p_gray, cv2.CV_64F).var())

    # Upscale tiny card portraits cleanly to improve ArcFace / Vision LLM alignment
    ch, cw = portrait_crop.shape[:2]
    if min(ch, cw) < 224 and min(ch, cw) > 0:
        up_scale = 224.0 / min(ch, cw)
        portrait_save = cv2.resize(
            portrait_crop, (int(cw * up_scale), int(ch * up_scale)), interpolation=cv2.INTER_CUBIC
        )
    else:
        portrait_save = portrait_crop

    # Draw border around detected portrait on the card preview
    bordered = img_bgr.copy()
    cv2.line(bordered, (left_end_x, 0), (left_end_x, img_h), (255, 190, 0), 1)
    cv2.rectangle(bordered, (x, y), (x + w, y + h), (0, 220, 0), 3)
    cv2.putText(
        bordered,
        f"ID PORTRAIT ({detected['confidence']:.2f})",
        (x, max(20, y - 8)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (0, 220, 0),
        2,
    )

    portrait_path = os.path.join(output_dir, f"{user_id}_id_portrait.png")
    bordered_path = os.path.join(output_dir, f"{user_id}_front_bordered.png")
    cv2.imwrite(portrait_path, portrait_save)
    cv2.imwrite(bordered_path, bordered)

    return {
        "found": True,
        "detector_used": detector_used,
        "portrait_region": portrait_region,
        "confidence": round(detected["confidence"], 3),
        "bbox": {"x": x, "y": y, "w": w, "h": h},
        "portrait_size": {"w": int(portrait_save.shape[1]), "h": int(portrait_save.shape[0])},
        "portrait_glare_ratio": round(portrait_glare, 4),
        "portrait_sharpness": round(portrait_sharpness, 2),
        "portrait_path": portrait_path,
        "bordered_card_path": bordered_path,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 2. Live Selfie Quality Gating (Closeness, Lighting, Sharpness, Pose)
# ─────────────────────────────────────────────────────────────────────────────

def check_selfie_frame_quality(frame_bgr: np.ndarray, detector_backend: str = "yunet") -> dict:
    """
    Evaluate whether the live selfie has good lighting, sharpness, proximity
    (closeness to camera), and balanced frontal positioning.
    """
    h, w = frame_bgr.shape[:2]
    faces = []
    for backend in (detector_backend, "opencv"):
        try:
            faces = DeepFace.extract_faces(
                img_path=frame_bgr,
                detector_backend=backend,
                enforce_detection=True,
                align=False,
                color_face="bgr",
                normalize_face=False,
            )
            if faces:
                break
        except Exception:
            continue

    if not faces:
        return {"passed": False, "face_found": False, "messages": ["No face detected — look at camera"]}

    best = max(faces, key=lambda f: f["facial_area"]["w"] * f["facial_area"]["h"])
    area = best["facial_area"]
    fx, fy, fw, fh = int(area["x"]), int(area["y"]), int(area["w"]), int(area["h"])
    face_crop = frame_bgr[max(0, fy) : min(h, fy + fh), max(0, fx) : min(w, fx + fw)]
    if face_crop.size == 0:
        return {"passed": False, "face_found": False, "messages": ["Face out of frame"]}

    gray = cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY)
    mean_light = float(np.mean(gray))
    left_light = float(np.mean(gray[:, : max(1, gray.shape[1] // 2)]))
    right_light = float(np.mean(gray[:, max(1, gray.shape[1] // 2) :]))
    light_asym = abs(left_light - right_light)
    # Normalize face crop to 160px width so 1080p phone selfies and 480p webcams share blur calibration
    g_w = gray.shape[1]
    g_h = gray.shape[0]
    norm_gray = (
        cv2.resize(gray, (160, max(1, int(160 * g_h / max(1, g_w)))), interpolation=cv2.INTER_AREA)
        if g_w > 180
        else gray
    )
    sharpness = float(cv2.Laplacian(norm_gray, cv2.CV_64F).var())
    width_ratio = fw / max(w, 1)

    messages = []
    if width_ratio < 0.18:
        messages.append("Move closer to the camera")
    elif width_ratio > 0.72:
        messages.append("Step slightly back from the camera")

    if mean_light < 60.0:
        messages.append("Too dark — improve front lighting")
    elif mean_light > 210.0:
        messages.append("Overexposed — avoid harsh light")

    if light_asym > 45.0:
        messages.append("Uneven side shadow — face light evenly")

    if sharpness < 35.0:
        messages.append("Image blurry — hold steady")

    face_cx_ratio = (fx + fw * 0.5) / max(w, 1)
    if face_cx_ratio < 0.25 or face_cx_ratio > 0.75 or fx < 5 or (fx + fw) > (w - 5):
        messages.append("Center your face in the frame")

    # Eye-level roll & frontal yaw check when landmarks exist
    left_eye = area.get("left_eye")
    right_eye = area.get("right_eye")
    eye_span_ratio = None
    if left_eye and right_eye:
        dy = abs(left_eye[1] - right_eye[1])
        dx = abs(left_eye[0] - right_eye[0])
        eye_span_ratio = dx / max(fw, 1)
        if dx == 0 or (dy / max(dx, 1)) > 0.22:
            messages.append("Keep your head level")
        elif eye_span_ratio < 0.26:
            messages.append("Look straight at the camera")

    return {
        "passed": len(messages) == 0,
        "face_found": True,
        "bbox": {"x": fx, "y": fy, "w": fw, "h": fh},
        "metrics": {
            "width_ratio": round(width_ratio, 3),
            "mean_brightness": round(mean_light, 2),
            "light_asymmetry": round(light_asym, 2),
            "sharpness": round(sharpness, 2),
            "eye_span_ratio": round(eye_span_ratio, 3) if eye_span_ratio is not None else None,
        },
        "messages": messages or ["Good lighting & distance"],
    }


# ─────────────────────────────────────────────────────────────────────────────
# 3. Liveness (MiniFASNet) & Multi-Frame Embedding Extraction
# ─────────────────────────────────────────────────────────────────────────────

def _extract_aligned_face_and_liveness(
    img_input,
    detector_backend: str,
    anti_spoofing: bool,
) -> dict:
    """Detect & align face and optionally run DeepFace MiniFASNet anti-spoofing."""
    last_err = None
    for backend in (detector_backend, "retinaface", "opencv"):
        try:
            objs = DeepFace.extract_faces(
                img_path=img_input,
                detector_backend=backend,
                enforce_detection=True,
                align=True,
                color_face="bgr",
                normalize_face=False,
                anti_spoofing=anti_spoofing,
            )
            if objs:
                best = max(objs, key=lambda f: f["facial_area"]["w"] * f["facial_area"]["h"])
                return {
                    "found": True,
                    "detector_used": backend,
                    "face_bgr": best["face"],
                    "facial_area": best["facial_area"],
                    "confidence": float(best.get("confidence", 0.0)),
                    "is_real": best.get("is_real", True),
                    "antispoof_score": float(best.get("antispoof_score", 1.0)) if anti_spoofing else None,
                }
        except SpoofDetected as exc:
            return {"found": True, "is_real": False, "antispoof_score": 0.0, "error": str(exc)}
        except Exception as exc:
            last_err = exc
    return {"found": False, "is_real": False, "error": str(last_err or "No face detected")}


def extract_embedding_from_face_bgr(face_bgr: np.ndarray, model_name: str = "ArcFace") -> np.ndarray:
    """Extract L2-normalized embedding from an already aligned face crop."""
    reps = DeepFace.represent(
        img_path=face_bgr,
        model_name=model_name,
        detector_backend="skip",
        enforce_detection=False,
        align=False,
        l2_normalize=True,
    )
    return l2_normalize(reps[0]["embedding"])


def extract_periocular_embedding(face_bgr: np.ndarray, model_name: str = "ArcFace") -> np.ndarray:
    """
    Extract embedding focusing on the upper face / periocular region (top 52%),
    which changes much less across 10-year aging, beards, or jaw changes.
    """
    h, w = face_bgr.shape[:2]
    upper = face_bgr[: max(24, int(h * 0.55)), :]
    padded = cv2.copyMakeBorder(upper, 10, max(10, h - upper.shape[0]), 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0))
    return extract_embedding_from_face_bgr(padded, model_name=model_name)


def fuse_live_selfie_embeddings(
    selfie_frames: list,
    model_name: str = "ArcFace",
    detector_backend: str = "yunet",
    anti_spoofing: bool = True,
    top_k: int = 3,
) -> dict:
    """
    Run anti-spoofing + sharpness ranking on 1..N live selfie frames and return a
    single fused unit-norm 512-d embedding plus periocular embedding.
    """
    valid_samples = []
    spoof_hits = 0
    min_antispoof_score = 1.0

    for item in selfie_frames:
        info = _extract_aligned_face_and_liveness(item, detector_backend=detector_backend, anti_spoofing=anti_spoofing)
        if not info.get("found"):
            continue
        if anti_spoofing and info.get("is_real") is False:
            spoof_hits += 1
            score = info.get("antispoof_score")
            if score is not None:
                min_antispoof_score = min(min_antispoof_score, score)
            continue

        face_bgr = info["face_bgr"]
        sharp = float(cv2.Laplacian(cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
        score = info.get("antispoof_score")
        if score is not None:
            min_antispoof_score = min(min_antispoof_score, score)
        valid_samples.append({"sharpness": sharp, "face_bgr": face_bgr, "info": info})

    if spoof_hits > 0 and not valid_samples:
        return {
            "passed": False,
            "liveness_passed": False,
            "liveness_score": round(min_antispoof_score, 4),
            "status": "SPOOF_REJECTED",
            "error": "Presentation attack (photo/screen spoof) detected by MiniFASNet",
        }

    if not valid_samples:
        return {
            "passed": False,
            "liveness_passed": False,
            "liveness_score": 0.0,
            "status": "NO_FACE_DETECTED",
            "error": "No valid live face found in selfie frames",
        }

    if spoof_hits > len(valid_samples):
        return {
            "passed": False,
            "liveness_passed": False,
            "liveness_score": round(min_antispoof_score, 4),
            "status": "SPOOF_REJECTED",
            "error": "Majority of frames flagged as spoof",
        }

    valid_samples.sort(key=lambda s: s["sharpness"], reverse=True)
    selected = valid_samples[: max(1, top_k)]

    embs = [extract_embedding_from_face_bgr(s["face_bgr"], model_name=model_name) for s in selected]
    peri_embs = [extract_periocular_embedding(s["face_bgr"], model_name=model_name) for s in selected]

    fused_emb = l2_normalize(np.mean(embs, axis=0))
    fused_peri = l2_normalize(np.mean(peri_embs, axis=0))

    return {
        "passed": True,
        "liveness_passed": True,
        "liveness_score": round(min_antispoof_score, 4),
        "frames_used": len(selected),
        "best_face_bgr": selected[0]["face_bgr"],
        "embedding": fused_emb,
        "periocular_embedding": fused_peri,
    }


def resolve_face_models(
    requested_primary: str | None = None,
    requested_co: str | None = None,
) -> tuple[str, str | None]:
    """
    Pick cached DeepFace models automatically so local/mobile tests never hang
    for an hour downloading 230MB weights when GhostFaceNet (16.5MB ArcFace) is ready.
    """
    weights_dir = os.path.join(os.getenv("DEEPFACE_HOME", ""), ".deepface", "weights")
    has_arc = os.path.exists(os.path.join(weights_dir, "arcface_weights.h5"))
    has_fn = os.path.exists(os.path.join(weights_dir, "facenet512_weights.h5"))
    has_ghost = os.path.exists(os.path.join(weights_dir, "ghostfacenet_v1.h5"))

    primary = requested_primary
    if primary is None:
        primary = "ArcFace" if has_arc or not has_ghost else "GhostFaceNet"

    co = requested_co
    if requested_co is None and primary == "ArcFace" and has_fn:
        co = "Facenet512"
    elif requested_co == "Facenet512" and not has_fn and has_ghost and primary != "GhostFaceNet":
        co = "GhostFaceNet"
    elif requested_co == "Facenet512" and not has_fn and has_ghost:
        co = None
    return primary, co


def verify_similar_age(
    id_portrait_input,
    selfie_frames: list,
    primary_model: str | None = None,
    co_verify_model: str | None = None,
    anti_spoofing: bool = True,
) -> dict:
    """
    Verify ID portrait against live selfie when age gap is small/moderate.
    Uses ArcFace/GhostFaceNet (primary) + optional Facenet512 co-verification + MiniFASNet PAD.
    """
    primary_model, co_verify_model = resolve_face_models(primary_model, co_verify_model)
    id_info = _extract_aligned_face_and_liveness(id_portrait_input, detector_backend="yunet", anti_spoofing=False)
    if not id_info.get("found"):
        return {"verified": False, "status": "ID_FACE_MISSING", "error": id_info.get("error")}

    selfie_res = fuse_live_selfie_embeddings(
        selfie_frames=selfie_frames,
        model_name=primary_model,
        detector_backend="yunet",
        anti_spoofing=anti_spoofing,
    )
    if not selfie_res["passed"]:
        return {
            "verified": False,
            "status": selfie_res["status"],
            "liveness_passed": False,
            "liveness_score": selfie_res["liveness_score"],
            "error": selfie_res["error"],
        }

    id_emb = extract_embedding_from_face_bgr(id_info["face_bgr"], model_name=primary_model)
    dist_primary = cosine_distance(id_emb, selfie_res["embedding"])
    thresh_primary = float(DEEPFACE_THRESHOLDS.get(primary_model, {}).get("cosine", 0.68))

    # Periocular similarity as corroborating cue
    id_peri = extract_periocular_embedding(id_info["face_bgr"], model_name=primary_model)
    dist_peri = cosine_distance(id_peri, selfie_res["periocular_embedding"])

    co_result = None
    if co_verify_model:
        id_co = extract_embedding_from_face_bgr(id_info["face_bgr"], model_name=co_verify_model)
        selfie_co_embs = [
            extract_embedding_from_face_bgr(selfie_res["best_face_bgr"], model_name=co_verify_model)
        ]
        selfie_co = l2_normalize(np.mean(selfie_co_embs, axis=0))
        dist_co = cosine_distance(id_co, selfie_co)
        thresh_co = float(DEEPFACE_THRESHOLDS.get(co_verify_model, {}).get("cosine", 0.30))
        co_result = {
            "model": co_verify_model,
            "cosine_distance": dist_co,
            "threshold": thresh_co,
            "passed": dist_co <= thresh_co,
        }

    primary_passed = dist_primary <= thresh_primary
    if primary_passed and (co_result is None or co_result["passed"]):
        status = "MATCH"
        verified = True
    elif primary_passed or (co_result and co_result["passed"]) or dist_primary <= thresh_primary + 0.07:
        status = "GRAY_ZONE"
        verified = False
    else:
        status = "MISMATCH"
        verified = False

    return {
        "verified": verified,
        "status": status,
        "mode": f"similar_age_{primary_model}",
        "model": primary_model,
        "cosine_distance": dist_primary,
        "cosine_similarity": round(1.0 - dist_primary, 4),
        "threshold": thresh_primary,
        "periocular_cosine_distance": dist_peri,
        "co_verifier": co_result,
        "liveness_passed": True,
        "liveness_score": selfie_res["liveness_score"],
        "adult_embedding": selfie_res["embedding"],
    }


def verify_against_enrolled_embedding(
    enrolled_embedding: np.ndarray,
    live_frames: list,
    model_name: str = "ArcFace",
    anti_spoofing: bool = True,
    strict_threshold: float | None = None,
) -> dict:
    """
    Fast server-side 1:1 verification for login and per-transaction QR payments.
    Zero age gap because `enrolled_embedding` is the fresh adult selfie template.
    """
    selfie_res = fuse_live_selfie_embeddings(
        selfie_frames=live_frames,
        model_name=model_name,
        detector_backend="yunet",
        anti_spoofing=anti_spoofing,
        top_k=2,
    )
    if not selfie_res["passed"]:
        return {
            "verified": False,
            "status": selfie_res["status"],
            "liveness_passed": False,
            "liveness_score": selfie_res["liveness_score"],
            "error": selfie_res["error"],
        }

    dist = cosine_distance(enrolled_embedding, selfie_res["embedding"])
    threshold = strict_threshold or float(DEEPFACE_THRESHOLDS.get(model_name, {}).get("cosine", 0.65))
    passed = dist <= threshold

    return {
        "verified": passed,
        "status": "MATCH" if passed else "MISMATCH",
        "model": model_name,
        "cosine_distance": dist,
        "cosine_similarity": round(1.0 - dist, 4),
        "threshold": threshold,
        "liveness_passed": True,
        "liveness_score": selfie_res["liveness_score"],
    }


# ─────────────────────────────────────────────────────────────────────────────
# 4. Interactive Webcam Selfie Capture (Proximity + Light + Multi-Frame)
# ─────────────────────────────────────────────────────────────────────────────

def capture_selfie_webcam(
    user_id: str,
    output_dir: str = "data/id_cards",
    camera_index: int = 0,
    target_frames: int = 4,
) -> list[str]:
    """Open live webcam UI verifying closeness and lighting before saving selfie frames."""
    os.makedirs(output_dir, exist_ok=True)
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open webcam at index {camera_index}")

    saved_paths = []
    try:
        print("[Selfie Capture] Look straight at the camera with good lighting...")
        while len(saved_paths) < target_frames:
            ret, frame = cap.read()
            if not ret:
                time.sleep(0.05)
                continue

            q = check_selfie_frame_quality(frame)
            display = frame.copy()
            if q.get("bbox"):
                b = q["bbox"]
                color = (0, 220, 0) if q["passed"] else (0, 165, 255)
                cv2.rectangle(display, (b["x"], b["y"]), (b["x"] + b["w"], b["y"] + b["h"]), color, 2)

            cv2.putText(
                display,
                f"Live Selfie Check ({len(saved_paths)}/{target_frames})",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.85,
                (255, 255, 255),
                2,
            )
            cv2.putText(
                display,
                " | ".join(q["messages"]),
                (20, 76),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0) if q["passed"] else (0, 0, 255),
                2,
            )
            cv2.imshow("BEA Live Selfie Verification", display)

            if q["passed"]:
                out_path = os.path.join(output_dir, f"{user_id}_selfie_{len(saved_paths)}.png")
                cv2.imwrite(out_path, frame)
                saved_paths.append(out_path)
                time.sleep(0.35)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                raise KeyboardInterrupt("User cancelled selfie capture")
    finally:
        cap.release()
        cv2.destroyAllWindows()

    return saved_paths


def extract_best_selfie_frames_from_video(
    video_path: str,
    max_frames: int = 4,
    sample_every: int = 5,
) -> tuple[list[np.ndarray], list[dict]]:
    """
    Scan a selfie video (.mp4 / .mov), filter through live selfie quality checks
    (focus, lighting, symmetry), and return up to `max_frames` best BGR frames.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Could not open selfie video: {video_path}")

    candidates = []
    idx = 0
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if idx % sample_every == 0:
                q = check_selfie_frame_quality(frame, detector_backend="yunet")
                if q.get("face_found"):
                    m = q.get("metrics") or {}
                    # Prefer passed frames with sharp pixels and balanced lighting
                    score = (
                        (1000.0 if q.get("passed") else 0.0)
                        + float(m.get("sharpness", 0.0))
                        - float(m.get("light_asymmetry", 0.0))
                    )
                    candidates.append({"frame_idx": idx, "score": score, "quality": q, "image": frame})
            idx += 1
    finally:
        cap.release()

    if not candidates:
        return [], []

    candidates.sort(key=lambda c: c["score"], reverse=True)
    # Pick well-spaced top frames so embeddings cover slight natural micro-variation
    chosen = []
    for cand in candidates:
        if all(abs(cand["frame_idx"] - c["frame_idx"]) >= 12 for c in chosen):
            chosen.append(cand)
        if len(chosen) >= max_frames:
            break
    if len(chosen) < min(max_frames, len(candidates)):
        for cand in candidates:
            if cand not in chosen:
                chosen.append(cand)
            if len(chosen) >= max_frames:
                break

    return [c["image"] for c in chosen], [
        {"frame_idx": c["frame_idx"], **c["quality"]} for c in chosen
    ]
