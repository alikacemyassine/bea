"""Mobile browser LAN camera demo UI and multipart card/face video verification endpoint."""
import base64
import json
from pathlib import Path
import re
import tempfile
import uuid
import cv2
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
import numpy as np
from pipeline.age_gap_verifier import verify_id_vs_selfie_age_adaptive
from pipeline.audio_io import transcribe_audio_bytes
from pipeline.face_biometrics import (
    check_selfie_frame_quality,
    extract_and_border_id_portrait,
    extract_best_selfie_frames_from_video,
)
from pipeline.id_card_video import (
    IDCardQualityGate,
    extract_front_back_from_single_video,
    extract_id_card_front_back,
)

router = APIRouter(tags=["mobile-demo"])
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _img_file_to_b64(path: str | None) -> str | None:
    if not path or not Path(path).exists():
        return None
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def _bgr_to_b64(img: np.ndarray | None) -> str | None:
    if img is None or img.size == 0:
        return None
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return base64.b64encode(buf.tobytes()).decode("ascii") if ok else None


async def _decode_upload_to_bgr(upload: UploadFile) -> np.ndarray:
    raw = await upload.read()
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(status_code=400, detail=f"Invalid image file: {upload.filename}")
    return img


@router.post("/api/v1/mobile-demo/check-frame")
async def check_mobile_live_frame(
    mode: str = Form(default="card"),
    side: str = Form(default="front"),
    frame: UploadFile = File(...),
):
    """Fast live quality telemetry for mobile camera auto-capture + CLI feedback."""
    img = await _decode_upload_to_bgr(frame)
    if mode in {"face", "selfie"}:
        q = check_selfie_frame_quality(img)
        print(
            f"[mobile] LIVE FACE check: found={q.get('face_found')} passed={q.get('passed')} msg={q.get('messages')}",
            flush=True,
        )
        return {"mode": mode, **q}

    gate = IDCardQualityGate()
    q_quad = gate.evaluate_frame(img, allow_full_frame=False)
    if q_quad["card_found"]:
        print(
            f"[mobile] LIVE CARD ({side.upper()}): quad=True passed={q_quad['passed']} metrics={q_quad.get('metrics')}",
            flush=True,
        )
        return {
            "mode": "card",
            "side": side,
            "passed": q_quad["passed"],
            "card_found": True,
            "metrics": q_quad.get("metrics"),
            "messages": q_quad["messages"],
        }

    q_full = gate.evaluate_frame(img, allow_full_frame=True)
    print(
        f"[mobile] LIVE CARD ({side.upper()}): quad=False full_passed={q_full['passed']} metrics={q_full.get('metrics')}",
        flush=True,
    )
    return {
        "mode": "card",
        "side": side,
        "passed": q_full["passed"],
        "card_found": False,
        "metrics": q_full.get("metrics"),
        "messages": q_full["messages"],
    }


