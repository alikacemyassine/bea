"""
Audio I/O adapter for Kokoro-ONNX TTS (with voice blending, multilingual EN/FR,
sentence chunking, and WAV export) and Faster-Whisper multilingual STT.
"""
import asyncio
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import threading
import wave
import numpy as np
from pipeline.config_loader import init_env

init_env()

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AUDIO = PROJECT_ROOT / "audio"
if not (DEFAULT_AUDIO / "stt_whisper" / "stt.py").exists():
    DEFAULT_AUDIO = PROJECT_ROOT.parent / "audio"

AUDIO_ROOT = Path(os.getenv("AUDIO_ROOT", str(DEFAULT_AUDIO))).resolve()
STT_MODULE_PATH = AUDIO_ROOT / "stt_whisper" / "stt.py"
TTS_MODULE_PATH = AUDIO_ROOT / "tts_kokoro" / "tts.py"
KOKORO_MODEL_PATH = AUDIO_ROOT / "tts_kokoro" / "kokoro-v1.0.onnx"
KOKORO_VOICES_PATH = AUDIO_ROOT / "tts_kokoro" / "voices-v1.0.bin"

_stt_module = None
_tts_module = None
_kokoro_instance = None
_kokoro_lock = threading.Lock()
_whisper_models: dict[str, object] = {}
_whisper_lock = threading.Lock()
_load_error = None


def _get_whisper(model_name: str | None = None):
    global _load_error
    chosen = (model_name or os.getenv("WHISPER_MODEL", "small")).strip() or "small"
    if chosen in _whisper_models:
        return _whisper_models[chosen]
    try:
        from faster_whisper import WhisperModel

        with _whisper_lock:
            if chosen not in _whisper_models:
                try:
                    # Prefer offline cache first so HuggingFace never stalls on .incomplete checks
                    _whisper_models[chosen] = WhisperModel(
                        chosen, device="cpu", compute_type="int8", local_files_only=True
                    )
                except Exception:
                    _whisper_models[chosen] = WhisperModel(chosen, device="cpu", compute_type="int8")
                _load_error = None
        return _whisper_models[chosen]
    except Exception as exc:
        _load_error = exc
        return None


def _get_kokoro():
    global _kokoro_instance, _load_error
    if _kokoro_instance is not None:
        return _kokoro_instance
    if not KOKORO_MODEL_PATH.exists() or not KOKORO_VOICES_PATH.exists():
        _load_error = FileNotFoundError(f"Missing Kokoro ONNX/voices in {KOKORO_MODEL_PATH.parent}")
        return None
    try:
        from kokoro_onnx import Kokoro

        with _kokoro_lock:
            if _kokoro_instance is None:
                _kokoro_instance = Kokoro(str(KOKORO_MODEL_PATH), str(KOKORO_VOICES_PATH))
                _load_error = None
        return _kokoro_instance
    except Exception as exc:
        _load_error = exc
        return None


def _load_stt_module():
    global _stt_module, _load_error
    if _stt_module is not None:
        return _stt_module
    try:
        if not STT_MODULE_PATH.exists():
            raise FileNotFoundError(f"Missing STT module: {STT_MODULE_PATH}")
        spec = importlib.util.spec_from_file_location("bea_audio_stt", STT_MODULE_PATH)
        if not spec or not spec.loader:
            raise ImportError("Could not create STT import spec")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _stt_module = mod
        return _stt_module
    except Exception as exc:
        _load_error = exc
        return None


def parse_voice_blend(voice_spec: str) -> list[tuple[str, float]]:
    """
    Parse single or blended voice spec (e.g. 'af_heart:60,am_adam:40' or 'af_heart,am_adam')
    into normalized `(voice_name, weight)` tuples.
    """
    parts = [p.strip() for p in (voice_spec or "af_heart").split(",") if p.strip()]
    weighted: list[tuple[str, float]] = []
    for part in parts:
        if ":" in part:
            name, w_str = part.split(":", 1)
            weighted.append((name.strip(), max(0.0, float(w_str))))
        else:
            weighted.append((part, 1.0))

    total = sum(w for _, w in weighted)
    if total <= 0:
        return [(weighted[0][0], 1.0)] if weighted else [("af_heart", 1.0)]
    return [(name, w / total) for name, w in weighted]


