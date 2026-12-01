/*
 * Native-rate PCM16 WAV microphone recorder (iOS Safari + Android + Desktop safe).
 * Sends un-aliased native hardware rate audio so server FFmpeg resamples cleanly to 16kHz.
 */

export function encodeWavNative(floatChunks: Float32Array[], inputRate: number): Blob {
  let total = 0;
  for (const c of floatChunks) total += c.length;
  const merged = new Float32Array(total);
  let off = 0;
  for (const c of floatChunks) {
    merged.set(c, off);
    off += c.length;
  }

  const sr = Math.max(8000, Math.round(inputRate || 48000));
  const outLen = Math.max(1, merged.length);
  const buf = new ArrayBuffer(44 + outLen * 2);
  const dv = new DataView(buf);
  const writeStr = (pos: number, s: string) => {
    for (let i = 0; i < s.length; i++) dv.setUint8(pos + i, s.charCodeAt(i));
  };

  writeStr(0, "RIFF");
  dv.setUint32(4, 36 + outLen * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  dv.setUint32(16, 16, true);
  dv.setUint16(20, 1, true);
  dv.setUint16(22, 1, true);
  dv.setUint32(24, sr, true);
  dv.setUint32(28, sr * 2, true);
  dv.setUint16(32, 2, true);
  dv.setUint16(34, 16, true);
  writeStr(36, "data");
  dv.setUint32(40, outLen * 2, true);

  let idx = 44;
  for (let i = 0; i < merged.length; i++, idx += 2) {
    const clamped = Math.max(-1, Math.min(1, merged[i]));
    dv.setInt16(idx, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

export class MobileVoiceRecorder {
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private proc: ScriptProcessorNode | null = null;
  private chunks: Float32Array[] = [];

  async start(): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    this.ctx = new AudioCtx();
    if (this.ctx.state === "suspended") {
      await this.ctx.resume();
    }
    const src = this.ctx.createMediaStreamSource(this.stream);
    this.proc = this.ctx.createScriptProcessor(4096, 1, 1);
    const zeroGain = this.ctx.createGain();
    zeroGain.gain.value = 0;
    this.chunks = [];
    this.proc.onaudioprocess = (e) => {
      this.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    };
    src.connect(this.proc);
    this.proc.connect(zeroGain);
    zeroGain.connect(this.ctx.destination);
  }

  async stopWav(): Promise<Blob> {
    const rate = this.ctx?.sampleRate ?? 48000;
    try {
      this.proc?.disconnect();
    } catch {
      // ignore
    }
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    if (this.ctx) {
      await this.ctx.close().catch(() => {});
      this.ctx = null;
    }
    const wav = encodeWavNative(this.chunks, rate);
    this.chunks = [];
    return wav;
  }
}