@router.post("/api/v1/mobile-demo/verify")
async def verify_mobile_submission(
    front_image: UploadFile | None = File(default=None),
    back_image: UploadFile | None = File(default=None),
    card_video: UploadFile | None = File(default=None),
    selfie_frames: list[UploadFile] = File(default=[]),
    selfie_video: UploadFile | None = File(default=None),
    anti_spoofing: bool = Form(default=True),
):
    """Run ID front/back quality + Deep OCR + left portrait + live selfie biometric check."""
    session_id = f"mob_{uuid.uuid4().hex[:8]}"
    print(f"\n[mobile] === Starting verification {session_id} ===", flush=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        gate = IDCardQualityGate()

        if card_video is not None:
            cv_path = tmp_dir / (card_video.filename or "card_video.mp4")
            cv_path.write_bytes(await card_video.read())
            print(f"[mobile] Splitting card_video ({cv_path.name})...", flush=True)
            split = extract_front_back_from_single_video(str(cv_path), str(tmp_dir), session_id)
            front_path, back_path = split["front_path"], split["back_path"]
            front_quality = {"passed": split["front_meta"]["passed"], "metrics": split["front_meta"]}
            back_quality = {"passed": split["back_meta"]["passed"], "metrics": split["back_meta"]}
        elif front_image is not None and back_image is not None:
            f_bgr = await _decode_upload_to_bgr(front_image)
            b_bgr = await _decode_upload_to_bgr(back_image)
            fq = gate.evaluate_frame(f_bgr, allow_full_frame=True)
            bq = gate.evaluate_frame(b_bgr, allow_full_frame=True)
            f_save = fq["warped_card"] if fq["warped_card"] is not None else f_bgr
            b_save = bq["warped_card"] if bq["warped_card"] is not None else b_bgr
            front_path = str(tmp_dir / f"{session_id}_front.png")
            back_path = str(tmp_dir / f"{session_id}_back.png")
            cv2.imwrite(front_path, f_save)
            cv2.imwrite(back_path, b_save)
            front_quality = {"passed": fq["passed"], "messages": fq["messages"], "metrics": fq.get("metrics")}
            back_quality = {"passed": bq["passed"], "messages": bq["messages"], "metrics": bq.get("metrics")}
            print(f"[mobile] Front={front_quality['passed']} Back={back_quality['passed']}", flush=True)
        else:
            raise HTTPException(
                status_code=400,
                detail="Upload either (front_image + back_image) or card_video",
            )

        print("[mobile] Running Deep OCR + 18-digit NIN + TD1 MRZ...", flush=True)
        id_data = extract_id_card_front_back(front_path, back_path)
        print(
            f"[mobile] OCR done: name={id_data.get('full_name_latin')} | nin={id_data.get('nin')} | mrz_valid={id_data.get('mrz_valid')}",
            flush=True,
        )

        decoded_selfies: list[np.ndarray] = []
        selfie_quality_reports: list[dict] = []
        if selfie_video is not None:
            sv_path = tmp_dir / (selfie_video.filename or "selfie_video.mp4")
            sv_path.write_bytes(await selfie_video.read())
            decoded_selfies, selfie_quality_reports = extract_best_selfie_frames_from_video(str(sv_path), max_frames=4)
        elif selfie_frames:
            for idx, sf in enumerate(selfie_frames[:5]):
                img = await _decode_upload_to_bgr(sf)
                decoded_selfies.append(img)
                q = check_selfie_frame_quality(img)
                selfie_quality_reports.append({"frame_idx": idx, **q})

        bio_res = None
        if decoded_selfies:
            print(f"[mobile] Running Biometrics on {len(decoded_selfies)} selfie frame(s)...", flush=True)
            bio_res = verify_id_vs_selfie_age_adaptive(
                user_id=session_id,
                card_front_path=front_path,
                selfie_frames=decoded_selfies,
                dob_str=id_data.get("date_of_birth"),
                issue_date_str=id_data.get("issue_date"),
                output_dir=str(tmp_dir),
                anti_spoofing=anti_spoofing,
            )
            bio_res.pop("adult_embedding", None)
            print(
                f"[mobile] Biometric result: status={bio_res.get('verified_status')} liveness={bio_res.get('liveness_score')} cos_dist={bio_res.get('cosine_distance')}",
                flush=True,
            )

        portrait_info = (bio_res or {}).get("portrait_info") or {}
        if not portrait_info:
            portrait_info = extract_and_border_id_portrait(front_path, str(tmp_dir), session_id)

        return {
            "session_id": session_id,
            "card_quality": {"front": front_quality, "back": back_quality},
            "id_card": {k: v for k, v in id_data.items() if k != "ocr_raw_text"},
            "ocr_raw_text": id_data.get("ocr_raw_text"),
            "selfie_quality": selfie_quality_reports,
            "biometrics": bio_res,
            "previews": {
                "front_bordered_b64": _img_file_to_b64(portrait_info.get("bordered_card_path")) or _img_file_to_b64(front_path),
                "back_b64": _img_file_to_b64(back_path),
                "portrait_b64": _img_file_to_b64(portrait_info.get("portrait_path")),
                "selfie_b64": _bgr_to_b64(decoded_selfies[0]) if decoded_selfies else None,
            },
        }


@router.post("/api/v1/mobile-demo/stt/transcribe")
async def mobile_transcribe_speech(
    audio: UploadFile = File(...),
    language: str = Form(default="fr"),
    engine: str = Form(default="auto"),
    context: str = Form(default=""),
):
    """Transcribe mobile microphone audio via Gemini 2.5 Audio (default) or Faster-Whisper."""
    raw = await audio.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty audio upload")
    res = transcribe_audio_bytes(
        raw,
        filename=audio.filename or "mic.wav",
        language=language,
        engine=engine,
        context=context or None,
    )
    print(
        f"[mobile/STT] engine={res.get('engine_used')} lang={res.get('language')} "
        f"(p={res.get('language_probability')}) dur={res.get('duration_sec')}s -> \"{res.get('text')}\"",
        flush=True,
    )
    return res


@router.get("/api/v1/mobile-demo/voice-bundle/{user_id}")
def get_mobile_voice_bundle(user_id: str):
    """Return pre-synthesized MP3 URLs and text prompts for an interview session."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", user_id):
        raise HTTPException(status_code=400, detail="Invalid user_id")
    manifest = PROJECT_ROOT / "data" / "tts_cache" / user_id / "bundle.json"
    if not manifest.exists():
        raise HTTPException(status_code=404, detail=f"No voice bundle cached for {user_id}")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    base = f"/api/v1/mobile-demo/voice-bundle/{user_id}"
    return {
        "user_id": user_id,
        "first_name": data.get("first_name"),
        "lang": data.get("lang", "fr"),
        "intro": {"text": data["intro"]["text"], "url": f"{base}/intro.mp3"},
        "questions": [
            {"id": q["id"], "text": q["text"], "url": f"{base}/q{i + 1}.mp3"}
            for i, q in enumerate(data.get("questions", []))
        ],
        "acks": [
            {"turn": a["turn"], "text": a["text"], "url": f"{base}/ack_{a['turn']}.mp3"}
            for a in data.get("acks", [])
        ],
    }


@router.get("/api/v1/mobile-demo/voice-bundle/{user_id}/{clip_name}")
def stream_mobile_voice_clip(user_id: str, clip_name: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", user_id):
        raise HTTPException(status_code=400, detail="Invalid user_id")
    if not re.fullmatch(r"(intro|q[1-3]|ack_[1-3])\.mp3", clip_name):
        raise HTTPException(status_code=400, detail="Invalid clip name")
    clip_path = PROJECT_ROOT / "data" / "tts_cache" / user_id / clip_name
    if not clip_path.exists():
        raise HTTPException(status_code=404, detail="Clip not found")
    return FileResponse(str(clip_path), media_type="audio/mpeg", filename=clip_name)


MOBILE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
<title>BEA Mobile Biometric KYC Test</title>
<style>
  :root { --bg:#09111f; --card:#101c30; --accent:#18c97a; --warn:#f59e0b; --err:#ef4444; --text:#eef4ff; --muted:#9fb1d0; }
  * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { margin:0; background:var(--bg); color:var(--text); padding:12px; padding-bottom:48px; }
  h1 { font-size:1.05rem; margin:0 0 8px; display:flex; align-items:center; justify-content:space-between; }
  .pill { font-size:0.72rem; background:#143628; color:var(--accent); padding:3px 8px; border-radius:999px; border:1px solid #1e6045; }
  .panel { background:var(--card); border:1px solid #1e2e4a; border-radius:14px; padding:10px; margin-bottom:10px; }
  .steps { display:grid; grid-template-columns:repeat(3,1fr); gap:6px; margin-bottom:8px; }
  .step-chip { background:#0c1629; border:1px solid #223659; border-radius:8px; padding:6px 4px; text-align:center; font-size:0.72rem; color:var(--muted); }
  .step-chip.done { border-color:var(--accent); color:#4ade80; background:#0d2b1f; font-weight:700; }
  .step-chip.active { border-color:#38bdf8; color:#e0f2fe; font-weight:700; }
  .cam-wrap { position:relative; width:100%; border-radius:12px; overflow:hidden; background:#000; aspect-ratio:4/3; display:flex; align-items:center; justify-content:center; }
  video { width:100%; height:100%; object-fit:cover; }
  .guide-box { position:absolute; width:84%; aspect-ratio:1.586/1; border:3px dashed #38bdf8; border-radius:10px; pointer-events:none; box-shadow:0 0 0 9999px rgba(0,0,0,0.35); transition:border-color 0.2s; }
  .guide-box.ready { border-color:#22c55e; border-style:solid; }
  .guide-label { position:absolute; bottom:8px; left:50%; transform:translateX(-50%); background:rgba(0,0,0,0.78); color:#fff; font-size:0.74rem; padding:4px 10px; border-radius:999px; white-space:nowrap; max-width:94%; overflow:hidden; text-overflow:ellipsis; }
  .btn-row { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:8px; }
  button, label.btn { display:block; width:100%; text-align:center; padding:10px 8px; border-radius:10px; border:none; font-weight:600; font-size:0.84rem; cursor:pointer; background:#1e3354; color:var(--text); -webkit-tap-highlight-color:transparent; }
  button.primary { background:var(--accent); color:#042014; }
  button.warn { background:#d97706; color:#fff; }
  button.big { margin-top:8px; padding:12px; font-size:0.92rem; }
  button:disabled { opacity:0.45; cursor:not-allowed; }
  input[type=file] { display:none; }
  .thumbs { display:grid; grid-template-columns:repeat(3,1fr); gap:6px; margin-top:8px; }
  .thumb { background:#0a1425; border:1px solid #223452; border-radius:8px; padding:4px; text-align:center; font-size:0.70rem; color:var(--muted); }
  .thumb img { width:100%; height:56px; object-fit:cover; border-radius:5px; display:block; margin-bottom:3px; background:#050b16; }
  .status { font-size:0.78rem; color:#93c5fd; margin-top:7px; min-height:20px; background:#091325; border-radius:7px; padding:6px 8px; border:1px solid #1b2d4a; }
  .res-grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:8px; }
  .badge { display:inline-block; padding:3px 8px; border-radius:6px; font-size:0.75rem; font-weight:700; }
  .ok { background:#103a28; color:#4ade80; }
  .warnb { background:#3b270b; color:#fbbf24; }
  .bad { background:#3f1419; color:#f87171; }
  pre { background:#060c18; border:1px solid #1a2944; border-radius:8px; padding:10px; font-size:0.72rem; overflow-x:auto; color:#cfe2ff; white-space:pre-wrap; word-break:break-word; }
</style>
</head>
<body>
  <h1>BEA Biometric KYC <span class="pill" id="netPill">HTTPS Ready</span></h1>

  <div class="panel" id="voicePanel">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:6px;">
      <strong>5. Entretien Vocal FR (Kokoro MP3 + STT)</strong>
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
        <select id="sttEngine" autocomplete="off" style="background:#0a1425;color:#4ade80;border:1px solid #223452;border-radius:6px;padding:4px 6px;font-size:0.75rem;">
          <option value="gemini" selected>Gemini 2.5 Audio (Précis)</option>
          <option value="whisper-small">Whisper Small (Local)</option>
          <option value="whisper-base">Whisper Base (Rapide)</option>
        </select>
        <select id="sttLang" autocomplete="off" onchange="initVoiceBundle(false)" style="background:#0a1425;color:#eef4ff;border:1px solid #223452;border-radius:6px;padding:4px 6px;font-size:0.75rem;">
          <option value="fr" selected>Français (fr)</option>
          <option value="en">English (en)</option>
          <option value="auto">Auto (fr/ar/en)</option>
        </select>
      </div>
    </div>
    <div id="voicePromptBox" class="status" style="color:#e2e8f0;margin-bottom:8px;">
      Question 1 prête — appuyez sur ▶ Q1 pour écouter, puis 🎙️ Parler.
    </div>
    <audio id="ttsAudio" playsinline controls style="width:100%;height:36px;margin-bottom:8px;"></audio>
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:6px;">
      <button onclick="playClipKind('intro')">▶ Intro</button>
      <button class="primary" onclick="selectQuestion(0, true)">▶ Q1</button>
      <button class="primary" onclick="selectQuestion(1, true)">▶ Q2</button>
      <button class="primary" onclick="selectQuestion(2, true)">▶ Q3</button>
    </div>
    <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-bottom:8px;">
      <button onclick="playAck(0)">Merci 1</button>
      <button onclick="playAck(1)">Merci 2</button>
      <button onclick="playAck(2)">Merci 3</button>
    </div>
    <button id="micBtn" class="primary big" onclick="toggleMicRecord()">🎙️ Parler maintenant (Audio FR)</button>
    <label class="btn" style="margin-top:8px;">Ou importer / enregistrer un fichier audio
      <input type="file" accept="audio/*" onchange="uploadAudioFile(this)">
    </label>
    <div id="qaGuideList" style="margin-top:10px;font-size:0.78rem;line-height:1.4;color:#cbd5e1;background:#081224;border:1px solid #1d2f4e;border-radius:8px;padding:8px;"></div>
    <div id="sttLog" style="font-size:0.80rem;color:#93c5fd;margin-top:8px;white-space:pre-wrap;"></div>
  </div>

  <div class="panel">
    <div class="steps">
      <div class="step-chip active" id="chipFront">1. ID Front</div>
      <div class="step-chip" id="chipBack">2. ID Back</div>
      <div class="step-chip" id="chipSelfie">3. Live Face</div>
    </div>

    <div class="cam-wrap" id="camWrap">
      <video id="cam" autoplay playsinline muted></video>
      <div id="guide" class="guide-box"></div>
      <div id="guideLabel" class="guide-label">Starting camera...</div>
    </div>

    <div class="thumbs">
      <div class="thumb"><img id="prevFront" alt="">ID Front</div>
      <div class="thumb"><img id="prevBack" alt="">ID Back</div>
      <div class="thumb"><img id="prevSelfie" alt="">Live Face</div>
    </div>

    <div class="status" id="camStatus">Tap a button below to capture.</div>

    <div class="btn-row">
      <button onclick="startCam('environment')">Rear Cam (ID)</button>
      <button onclick="startCam('user')">Front Cam (Face)</button>
    </div>
    <div class="btn-row">
      <button class="primary" id="btnFront" onclick="snapCard('front')">1. Snap ID Front</button>
      <button class="primary" id="btnBack" onclick="snapCard('back')">2. Snap ID Back</button>
    </div>
    <button class="primary big" id="btnSelfie" onclick="snapSelfieBurst()">3. Capture Selfie Burst (3 frames)</button>
    <button class="warn big" id="autoBtn" onclick="toggleAutoScan()">Auto-Scan Card &amp; Lock: OFF</button>
    <button id="verifyBtn" class="primary big" onclick="submitVerify()" disabled>4. Verify Identity with BEA AI</button>
  </div>

  <div class="panel" id="resultsPanel" style="display:none;">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
      <strong>AI Verification Report</strong>
      <span id="verdictBadge" class="badge"></span>
    </div>
    <div id="metricsSummary" style="font-size:0.82rem;line-height:1.45;"></div>
    <div class="res-grid" id="previewResultImgs"></div>
    <pre id="jsonOut"></pre>
  </div>

  <div class="panel">
    <div style="font-size:0.78rem;font-weight:600;margin-bottom:6px;color:var(--muted);">Alternative: Native Camera Photos / Videos</div>
    <div class="btn-row">
      <label class="btn">Photo Front<input type="file" accept="image/*" capture="environment" onchange="loadImgFile('front', this)"></label>
      <label class="btn">Photo Back<input type="file" accept="image/*" capture="environment" onchange="loadImgFile('back', this)"></label>
    </div>
    <div class="btn-row">
      <label class="btn">Selfie Photo<input type="file" accept="image/*" capture="user" onchange="loadImgFile('selfie', this)"></label>
      <label class="btn">Upload Videos<input type="file" accept="video/*" multiple onchange="loadVideosHint(this)"></label>
    </div>
  </div>

<script>
const state = {
  stream: null, facing: 'environment',
  front: null, back: null, selfies: [],
  cardVideo: null, selfieVideo: null,
  autoTimer: null, autoBusy: false, currentSide: 'front', goodStreak: 0
};
const vid = document.getElementById('cam');
const st = document.getElementById('camStatus');
const guide = document.getElementById('guide');
const guideLabel = document.getElementById('guideLabel');

window.onerror = (msg) => { st.textContent = 'JS Error: ' + msg; };

function logStatus(msg) {
  st.textContent = msg;
}

async function startCam(facing) {
  state.facing = facing;
  if (state.stream) state.stream.getTracks().forEach(t => t.stop());
  try {
    state.stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: facing }, width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false
    });
    vid.srcObject = state.stream;
    await vid.play().catch(() => {});
    guide.style.aspectRatio = facing === 'user' ? '0.85/1' : '1.586/1';
    guideLabel.textContent = facing === 'user' ? 'Center face cleanly' : `Align ID ${state.currentSide.toUpperCase()} inside box`;
    logStatus((facing === 'user' ? 'Front' : 'Rear') + ' camera ready.');
  } catch (err) {
    logStatus('Camera error: ' + err.message + '. Use HTTPS or Native buttons below.');
  }
}

function dataUrlToBlob(dataUrl) {
  const parts = dataUrl.split(',');
  const mime = parts[0].match(/:(.*?);/)[1];
  const bin = atob(parts[1]);
  const arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  return new Blob([arr], { type: mime });
}

function captureAlignedFrameBlob(cropToGuide) {
  const vw = vid.videoWidth, vh = vid.videoHeight;
  if (!vw || !vh) {
    logStatus('Video frame not ready yet (' + vw + 'x' + vh + ') — tap Rear Cam first.');
    return null;
  }

  let sx = 0, sy = 0, sw = vw, sh = vh;
  if (cropToGuide && state.facing === 'environment') {
    const wrapRect = document.getElementById('camWrap').getBoundingClientRect();
    const gRect = guide.getBoundingClientRect();
    if (wrapRect.width > 0 && wrapRect.height > 0 && gRect.width > 0) {
      // Account for object-fit: cover scaling from video source to camWrap display
      const scale = Math.max(wrapRect.width / vw, wrapRect.height / vh);
      const dispW = vw * scale, dispH = vh * scale;
      const offX = (wrapRect.width - dispW) / 2;
      const offY = (wrapRect.height - dispH) / 2;
      sx = Math.max(0, Math.round(((gRect.left - wrapRect.left) - offX) / scale));
      sy = Math.max(0, Math.round(((gRect.top - wrapRect.top) - offY) / scale));
      sw = Math.min(vw - sx, Math.max(64, Math.round(gRect.width / scale)));
      sh = Math.min(vh - sy, Math.max(64, Math.round(gRect.height / scale)));
    }
  }

  const c = document.createElement('canvas');
  c.width = sw;
  c.height = sh;
  const ctx = c.getContext('2d');
  ctx.drawImage(vid, sx, sy, sw, sh, 0, 0, sw, sh);
  const dataUrl = c.toDataURL('image/jpeg', 0.92);
  return { blob: dataUrlToBlob(dataUrl), dataUrl };
}

async function pingFrameCheck(mode, side, blob) {
  const fd = new FormData();
  fd.append('mode', mode);
  fd.append('side', side);
  fd.append('frame', blob, `${mode}_${side}.jpg`);
  const resp = await fetch('/api/v1/mobile-demo/check-frame', { method: 'POST', body: fd });
  if (!resp.ok) throw new Error('HTTP ' + resp.status);
  return await resp.json();
}

function refreshStepChips() {
  document.getElementById('chipFront').className = 'step-chip ' + (state.front ? 'done' : state.currentSide === 'front' ? 'active' : '');
  document.getElementById('chipBack').className = 'step-chip ' + (state.back ? 'done' : state.currentSide === 'back' ? 'active' : '');
  document.getElementById('chipSelfie').className = 'step-chip ' + (state.selfies.length || state.selfieVideo ? 'done' : state.currentSide === 'selfie' ? 'active' : '');
  const hasCard = (state.front && state.back) || state.cardVideo;
  document.getElementById('verifyBtn').disabled = !hasCard;
}

async function snapCard(side) {
  try {
    if (!state.stream) await startCam('environment');
    logStatus('Snapping ID ' + side.toUpperCase() + '...');
    const cap = captureAlignedFrameBlob(true);
    if (!cap) return;
    state[side] = cap.blob;
    document.getElementById(side === 'front' ? 'prevFront' : 'prevBack').src = cap.dataUrl;
    state.currentSide = (side === 'front' && !state.back) ? 'back' : 'selfie';
    refreshStepChips();

    // Send frame telemetry immediately to server so PC CLI logs it & gives quality readout
    const chk = await pingFrameCheck('card', side, cap.blob).catch(e => ({ passed: false, messages: [e.message] }));
    guideLabel.textContent = side.toUpperCase() + ' snapped! ' + (side === 'front' ? 'Now flip to BACK' : 'Now switch to Front Cam');
    logStatus(`${side.toUpperCase()} saved (${Math.round(cap.blob.size/1024)} KB) — ${chk.messages ? chk.messages.join(', ') : 'OK'}`);
  } catch (err) {
    logStatus('Snap error: ' + err.message);
  }
}

async function snapSelfieBurst() {
  try {
    if (!state.stream || state.facing !== 'user') {
      await startCam('user');
      await new Promise(r => setTimeout(r, 700));
    }
    state.selfies = [];
    let firstPreview = null;
    for (let i = 0; i < 3; i++) {
      guideLabel.textContent = `Capturing face ${i + 1}/3... Look straight!`;
      logStatus(`Capturing selfie ${i + 1}/3...`);
      const cap = captureAlignedFrameBlob(false);
      if (cap) {
        state.selfies.push(cap.blob);
        if (!firstPreview) firstPreview = cap.dataUrl;
      }
      await new Promise(r => setTimeout(r, 450));
    }
    if (firstPreview) document.getElementById('prevSelfie').src = firstPreview;
    refreshStepChips();
    if (state.selfies.length) {
      const chk = await pingFrameCheck('face', 'selfie', state.selfies[0]).catch(() => ({}));
      guideLabel.textContent = 'Selfie ready! Tap Verify Identity';
      logStatus(`Selfie captured (${state.selfies.length} frames) — ${(chk.messages || ['Ready']).join(', ')}`);
    }
  } catch (err) {
    logStatus('Selfie error: ' + err.message);
  }
}

function toggleAutoScan() {
  const btn = document.getElementById('autoBtn');
  if (state.autoTimer) {
    clearInterval(state.autoTimer);
    state.autoTimer = null;
    btn.textContent = 'Auto-Scan Card & Lock: OFF';
    guide.classList.remove('ready');
    return;
  }
  btn.textContent = 'Auto-Scan Card & Lock: ON';
  state.goodStreak = 0;
  state.autoTimer = setInterval(async () => {
    if (state.autoBusy || !state.stream || state.facing !== 'environment') return;
    if (state.front && state.back) { toggleAutoScan(); return; }
    const targetSide = !state.front ? 'front' : 'back';
    state.autoBusy = true;
    try {
      const cap = captureAlignedFrameBlob(true);
      if (!cap) return;
      const res = await pingFrameCheck('card', targetSide, cap.blob);
      if (res.passed) {
        state.goodStreak++;
        guide.classList.add('ready');
        guideLabel.textContent = `${targetSide.toUpperCase()} LOCKED (${state.goodStreak}/2)`;
        if (state.goodStreak >= 2) {
          state.goodStreak = 0;
          await snapCard(targetSide);
        }
      } else {
        state.goodStreak = 0;
        guide.classList.remove('ready');
        guideLabel.textContent = (res.messages || ['Adjust framing']).join(' | ');
      }
    } catch (e) {
      logStatus('Auto-scan error: ' + e.message);
    } finally {
      state.autoBusy = false;
    }
  }, 850);
}

function loadImgFile(slot, input) {
  const f = input.files[0];
  if (!f) return;
  const r = new FileReader();
  r.onload = () => {
    if (slot === 'selfie') {
      state.selfies = [f];
      document.getElementById('prevSelfie').src = r.result;
    } else {
      state[slot] = f;
      document.getElementById(slot === 'front' ? 'prevFront' : 'prevBack').src = r.result;
    }
    refreshStepChips();
    logStatus('Loaded ' + slot + ' photo (' + Math.round(f.size/1024) + ' KB).');
  };
  r.readAsDataURL(f);
}

function loadVideosHint(input) {
  for (const f of input.files) {
    if (f.name.toLowerCase().includes('face')) state.selfieVideo = f;
    else state.cardVideo = f;
  }
  refreshStepChips();
  logStatus(`Videos ready: card=${state.cardVideo ? state.cardVideo.name : 'none'}, face=${state.selfieVideo ? state.selfieVideo.name : 'none'}`);
}

async function submitVerify() {
  const btn = document.getElementById('verifyBtn');
  btn.disabled = true; btn.textContent = 'Running OCR + Face Biometrics...';
  logStatus('Uploading to BEA AI backend (wait ~10-20s for OCR + Face match)...');
  const fd = new FormData();
  if (state.cardVideo) fd.append('card_video', state.cardVideo);
  else {
    fd.append('front_image', state.front, 'front.jpg');
    fd.append('back_image', state.back, 'back.jpg');
  }
  if (state.selfieVideo) fd.append('selfie_video', state.selfieVideo);
  else state.selfies.forEach((b, i) => fd.append('selfie_frames', b, `selfie_${i}.jpg`));

  try {
    const resp = await fetch('/api/v1/mobile-demo/verify', { method: 'POST', body: fd });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || resp.statusText);
    renderResult(data);
    logStatus('Verification complete!');
  } catch (e) {
    logStatus('Verification error: ' + e.message);
    alert('Verification error: ' + e.message);
  } finally {
    btn.disabled = false; btn.textContent = '4. Verify Identity with BEA AI';
  }
}

function renderResult(d) {
  document.getElementById('resultsPanel').style.display = 'block';
  const bio = d.biometrics || {};
  const idc = d.id_card || {};
  const bdg = document.getElementById('verdictBadge');
  const v = bio.verified_status || (idc.mrz_valid ? 'OCR_OK' : 'CHECK');
  bdg.textContent = v;
  bdg.className = 'badge ' + (v === 'MATCH' || v === 'OCR_OK' ? 'ok' : v.includes('GRAY') ? 'warnb' : 'bad');

  document.getElementById('metricsSummary').innerHTML = `
    <div><b>Name:</b> ${idc.full_name_latin || '-'} / ${idc.full_name_arabic || '-'}</div>
    <div><b>NIN (18d):</b> ${idc.nin || '-'} (valid=${idc.nin_validation?.format_valid})</div>
    <div><b>DOB / Issue:</b> ${idc.date_of_birth || '-'} / ${idc.issue_date || '-'}</div>
    <div><b>TD1 MRZ Checksums:</b> ${idc.mrz_valid}</div>
    <div><b>Age Regime:</b> ${bio.age_metadata?.regime || '-'} (card age: ${bio.age_metadata?.card_age_years || '-'} yrs)</div>
    <div><b>Liveness:</b> ${bio.liveness_passed} (score: ${bio.liveness_score ?? '-'})</div>
    <div><b>Cosine Distance:</b> ${bio.cosine_distance ?? '-'} (Similarity: ${bio.cosine_similarity ?? '-'})</div>
  `;

  const imgs = [];
  if (d.previews?.portrait_b64) imgs.push(`<div><img src="data:image/jpeg;base64,${d.previews.portrait_b64}" style="width:100%;border-radius:8px;"><div style="font-size:0.72rem;color:#9fb1d0">ID Portrait (Left Crop)</div></div>`);
  if (d.previews?.selfie_b64) imgs.push(`<div><img src="data:image/jpeg;base64,${d.previews.selfie_b64}" style="width:100%;border-radius:8px;"><div style="font-size:0.72rem;color:#9fb1d0">Live Selfie</div></div>`);
  if (d.previews?.front_bordered_b64) imgs.push(`<div style="grid-column:1/-1"><img src="data:image/jpeg;base64,${d.previews.front_bordered_b64}" style="width:100%;border-radius:8px;"></div>`);
  document.getElementById('previewResultImgs').innerHTML = imgs.join('');
  document.getElementById('jsonOut').textContent = JSON.stringify({ id_card: idc, biometrics: bio }, null, 2);
  document.getElementById('resultsPanel').scrollIntoView({ behavior: 'smooth' });
}

// --- Mobile Voice Interview (Pre-loaded Questions + Sync iOS Audio + Pure-WAV Whisper FR STT) ---
const PREMADE_BUNDLES = {
  fr: {
    user_id: 'karim_demo_fr',
    first_name: 'Karim',
    lang: 'fr',
    intro: {
      text: 'Bonjour Karim, merci pour vos documents. Passons rapidement à quelques questions de vérification.',
      url: '/api/v1/mobile-demo/voice-bundle/karim_demo_fr/intro.mp3'
    },
    questions: [
      {
        id: 'iq1',
        text: "Pourriez-vous confirmer votre date et lieu de naissance, ou la date et le lieu d'émission de votre carte d'identité ?",
        expected_answer: "Je suis né le 14 mai 1996 à Alger Centre (carte émise le 10 février 2024).",
        url: '/api/v1/mobile-demo/voice-bundle/karim_demo_fr/q1.mp3'
      },
      {
        id: 'iq2',
        text: "Pouvez-vous nous donner le numéro de votre appartement et le nom de la rue de votre adresse de résidence ?",
        expected_answer: "Appartement numéro 4, 16 rue Didouche Mourad, Alger Centre.",
        url: '/api/v1/mobile-demo/voice-bundle/karim_demo_fr/q2.mp3'
      },
      {
        id: 'iq3',
        text: "Quel est votre employeur et votre fonction actuelle, et quelle est la raison principale de l'ouverture de ce compte chez BEA ?",
        expected_answer: "Je suis ingénieur logiciel senior chez El Djazair Tech Solutions, pour la domiciliation de salaire.",
        url: '/api/v1/mobile-demo/voice-bundle/karim_demo_fr/q3.mp3'
      }
    ],
    acks: [
      { turn: 1, text: "Merci Karim. Passons à la question suivante.", url: '/api/v1/mobile-demo/voice-bundle/karim_demo_fr/ack_1.mp3' },
      { turn: 2, text: "Merci Karim. Voici la dernière question.", url: '/api/v1/mobile-demo/voice-bundle/karim_demo_fr/ack_2.mp3' },
      { turn: 3, text: "Merci beaucoup Karim. Vos réponses sont enregistrées, nous finalisons votre vérification.", url: '/api/v1/mobile-demo/voice-bundle/karim_demo_fr/ack_3.mp3' }
    ]
  },
  en: {
    user_id: 'karim_demo',
    first_name: 'Karim',
    lang: 'en',
    intro: {
      text: "Hello Karim, thank you for submitting your BEA documents. Let's quickly confirm a few details.",
      url: '/api/v1/mobile-demo/voice-bundle/karim_demo/intro.mp3'
    },
    questions: [
      {
        id: 'iq1',
        text: "Can you please confirm your date of birth and the wilaya where you were born?",
        expected_answer: "May 14, 1996 in Alger Centre.",
        url: '/api/v1/mobile-demo/voice-bundle/karim_demo/q1.mp3'
      },
      {
        id: 'iq2',
        text: "Could you tell me the street name and apartment number from your registered address?",
        expected_answer: "Apartment 4, 16 Rue Didouche Mourad, Alger Centre.",
        url: '/api/v1/mobile-demo/voice-bundle/karim_demo/q2.mp3'
      },
      {
        id: 'iq3',
        text: "What is your current occupation and what is the primary reason for opening an account with Banque Exterieure d'Algerie?",
        expected_answer: "Software engineer at El Djazair Tech Solutions, opening this account for salary and QR payments.",
        url: '/api/v1/mobile-demo/voice-bundle/karim_demo/q3.mp3'
      }
    ],
    acks: [
      { turn: 1, text: "Thank you, Karim. Let's move to the next question.", url: '/api/v1/mobile-demo/voice-bundle/karim_demo/ack_1.mp3' },
      { turn: 2, text: "Thank you, Karim. Just one final question.", url: '/api/v1/mobile-demo/voice-bundle/karim_demo/ack_2.mp3' },
      { turn: 3, text: "Thank you very much, Karim. All your answers are recorded and we are completing your verification now.", url: '/api/v1/mobile-demo/voice-bundle/karim_demo/ack_3.mp3' }
    ]
  }
};

const vState = {
  bundle: PREMADE_BUNDLES.fr, turnIdx: 0, recording: false,
  micStream: null, audioCtx: null, procNode: null, chunks: [],
  answers: []
};
const ttsAudio = document.getElementById('ttsAudio');

function playSyncUrl(url, labelText) {
  if (!url) return;
  if (labelText) document.getElementById('voicePromptBox').textContent = labelText;
  ttsAudio.pause();
  ttsAudio.src = url;
  ttsAudio.load();
  const p = ttsAudio.play();
  if (p && typeof p.catch === 'function') {
    p.catch((err) => {
      document.getElementById('sttLog').textContent += `\n🔊 Appuyez sur ▶ dans le lecteur ci-dessus (${err.message})`;
    });
  }
}

function renderQaGuide() {
  const b = vState.bundle;
  const el = document.getElementById('qaGuideList');
  el.innerHTML = b.questions.map((q, i) => `
    <div style="margin-bottom:6px;padding-bottom:6px;border-bottom:1px solid #162540;">
      <div><b style="color:${i === vState.turnIdx ? '#4ade80' : '#93c5fd'}">Q${i + 1}:</b> ${q.text}</div>
      <div style="color:#fbbf24;margin-top:2px;"><b>Réponse test:</b> "${q.expected_answer || '-'}"</div>
    </div>
  `).join('');
}

function initVoiceBundle(autoPlayIntro) {
  const sel = document.getElementById('sttLang').value;
  const key = sel === 'en' ? 'en' : 'fr';
  vState.bundle = PREMADE_BUNDLES[key];
  vState.turnIdx = 0;
  vState.answers = [];
  renderQaGuide();
  const q0 = vState.bundle.questions[0];
  ttsAudio.src = q0.url;
  document.getElementById('voicePromptBox').textContent = `Question 1/${vState.bundle.questions.length}: ${q0.text}`;
  if (autoPlayIntro) playSyncUrl(vState.bundle.intro.url, `Intro: ${vState.bundle.intro.text}`);

  // Quietly refresh from server cache without blocking iPhone audio tap gesture
  fetch('/api/v1/mobile-demo/voice-bundle/' + vState.bundle.user_id)
    .then(r => r.ok ? r.json() : null)
    .then(d => {
      if (!d) return;
      d.questions = d.questions.map((q, i) => ({
        ...q,
        expected_answer: (PREMADE_BUNDLES[key].questions[i] || {}).expected_answer || ''
      }));
      vState.bundle = d;
      renderQaGuide();
    })
    .catch(() => {});
}

function playClipKind(kind) {
  if (kind === 'intro') {
    ttsAudio.onended = () => {
      ttsAudio.onended = null;
      selectQuestion(0, true);
    };
    playSyncUrl(vState.bundle.intro.url, `Intro: ${vState.bundle.intro.text}`);
  }
}

function selectQuestion(idx, shouldPlay) {
  const q = vState.bundle.questions[idx];
  if (!q) return;
  vState.turnIdx = idx;
  ttsAudio.onended = null;
  renderQaGuide();
  const label = `Question ${idx + 1}/${vState.bundle.questions.length}: ${q.text}`;
  if (shouldPlay) playSyncUrl(q.url, label);
  else { ttsAudio.src = q.url; document.getElementById('voicePromptBox').textContent = label; }
}

function playAck(idx) {
  const ack = vState.bundle.acks[idx];
  if (!ack) return;
  ttsAudio.onended = null;
  playSyncUrl(ack.url, ack.text);
}

function encodeWavNative(floatChunks, inputRate) {
  let total = 0;
  for (const c of floatChunks) total += c.length;
  const merged = new Float32Array(total);
  let off = 0;
  for (const c of floatChunks) { merged.set(c, off); off += c.length; }

  // Encode at native mic rate (e.g. 48kHz) with zero aliasing; backend FFmpeg does clean sinc resampling to 16kHz
  const sr = Math.max(8000, Math.round(inputRate || 48000));
  const outLen = Math.max(1, merged.length);
  const buf = new ArrayBuffer(44 + outLen * 2);
  const dv = new DataView(buf);
  const wStr = (p, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(p + i, s.charCodeAt(i)); };
  wStr(0, 'RIFF'); dv.setUint32(4, 36 + outLen * 2, true); wStr(8, 'WAVE');
  wStr(12, 'fmt '); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
  dv.setUint32(24, sr, true); dv.setUint32(28, sr * 2, true);
  dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
  wStr(36, 'data'); dv.setUint32(40, outLen * 2, true);
  let idx = 44;
  for (let i = 0; i < merged.length; i++, idx += 2) {
    const s = Math.max(-1, Math.min(1, merged[i]));
    dv.setInt16(idx, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
  }
  return new Blob([buf], { type: 'audio/wav' });
}

async function sendAudioToWhisper(blob, filename) {
  const lang = document.getElementById('sttLang').value;
  const eng = document.getElementById('sttEngine').value;
  const qCtx = (vState.bundle && vState.bundle.questions[vState.turnIdx] && vState.bundle.questions[vState.turnIdx].text) || '';
  const logEl = document.getElementById('sttLog');
  logEl.textContent += `\n⏳ Transcription (${eng} / ${lang})...`;
  const fd = new FormData();
  fd.append('audio', blob, filename);
  fd.append('language', lang);
  fd.append('engine', eng);
  fd.append('context', qCtx);
  const resp = await fetch('/api/v1/mobile-demo/stt/transcribe', { method: 'POST', body: fd });
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.detail || resp.statusText);

  const heard = data.text || '(aucune parole détectée)';
  vState.answers.push(heard);
  logEl.textContent += `\n🗣️ [${data.engine_used || eng} | ${data.language} p=${data.language_probability}] "${heard}"`;

  if (vState.bundle && vState.turnIdx < vState.bundle.acks.length) {
    const ack = vState.bundle.acks[vState.turnIdx];
    const nextIdx = vState.turnIdx + 1;
    vState.turnIdx = nextIdx;
    renderQaGuide();
    ttsAudio.onended = () => {
      ttsAudio.onended = null;
      if (nextIdx < vState.bundle.questions.length) {
        selectQuestion(nextIdx, true);
      } else {
        document.getElementById('voicePromptBox').textContent = '✅ Entretien vocal terminé !';
      }
    };
    playSyncUrl(ack.url, ack.text);
  }
}

async function toggleMicRecord() {
  const btn = document.getElementById('micBtn');
  if (!vState.recording) {
    try {
      ttsAudio.pause();
      vState.micStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        }
      });
      const AC = window.AudioContext || window.webkitAudioContext;
      vState.audioCtx = new AC();
      if (vState.audioCtx.state === 'suspended') await vState.audioCtx.resume();
      const src = vState.audioCtx.createMediaStreamSource(vState.micStream);
      vState.procNode = vState.audioCtx.createScriptProcessor(4096, 1, 1);
      const zeroGain = vState.audioCtx.createGain();
      zeroGain.gain.value = 0;
      vState.chunks = [];
      vState.procNode.onaudioprocess = (e) => {
        if (vState.recording) vState.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
      };
      src.connect(vState.procNode);
      vState.procNode.connect(zeroGain);
      zeroGain.connect(vState.audioCtx.destination);
      vState.recording = true;
      btn.textContent = '⏹ Arrêter & Transcrire';
      btn.className = 'warn big';
    } catch (e) {
      document.getElementById('sttLog').textContent += '\nErreur micro: ' + e.message;
    }
  } else {
    vState.recording = false;
    btn.disabled = true;
    btn.textContent = '⏳ Transcription en cours...';
    // Pre-unlock audio player on the user's Stop tap so iOS allows Merci playback after fetch
    const curAck = vState.bundle.acks[vState.turnIdx];
    if (curAck) { ttsAudio.src = curAck.url; ttsAudio.load(); }
    const nativeRate = vState.audioCtx ? vState.audioCtx.sampleRate : 48000;
    try {
      if (vState.procNode) vState.procNode.disconnect();
      if (vState.micStream) vState.micStream.getTracks().forEach(t => t.stop());
      if (vState.audioCtx) await vState.audioCtx.close().catch(() => {});
      const wavBlob = encodeWavNative(vState.chunks, nativeRate);
      await sendAudioToWhisper(wavBlob, 'iphone_mic.wav');
    } catch (e) {
      document.getElementById('sttLog').textContent += '\nErreur transcription: ' + e.message;
    } finally {
      btn.disabled = false;
      btn.className = 'primary big';
      btn.textContent = '🎙️ Parler maintenant (Audio FR)';
    }
  }
}

async function uploadAudioFile(input) {
  const f = input.files[0];
  if (!f) return;
  try { await sendAudioToWhisper(f, f.name); } catch (e) {
    document.getElementById('sttLog').textContent += '\nErreur audio: ' + e.message;
  }
}

window.addEventListener('load', () => { initVoiceBundle(false); startCam('environment'); });
</script>
</body>
</html>
"""


@router.get("/mobile", response_class=HTMLResponse)
def mobile_demo_page():
    return HTMLResponse(content=MOBILE_HTML)