def resolve_kokoro_voice(kokoro, voice_spec: str) -> str | np.ndarray:
    """Return single voice string or blended numpy embedding vector for Kokoro."""
    parsed = parse_voice_blend(voice_spec)
    if len(parsed) == 1:
        return parsed[0][0]
    blended = None
    for name, weight in parsed:
        style = np.asarray(kokoro.get_voice_style(name), dtype=np.float32)
        blended = style * weight if blended is None else blended + (style * weight)
    return blended


def list_kokoro_voices() -> list[str]:
    kokoro = _get_kokoro()
    if kokoro is None:
        return []
    return sorted(kokoro.get_voices())


def chunk_tts_text(text: str, max_chars: int = 450) -> list[str]:
    """Split long prompts cleanly at sentence boundaries for smooth Kokoro synthesis."""
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    current = ""
    for sentence in cleaned.replace("! ", ". ").replace("? ", ". ").split(". "):
        s = sentence.strip().rstrip(".")
        if not s:
            continue
        piece = f"{s}."
        if len(current) + len(piece) + 1 <= max_chars:
            current = f"{current} {piece}".strip()
        else:
            if current:
                chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks or [cleaned]


def audio_available() -> bool:
    return bool(_get_kokoro() and (_get_whisper() or _load_stt_module()))


def audio_status() -> str:
    if audio_available():
        return f"real audio enabled via {AUDIO_ROOT}"
    return f"real audio unavailable: {_load_error}"


def _normalize_spoken_text(text: str, lang: str) -> str:
    """Adjust banking acronyms and spacing so Kokoro reads names naturally."""
    import re

    t = " ".join((text or "").split())
    if (lang or "").lower().startswith("fr"):
        t = re.sub(r"\bBEA\b", "Banque Extérieure d'Algérie", t)
        t = t.replace(" ?", "?").replace(" !", "!")
    else:
        t = re.sub(r"\bBEA\b", "B E A", t)
    return t


def _split_human_phrases(text: str) -> list[tuple[str, float]]:
    """
    Split text into spoken phrases paired with natural human pause durations (seconds):
    - comma / semicolon / colon clauses: ~0.22s breath pause
    - sentence endings (., ?, !): ~0.38s pause
    """
    import re

    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []

    raw_sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    phrases: list[tuple[str, float]] = []
    for sent in raw_sentences:
        sent = sent.strip()
        if not sent:
            continue
        clauses = re.split(r"(?<=[,;:])\s+", sent)
        merged_clauses: list[str] = []
        buf = ""
        for cl in clauses:
            if not cl:
                continue
            # Avoid splitting very short lead words like "Bonjour," awkwardly unless standalone
            if buf and len(buf) < 10:
                buf = f"{buf} {cl}"
            elif buf:
                merged_clauses.append(buf)
                buf = cl
            else:
                buf = cl
        if buf:
            merged_clauses.append(buf)

        for idx, cl in enumerate(merged_clauses):
            is_last = idx == len(merged_clauses) - 1
            pause_sec = 0.26 if is_last else 0.14
            phrases.append((cl.strip(), pause_sec))
    return phrases


def _apply_fade_and_trim(samples: np.ndarray, sr: int, fade_ms: float = 14.0) -> np.ndarray:
    """Trim hard digital edges and apply smooth cosine fades to eliminate clicks."""
    arr = np.asarray(samples, dtype=np.float32).flatten()
    if arr.size == 0:
        return arr
    # Soft trim leading/trailing near-zero tails so our explicit breath pauses control cadence
    thresh = 0.004
    nz = np.where(np.abs(arr) > thresh)[0]
    if nz.size > 0:
        pad = int(sr * 0.03)
        start = max(0, int(nz[0]) - pad)
        end = min(arr.size, int(nz[-1]) + pad)
        arr = arr[start:end]

    fade_len = min(arr.size // 4, int(sr * (fade_ms / 1000.0)))
    if fade_len > 1:
        ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade_len, dtype=np.float32)))
        arr = arr.copy()
        arr[:fade_len] *= ramp
        arr[-fade_len:] *= ramp[::-1]
    return arr


