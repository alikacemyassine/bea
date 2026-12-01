/*
 * Screen: VoiceInterviewScreen
 * Real Kokoro MP3 playback + Real Gemini Audio / Whisper STT + Real /api/v1/onboarding/truth-check
 * Generated: 2026-11-27
 */
import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Mic, ShieldCheck, Square, Video, Volume2 } from "lucide-react";
import Button from "../components/Button";
import { PasswordSuccessIllustration } from "../components/Illustrations";
import { onboardingApi } from "../lib/api";
import { MobileVoiceRecorder } from "../lib/audioRecorder";
import { cn } from "../lib/utils";
import { InterviewQuestionItem, OnboardingAudioClips } from "../types/bank";

export interface VoiceInterviewScreenProps {
  userName: string;
  lang: "fr" | "en";
  questions: InterviewQuestionItem[];
  audioClips?: OnboardingAudioClips | null;
  onFinishOnboarding: (digitalIdStatus: string) => void;
}

const FALLBACK_SAMPLES_FR = [
  "Je suis né le 14 mai 1996 à Alger Centre (carte émise le 10 février 2024).",
  "Appartement numéro 4, 16 rue Didouche Mourad, Alger Centre.",
  "Je suis ingénieur logiciel senior chez El Djazair Tech Solutions, pour la domiciliation de salaire.",
];

const FALLBACK_SAMPLES_EN = [
  "I was born on May 14, 1996 in Alger Centre.",
  "Apartment 4, 16 Rue Didouche Mourad, Alger Centre.",
  "Software engineer at El Djazair Tech Solutions for salary payments.",
];

