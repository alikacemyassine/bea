"""
stt.py — Phase 5
Local STT client using faster-whisper and sounddevice.
Captures one candidate utterance by detecting silence (VAD).
"""
import asyncio
import queue
import time
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

# Global model to avoid reloading
_whisper_model = None

def _init_whisper():
    global _whisper_model
    if _whisper_model is None:
        print("[STT] Loading faster-whisper model...")
        _whisper_model = WhisperModel("base", device="cpu", compute_type="int8")
        print("[STT] Model loaded.")

def preload():
    """Call once at startup to download and load the model into memory."""
    _init_whisper()

class _SingleUtteranceSTT:
    def __init__(self, sample_rate=16000, silence_threshold=0.015, min_silence_duration=3.0, max_duration=60):
        self.sample_rate = sample_rate
        self.silence_threshold = silence_threshold
        self.min_silence_duration = min_silence_duration
        self.max_duration = max_duration
        self.q = queue.Queue()
        self.is_recording = False
        
    def _audio_callback(self, indata, frames, time_info, status):
        """Called by sounddevice for each audio block."""
        if self.is_recording:
            self.q.put(indata.copy())

    def listen(self) -> str:
        _init_whisper()
        
        print("[STT] Listening... (speak now)")
        self.is_recording = True
        self.q.queue.clear()
        
        audio_buffer = []
        silence_start = None
        has_spoken = False
        start_time = time.time()
        
        with sd.InputStream(samplerate=self.sample_rate, channels=1, dtype='float32', callback=self._audio_callback):
            while True:
                try:
                    chunk = self.q.get(timeout=0.1)
                except queue.Empty:
                    # Timeout reading from queue, check overall timeout
                    if time.time() - start_time > self.max_duration:
                        break
                    continue
                
                audio_buffer.append(chunk)
                
                # Energy calculation
                energy = np.sqrt(np.mean(chunk**2))
                
                if energy > self.silence_threshold:
                    # Speech detected
                    has_spoken = True
                    silence_start = None
                else:
                    # Silence detected
                    if has_spoken:
                        if silence_start is None:
                            silence_start = time.time()
                        elif time.time() - silence_start > self.min_silence_duration:
                            # Candidate stopped speaking
                            print("[STT] Silence detected. Stopping recording.")
                            break
                            
                # Hard timeout
                if time.time() - start_time > self.max_duration:
                    print("[STT] Max duration reached.")
                    break

        self.is_recording = False
        
        if not audio_buffer or not has_spoken:
            return ""
            
        # Concatenate and transcribe
        full_audio = np.concatenate(audio_buffer, axis=0).flatten()
        segments, _ = _whisper_model.transcribe(full_audio, beam_size=1, language="en")
        
        transcript = " ".join([seg.text for seg in segments]).strip()
        return transcript

async def listen_once(timeout: int = 60) -> str:
    """
    Async wrapper: run the blocking STT listener in a thread pool.
    Returns the candidate's spoken response as text.
    """
    stt = _SingleUtteranceSTT(max_duration=timeout)
    loop = asyncio.get_running_loop()
    text = await loop.run_in_executor(None, stt.listen)
    return text