def synthesize_audio(
    text: str,
    voice: str = "af_heart",
    lang: str = "en-us",
    speed: float | None = None,
) -> tuple[np.ndarray, int]:
    """
    Synthesize natural, humanized speech via Kokoro-ONNX with calm pacing,
    soft lead-in/tail padding, and natural inter-clause breath pauses.
    """
    kokoro = _get_kokoro()
    if kokoro is None:
        raise RuntimeError(audio_status())

    is_fr = (lang or "").lower().startswith("fr")
    chosen_speed = speed if speed is not None else (0.96 if is_fr else 0.98)
    spoken = _normalize_spoken_text(text, lang)
    phrases = _split_human_phrases(spoken)
    if not phrases:
        return np.zeros(0, dtype=np.float32), 24000

    voice_arg = resolve_kokoro_voice(kokoro, voice)
    sr = 24000
    parts: list[np.ndarray] = [np.zeros(int(sr * 0.10), dtype=np.float32)]

    for p_idx, (phrase_text, pause_sec) in enumerate(phrases):
        for chunk in chunk_tts_text(phrase_text):
            raw_samples, sr = kokoro.create(chunk, voice=voice_arg, speed=chosen_speed, lang=lang)
            clean = _apply_fade_and_trim(raw_samples, sr)
            if clean.size > 0:
                parts.append(clean)
        gap_sec = 0.16 if p_idx == len(phrases) - 1 else pause_sec
        parts.append(np.zeros(int(sr * gap_sec), dtype=np.float32))

    audio = np.concatenate(parts)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 0.0:
        audio = audio * min(0.90 / peak, 1.05)
    return audio.astype(np.float32), sr


def synthesize_wav_bytes(
    text: str,
    voice: str = "af_heart",
    lang: str = "en-us",
    speed: float | None = None,
) -> bytes:
    """Generate in-memory PCM16 WAV bytes suitable for HTTP streaming or saving."""
    samples, sr = synthesize_audio(text, voice=voice, lang=lang, speed=speed)
    pcm16 = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def synthesize_mp3_file(
    text: str,
    output_path: str | Path,
    voice: str | None = None,
    lang: str = "en-us",
    speed: float | None = None,
) -> str:
    """Synthesize speech via Kokoro-ONNX and write directly to an `.mp3` file."""
    import soundfile as sf

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    chosen_voice = voice or ("ff_siwis" if lang.startswith("fr") else os.getenv("KOKORO_VOICE", "af_heart"))
    samples, sr = synthesize_audio(text, voice=chosen_voice, lang=lang, speed=speed)
    sf.write(str(out), samples, sr, format="MP3")
    return str(out)


def play_audio_file(audio_path: str | Path) -> None:
    """Play a pre-synthesized `.mp3` / `.wav` file instantaneously without TTS synthesis lag."""
    import sounddevice as sd
    import soundfile as sf

    samples, sr = sf.read(str(audio_path), dtype="float32")
    if samples.size > 0:
        sd.play(samples, samplerate=sr)
        sd.wait()


def speak(
    text: str,
    voice: str | None = None,
    lang: str = "en-us",
    speed: float | None = None,
) -> None:
    """Speak text locally through sounddevice using Kokoro-ONNX (supports voice blending & EN/FR)."""
    if not (text or "").strip():
        return
    import sounddevice as sd

    chosen_voice = voice or os.getenv("KOKORO_VOICE", "af_heart")
    samples, sr = synthesize_audio(text, voice=chosen_voice, lang=lang, speed=speed)
    if samples.size > 0:
        sd.play(samples, samplerate=sr)
        sd.wait()


DEFAULT_FRENCH_WHISPER_PROMPT = (
    "Banque Extérieure d'Algérie, BEA, Alger Centre, Didouche Mourad, Oran, Blida, "
    "El Djazair Tech Solutions, carte d'identité, née le, émise le, appartement numéro, "
    "rue, résidence, ingénieur logiciel senior, attestation de travail, domiciliation de salaire, DZD."
)


def _prepare_stt_audio(audio_16k: np.ndarray) -> np.ndarray:
    """Remove DC offset and normalize quiet phone mic speech without amplifying silence."""
    arr = np.asarray(audio_16k, dtype=np.float32).flatten()
    if arr.size == 0:
        return arr
    arr = arr - float(np.mean(arr))
    peak = float(np.max(np.abs(arr)))
    if 0.003 <= peak < 0.55:
        gain = min(0.78 / peak, 15.0)
        arr = np.clip(arr * gain, -1.0, 1.0)
    return arr.astype(np.float32)


