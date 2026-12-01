"""
tts.py — Simple TTS with Kokoro-ONNX

Synthesizes the entire utterance at once to ensure high-quality,
natural-sounding intonation (similar to the p1 project).
"""
import os
import threading
import asyncio
import numpy as np
import sounddevice as sd
from kokoro_onnx import Kokoro

MODEL_PATH  = os.path.abspath(os.path.join(os.path.dirname(__file__), "kokoro-v1.0.onnx"))
VOICES_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "voices-v1.0.bin"))
VOICE       = "af_heart"   # American female — warm, professional
SAMPLE_RATE = 24000        # Kokoro output rate

_kokoro = None
_lock   = threading.Lock()

def _init_kokoro():
    global _kokoro
    if _kokoro is None:
        with _lock:
            if _kokoro is None:             # double-checked locking
                print(f"[tts] Loading Kokoro model from {MODEL_PATH}...")
                _kokoro = Kokoro(MODEL_PATH, VOICES_PATH)
                print("[tts] Model loaded.")

def preload():
    """Call once at startup to load the model into memory."""
    _init_kokoro()


def _speak_pipeline(text: str, voice: str):
    """
    Synthesize entire utterance at once, then play it using sounddevice.
    This matches the simple, high-quality behavior from the p1 project.
    """
    if not text.strip():
        return
        
    try:
        samples, sample_rate = _kokoro.create(
            text,
            voice=voice,
            speed=1.0,
            lang="en-us"
        )
        sd.play(samples, samplerate=sample_rate)
        sd.wait()
    except Exception as e:
        print(f"[tts] Synthesis Error: {e}")


# ── Public async API ─────────────────────────────────────────────────────────

async def speak(text: str, voice: str = VOICE) -> None:
    """Speak text with fully gapless sentence streaming."""
    _init_kokoro()
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _speak_pipeline, text, voice)

async def speak_with_callback(text: str, on_done, voice: str = VOICE) -> None:
    """Speak and then call on_done()."""
    await speak(text, voice)
    on_done()