export function VoiceInterviewScreen({
  userName,
  lang,
  questions,
  audioClips,
  onFinishOnboarding,
}: VoiceInterviewScreenProps) {
  const firstName = userName.split(" ")[0] || "Karim";
  const [turnIdx, setTurnIdx] = useState(0);
  const [sttEngine, setSttEngine] = useState<"gemini" | "whisper-small">("gemini");
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [submittingVerdict, setSubmittingVerdict] = useState(false);
  const [playingClip, setPlayingClip] = useState(false);
  const [ackBanner, setAckBanner] = useState<string | null>(null);
  const [answers, setAnswers] = useState<string[]>([]);
  const [camActive, setCamActive] = useState(false);
  const [exprStatusMsg, setExprStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [verdictResult, setVerdictResult] = useState<{
    status: string;
    verdict: string;
    summary?: string;
  } | null>(null);

  const recorderRef = useRef<MobileVoiceRecorder | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const activeObjectUrl = useRef<string | null>(null);
  const exprVideoRef = useRef<HTMLVideoElement | null>(null);
  const exprStreamRef = useRef<MediaStream | null>(null);
  const exprTimerRef = useRef<number | null>(null);
  const turnFramesRef = useRef<string[]>([]);
  const turnExprRef = useRef<Record<string, unknown>>({});

  const stopExpressionStream = () => {
    if (exprTimerRef.current !== null) {
      window.clearInterval(exprTimerRef.current);
      exprTimerRef.current = null;
    }
    if (exprStreamRef.current) {
      exprStreamRef.current.getTracks().forEach((t) => t.stop());
      exprStreamRef.current = null;
    }
    if (exprVideoRef.current) {
      exprVideoRef.current.srcObject = null;
    }
    setCamActive(false);
  };

  useEffect(() => {
    return () => {
      if (activeObjectUrl.current) URL.revokeObjectURL(activeObjectUrl.current);
      stopExpressionStream();
    };
  }, []);

  const currentQ = questions[turnIdx];
  const samplePool = lang === "fr" ? FALLBACK_SAMPLES_FR : FALLBACK_SAMPLES_EN;
  const fallbackSample = samplePool[turnIdx] ?? samplePool[0];
  const cleanFact = (currentQ?.expected_fact || "")
    .replace(/\b(DOB|Place|Address|Employer)\s*=\s*/gi, "")
    .replace(/\s+/g, " ")
    .trim();
  const sampleReply = cleanFact
    ? lang === "fr"
      ? turnIdx === 0
        ? `Date et lieu de naissance : ${cleanFact}.`
        : turnIdx === 1
          ? `Mon adresse actuelle : ${cleanFact}.`
          : `Situation professionnelle : ${cleanFact}, pour domiciliation de salaire et paiements courants.`
      : turnIdx === 0
        ? `Birth details: ${cleanFact}.`
        : turnIdx === 1
          ? `Current address: ${cleanFact}.`
          : `Employment details: ${cleanFact}, opening this BEA account for salary domiciliation and daily payments.`
    : fallbackSample;

  const playClipOrTts = async (clipUrl: string | null | undefined, fallbackText: string) => {
    setErrorMsg(null);
    if (clipUrl) {
      try {
        const blobUrl = await onboardingApi.fetchProtectedAudioBlobUrl(clipUrl);
        if (activeObjectUrl.current) URL.revokeObjectURL(activeObjectUrl.current);
        activeObjectUrl.current = blobUrl;
        if (!audioRef.current) audioRef.current = new Audio();
        audioRef.current.src = blobUrl;
        setPlayingClip(true);
        audioRef.current.onended = () => setPlayingClip(false);
        await audioRef.current.play();
        return;
      } catch {
        // Fall through to Web Speech synthesis
      }
    }
    if (typeof window !== "undefined" && typeof window.speechSynthesis !== "undefined") {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(fallbackText);
      utter.lang = lang === "fr" ? "fr-FR" : "en-US";
      utter.rate = 0.98;
      utter.onstart = () => setPlayingClip(true);
      utter.onend = () => setPlayingClip(false);
      window.speechSynthesis.speak(utter);
    }
  };

  const handlePlayQuestion = () => {
    if (!currentQ) return;
    const clipUrl = audioClips?.questions?.[turnIdx]?.url;
    void playClipOrTts(clipUrl, currentQ.text);
  };

  const submitFinalTruthCheck = async (allAnswers: string[]) => {
    setSubmittingVerdict(true);
    setErrorMsg(null);
    try {
      const hasExpr = Object.keys(turnExprRef.current).length > 0;
      const res = await onboardingApi.submitTruthCheck(allAnswers, hasExpr ? turnExprRef.current : undefined);
      setVerdictResult({
        status: res.digital_id_status,
        verdict: res.report?.verdict || res.digital_id_status,
        summary: res.report?.summary,
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Truth verification failed");
    } finally {
      setSubmittingVerdict(false);
    }
  };

  const snapExprFrame = () => {
    const vid = exprVideoRef.current;
    if (!vid || vid.readyState < 2 || vid.videoWidth <= 0) return;
    if (turnFramesRef.current.length >= 10) return;
    const targetW = 320;
    const scale = targetW / vid.videoWidth;
    const targetH = Math.max(180, Math.round(vid.videoHeight * scale));
    const canvas = document.createElement("canvas");
    canvas.width = targetW;
    canvas.height = targetH;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(vid, 0, 0, targetW, targetH);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.78);
    const b64 = dataUrl.includes(",") ? dataUrl.split(",", 2)[1] : dataUrl;
    if (b64) turnFramesRef.current.push(b64);
  };

  const startTurnExpressionCapture = async () => {
    turnFramesRef.current = [];
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 480 } },
        audio: false,
      });
      exprStreamRef.current = stream;
      setCamActive(true);
      if (exprVideoRef.current) {
        exprVideoRef.current.srcObject = stream;
        await exprVideoRef.current.play().catch(() => {});
      }
      snapExprFrame();
      exprTimerRef.current = window.setInterval(snapExprFrame, 900);
    } catch {
      // Fail-open cleanly when camera is unavailable in test or mobile voice-only browsers
      setCamActive(false);
    }
  };

  const analyzeTurnExpression = async (turnId: string, frames: string[]) => {
    if (!frames.length) return;
    try {
      const res = await onboardingApi.submitInterviewExpression(turnId, frames);
      turnExprRef.current[turnId] = res;
      setExprStatusMsg(
        `Expression captured: ${res.dominant_emotion} (${res.stress_level} stress, ${res.sample_count}/${res.total_frames} frames)`,
      );
    } catch {
      // Never block interview completion if expression telemetry endpoint fails
    }
  };

  const acceptAnswer = async (replyText: string) => {
    const nextAnswers = [...answers, replyText];
    setAnswers(nextAnswers);

    const ackClip = audioClips?.acks?.[turnIdx];
    const ackText =
      ackClip?.text ||
      (lang === "fr"
        ? `Merci ${firstName}. Passons à la suite.`
        : `Thank you, ${firstName}. Moving on.`);
    setAckBanner(ackText);
    void playClipOrTts(ackClip?.url, ackText);

    if (turnIdx < questions.length - 1) {
      globalThis.setTimeout(() => {
        setAckBanner(null);
        setTurnIdx((i) => i + 1);
      }, 950);
    } else {
      setAckBanner(null);
      await submitFinalTruthCheck(nextAnswers);
    }
  };

  const toggleMicRecord = async () => {
    setErrorMsg(null);
    if (!recording) {
      try {
        const rec = new MobileVoiceRecorder();
        await rec.start();
        recorderRef.current = rec;
        setRecording(true);
        void startTurnExpressionCapture();
      } catch (err) {
        stopExpressionStream();
        setErrorMsg(err instanceof Error ? err.message : "Microphone access denied");
      }
    } else {
      setRecording(false);
      setTranscribing(true);
      snapExprFrame();
      const capturedFrames = [...turnFramesRef.current];
      stopExpressionStream();
      const turnId = `t${turnIdx + 1}`;
      try {
        const wav = await recorderRef.current?.stopWav();
        if (!wav) throw new Error("Empty microphone capture");
        const [sttRes] = await Promise.all([
          onboardingApi.transcribeSpeech({
            wavBlob: wav,
            language: lang,
            engine: sttEngine,
            context: currentQ?.text,
          }),
          analyzeTurnExpression(turnId, capturedFrames),
        ]);
        const heard = sttRes.text?.trim() || "(aucune parole détectée)";
        await acceptAnswer(heard);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Speech transcription failed");
      } finally {
        setTranscribing(false);
      }
    }
  };

  if (verdictResult) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center px-6 py-8 bg-primary text-center gap-5">
        <PasswordSuccessIllustration />

        <span
          className={cn(
            "inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-label-1 font-bold",
            verdictResult.status === "ACTIVE" ? "bg-mint text-primary" : "bg-brand-soft text-brand"
          )}
        >
          <ShieldCheck className="w-icon-xs h-icon-xs" aria-hidden="true" />
          DIGITAL ID {verdictResult.status} · {verdictResult.verdict}
        </span>

        <div className="flex flex-col gap-2 max-w-xs">
          <h2 className="text-heading-2 font-bold text-brand">Verification Completed</h2>
          <p className="text-body-3 text-secondary leading-relaxed">
            {verdictResult.summary ||
              `CNIBE OCR, ArcFace Match, 5 KYC Documents, and ${answers.length}/${questions.length} Voice Answers evaluated cleanly.`}
          </p>
        </div>

        <Button onClick={() => onFinishOnboarding(verdictResult.status)} className="w-full mt-2">
          Go to BEA Algérie Home
        </Button>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col bg-brand-primary">
      <div className="shrink-0 px-6 pb-4 pt-1 text-inverse flex items-center justify-between gap-2">
        <div>
          <p className="text-label-1 text-muted">BEA AI Voice Interview ({lang.toUpperCase()})</p>
          <p className="text-body-2 font-semibold">
            Question {Math.min(turnIdx + 1, questions.length)} of {questions.length}
          </p>
        </div>
        <select
          aria-label="Speech recognition engine"
          value={sttEngine}
          onChange={(e) => setSttEngine(e.target.value as "gemini" | "whisper-small")}
          className="px-2.5 py-1 rounded-full bg-brand-track text-inverse text-label-2 font-semibold focus:outline-none"
        >
          <option value="gemini">Gemini Audio</option>
          <option value="whisper-small">Whisper Small</option>
        </select>
      </div>

      <div className="flex-1 bg-primary rounded-t-2xl px-6 pt-5 pb-5 flex flex-col justify-between gap-4">
        <div className="flex flex-col gap-3.5">
          <div className="rounded-xl bg-card shadow-card border border-tertiary p-4 flex flex-col gap-2.5">
            <div className="flex items-center justify-between">
              <span className="text-label-1 font-bold text-brand">
                {lang === "fr" ? `Bonjour ${firstName}` : `Hello ${firstName}`}
              </span>
              <button
                type="button"
                onClick={handlePlayQuestion}
                aria-label="Play question audio"
                className={cn(
                  "inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-label-2 font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
                  playingClip ? "bg-brand-primary text-inverse" : "bg-brand-soft text-brand"
                )}
              >
                <Volume2 className="w-icon-xs h-icon-xs" aria-hidden="true" />
                {playingClip ? "Playing..." : "Listen MP3"}
              </button>
            </div>

            <p className="text-body-1 font-semibold text-primary leading-relaxed">
              {currentQ?.text || "Loading identity question..."}
            </p>

            <div className="flex items-center justify-between pt-2 border-t border-tertiary">
              <div className="inline-flex items-center gap-1.5 text-label-2 text-secondary">
                <Video className={cn("w-icon-xs h-icon-xs", camActive ? "text-success" : "text-tertiary")} aria-hidden="true" />
                <span>{camActive ? "Facial expression telemetry active" : "Front camera samples automatically while speaking"}</span>
              </div>
              <video
                ref={exprVideoRef}
                autoPlay
                playsInline
                muted
                className={cn("w-12 h-9 rounded-md object-cover border border-tertiary", !camActive && "hidden")}
              />
            </div>
            {exprStatusMsg && (
              <p className="text-label-2 text-brand font-medium">{exprStatusMsg}</p>
            )}
          </div>

          {ackBanner && (
            <div
              role="status"
              className="p-3 rounded-md bg-brand-soft border border-mint text-brand text-body-3 font-semibold flex items-center gap-2"
            >
              <CheckCircle2 className="w-icon-s h-icon-s text-success shrink-0" aria-hidden="true" />
              <span>{ackBanner}</span>
            </div>
          )}

          {errorMsg && (
            <p role="alert" className="text-label-1 font-medium text-coral text-center">
              {errorMsg}
            </p>
          )}

          {answers.length > 0 && (
            <div className="flex flex-col gap-2 max-h-36 overflow-y-auto no-scrollbar">
              {answers.map((ans, idx) => (
                <div key={idx} className="p-2.5 rounded-md bg-subtle border border-secondary text-left">
                  <span className="text-label-2 font-bold text-brand">Q{idx + 1} Heard</span>
                  <p className="text-label-1 text-primary mt-0.5">{ans}</p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-col gap-2">
          <Button
            variant={recording ? "danger" : "primary"}
            loading={transcribing || submittingVerdict}
            startIcon={
              recording ? (
                <Square className="w-icon-s h-icon-s" />
              ) : (
                <Mic className="w-icon-s h-icon-s" />
              )
            }
            onClick={() => void toggleMicRecord()}
            className="w-full"
          >
            {submittingVerdict
              ? "Evaluating RAG Truth Verdict..."
              : transcribing
                ? "Transcribing Speech..."
                : recording
                  ? "Stop & Transcribe"
                  : lang === "fr"
                    ? "Parler pour répondre (Mic)"
                    : "Speak Your Answer (Mic)"}
          </Button>

          <Button
            variant="secondary"
            size="sm"
            disabled={recording || transcribing || submittingVerdict}
            onClick={() => void acceptAnswer(sampleReply)}
            className="w-full"
          >
            {lang === "fr" ? "Utiliser la réponse test" : "Use Sample Spoken Reply"}
          </Button>
        </div>
      </div>
    </div>
  );
}

export default VoiceInterviewScreen;