def _encode_wav_16k_bytes(audio_16k: np.ndarray) -> bytes:
    """Encode 16kHz mono float32 samples as PCM16 WAV bytes."""
    pcm16 = np.clip(audio_16k * 32767.0, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def _transcribe_with_gemini_audio(
    audio_16k: np.ndarray,
    language: str | None = "fr",
    context_hint: str | None = None,
) -> dict | None:
    """Transcribe speech using OpenRouter Gemini 2.5 Flash native audio for superior FR/AR/DZ accuracy."""
    import base64
    from pipeline.config_loader import get_openrouter_client, parse_json_response

    client = get_openrouter_client()
    if client is None:
        return None

    wav_b64 = base64.b64encode(_encode_wav_16k_bytes(audio_16k)).decode("ascii")
    stt_model = os.getenv("OPENROUTER_STT_MODEL", "google/gemini-2.5-flash")
    lang_code = (language or "").strip().lower()
    if lang_code and lang_code != "auto":
        lang_instruction = f"Langue attendue de l'utilisateur : '{lang_code}' (gère naturellement les noms propres ou expressions algériennes/françaises/arabes)."
    else:
        lang_instruction = "Détecte automatiquement la langue principale parlée (français, arabe/darja ou anglais)."

    topic_line = f"Contexte de la question posée : {context_hint.strip()}\n" if (context_hint or "").strip() else ""
    prompt = (
        "Tu es un moteur de transcription vocale (ASR) de précision pour un entretien bancaire KYC en Algérie (BEA).\n"
        f"{lang_instruction}\n"
        f"{topic_line}"
        "Règles strictes :\n"
        "1) Transcris MOT POUR MOT exactement ce que la personne dit dans l'audio (y compris si une date, un nom ou une adresse diffère ou est incomplète : ne corrige JAMAIS les faits).\n"
        "2) Orthographie fidèlement les noms algériens et termes bancaires entendus (ex. Alger Centre, Didouche Mourad, El Djazair, BEA).\n"
        "3) S'il n'y a aucune parole intelligible, retourne une chaîne vide.\n"
        "Réponds uniquement en JSON valide : {\"language\": \"fr\", \"text\": \"...\"}"
    )

    resp = client.chat.completions.create(
        model=stt_model,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "input_audio", "input_audio": {"data": wav_b64, "format": "wav"}},
                ],
            }
        ],
        temperature=0.0,
        max_tokens=300,
    )
    raw_content = (resp.choices[0].message.content or "").strip()
    parsed = parse_json_response(raw_content, default={})
    if isinstance(parsed, dict) and "text" in parsed:
        heard = str(parsed.get("text") or "").strip()
        det_lang = str(parsed.get("language") or (lang_code if lang_code and lang_code != "auto" else "fr")).strip().lower()[:5]
    else:
        heard = raw_content.strip('"').strip()
        det_lang = lang_code if lang_code and lang_code != "auto" else "fr"

    return {
        "text": heard,
        "language": det_lang or "fr",
        "language_probability": 0.99 if heard else 0.0,
        "duration_sec": round(len(audio_16k) / 16000.0, 2),
        "engine_used": stt_model,
    }


def _transcribe_with_whisper(
    audio_16k: np.ndarray,
    language: str | None = "fr",
    initial_prompt: str | None = None,
    model_name: str | None = None,
) -> dict:
    """Transcribe normalized 16kHz audio using local Faster-Whisper."""
    chosen_model = (model_name or os.getenv("WHISPER_MODEL", "small")).strip() or "small"
    model = _get_whisper(chosen_model)
    if model is None:
        raise RuntimeError(audio_status())

    lang_arg = None if (language in (None, "", "auto")) else language
    prompt = initial_prompt
    if prompt is None and (lang_arg is None or str(lang_arg).startswith("fr")):
        prompt = DEFAULT_FRENCH_WHISPER_PROMPT

    segments, info = model.transcribe(
        audio_16k,
        language=lang_arg,
        beam_size=5,
        best_of=5,
        condition_on_previous_text=False,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 600, "speech_pad_ms": 250},
        initial_prompt=prompt,
    )
    text = " ".join(seg.text for seg in segments).strip()
    return {
        "text": text,
        "language": getattr(info, "language", lang_arg or "unknown"),
        "language_probability": round(float(getattr(info, "language_probability", 0.0)), 3),
        "duration_sec": round(len(audio_16k) / 16000.0, 2),
        "engine_used": f"faster-whisper-{chosen_model}",
    }


def transcribe_audio_array(
    audio_16k: np.ndarray,
    language: str | None = "fr",
    initial_prompt: str | None = None,
    engine: str = "auto",
    context: str | None = None,
) -> dict:
    """Transcribe a 16kHz float32 mono numpy array via Gemini Audio (default) or Faster-Whisper."""
    arr = _prepare_stt_audio(audio_16k)
    duration_sec = round(len(arr) / 16000.0, 2)
    if arr.size == 0 or float(np.max(np.abs(arr))) < 0.0015:
        return {
            "text": "",
            "language": language or "fr",
            "language_probability": 0.0,
            "duration_sec": duration_sec,
            "engine_used": "silence_skip",
        }

    eng = (engine or os.getenv("STT_ENGINE", "auto")).strip().lower()
    if eng in ("auto", "gemini", "openrouter"):
        try:
            res = _transcribe_with_gemini_audio(arr, language=language, context_hint=context or initial_prompt)
            if res is not None:
                return res
        except Exception as exc:
            print(f"[STT] Gemini audio fallback to local Whisper ({exc})", flush=True)

    whisper_size = None
    if eng in ("whisper-base", "base"):
        whisper_size = "base"
    elif eng in ("whisper-small", "small"):
        whisper_size = "small"
    elif eng in ("whisper-medium", "medium"):
        whisper_size = "medium"

    return _transcribe_with_whisper(
        arr,
        language=language,
        initial_prompt=initial_prompt or (f"{DEFAULT_FRENCH_WHISPER_PROMPT} {context}" if context else None),
        model_name=whisper_size,
    )


def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "mic.wav",
    language: str | None = "fr",
    initial_prompt: str | None = None,
    engine: str = "auto",
    context: str | None = None,
) -> dict:
    """Decode uploaded `.wav`, `.mp3`, `.m4a`, or `.webm` audio bytes to 16kHz and transcribe."""
    from faster_whisper.audio import decode_audio

    suffix = Path(filename).suffix or ".wav"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name
        audio_16k = decode_audio(tmp_path, sampling_rate=16000)
        return transcribe_audio_array(
            audio_16k,
            language=language,
            initial_prompt=initial_prompt,
            engine=engine,
            context=context,
        )
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def listen(timeout: int = 45, language: str = "fr") -> str:
    """Record one microphone utterance using energy VAD and transcribe via Faster-Whisper."""
    if _get_whisper() is not None:
        import queue
        import time
        import sounddevice as sd

        sample_rate = 16000
        q: queue.Queue[np.ndarray] = queue.Queue()
        recording = True

        def _cb(indata, _frames, _t, _status):
            if recording:
                q.put(indata.copy())

        buf = []
        silence_start = None
        has_spoken = False
        start_t = time.time()
        print(f"[STT/{language}] Listening... (parlez maintenant / speak now)", flush=True)
        with sd.InputStream(samplerate=sample_rate, channels=1, dtype="float32", callback=_cb):
            while True:
                try:
                    chunk = q.get(timeout=0.1)
                except queue.Empty:
                    if time.time() - start_t > timeout:
                        break
                    continue
                buf.append(chunk)
                energy = float(np.sqrt(np.mean(chunk ** 2)))
                if energy > 0.015:
                    has_spoken = True
                    silence_start = None
                elif has_spoken:
                    if silence_start is None:
                        silence_start = time.time()
                    elif time.time() - silence_start > 2.4:
                        break
                if time.time() - start_t > timeout:
                    break
        recording = False
        if not buf or not has_spoken:
            return ""
        audio_16k = np.concatenate(buf, axis=0).flatten()
        return transcribe_audio_array(audio_16k, language=language)["text"]

    stt = _load_stt_module()
    if not stt:
        raise RuntimeError(audio_status())
    return asyncio.run(stt.listen_once(timeout=timeout))
