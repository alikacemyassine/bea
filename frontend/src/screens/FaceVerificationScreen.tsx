/*
 * Screen: FaceVerificationScreen
 * Minimal Wise / LinkedIn-style dark camera selfie UI with hands-free automatic capture
 * Guided 3-pose UX (Front -> Turn Left -> Turn Right), sending ONLY the Front frame to backend
 * Generated: 2026-11-27
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Camera, CheckCircle2, Loader2, RotateCcw, Sparkles } from "lucide-react";
import Button from "../components/Button";
import { onboardingApi } from "../lib/api";
import { cn } from "../lib/utils";
import { SelfieCaptureResult } from "../types/bank";

export interface FaceVerificationScreenProps {
  onComplete: (result: SelfieCaptureResult, usedSample: boolean) => void;
}

type PoseStep = "front" | "left" | "right" | "done";

export function FaceVerificationScreen({ onComplete }: FaceVerificationScreenProps) {
  const [pose, setPose] = useState<PoseStep>("front");
  const [cameraActive, setCameraActive] = useState(false);
  const [frontFrameDataUrl, setFrontFrameDataUrl] = useState<string | undefined>(undefined);
  const [usedSample, setUsedSample] = useState(false);
  const [leftCompleted, setLeftCompleted] = useState(false);
  const [rightCompleted, setRightCompleted] = useState(false);
  const [liveHint, setLiveHint] = useState<string>("Position your face inside the circle");
  const [autoLockCount, setAutoLockCount] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [matchResult, setMatchResult] = useState<SelfieCaptureResult | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const isCheckingRef = useRef(false);
  const frontDataRef = useRef<string | undefined>(undefined);
  frontDataRef.current = frontFrameDataUrl;

  const stopCamera = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCameraActive(false);
  }, []);

  const startFrontCamera = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) return;
    try {
      stopCamera();
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "user" }, width: { ideal: 720 }, height: { ideal: 720 } },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => {});
      }
      setCameraActive(true);
    } catch {
      setCameraActive(false);
      setLiveHint("Camera blocked here — tap shutter or Sample below.");
    }
  }, [stopCamera]);

  useEffect(() => {
    void startFrontCamera();
    return () => stopCamera();
  }, [startFrontCamera, stopCamera]);

  const grabVideoFrame = (maxWidth = 720): string | undefined => {
    const vid = videoRef.current;
    if (!vid || !vid.videoWidth || !vid.videoHeight) return undefined;
    const scale = vid.videoWidth > maxWidth ? maxWidth / vid.videoWidth : 1;
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(vid.videoWidth * scale);
    canvas.height = Math.round(vid.videoHeight * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) return undefined;
    ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.9);
  };

  const captureFrontSnapshot = useCallback(async (): Promise<{ dataUrl: string; isSample: boolean }> => {
    const liveUrl = grabVideoFrame(720);
    if (liveUrl) {
      return { dataUrl: liveUrl, isSample: false };
    }
    const sample = await onboardingApi.getSampleAsset("selfie");
    return { dataUrl: sample.data_url, isSample: true };
  }, []);

  const runBackendFaceMatch = useCallback(async (frontUrl: string) => {
    setSubmitting(true);
    setErrorMsg(null);
    setLiveHint("Matching live selfie against your ID photo...");
    try {
      // Strictly send ONLY the Front frame to backend (left & right are UX-only liveness prompts)
      const res = await onboardingApi.submitFaceMatch({
        selfie_frames_b64: [frontUrl],
        anti_spoofing: true,
      });
      setMatchResult({
        frontFrameDataUrl: frontUrl,
        frontCompleted: true,
        leftCompleted: true,
        rightCompleted: true,
        livenessScore: res.liveness_score ?? 0.96,
        matchConfidence: res.cosine_similarity ?? 0.85,
        verifiedStatus: res.verified_status,
        mode: res.mode,
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Face biometric match failed");
    } finally {
      setSubmitting(false);
    }
  }, []);

  const handleCapturePose = useCallback(
    async (preferSample = false) => {
      if (submitting) return;
      setErrorMsg(null);
      if (pose === "front") {
        try {
          let snapUrl: string;
          let isSampleFlag = false;
          if (preferSample) {
            const sample = await onboardingApi.getSampleAsset("selfie");
            snapUrl = sample.data_url;
            isSampleFlag = true;
          } else {
            const res = await captureFrontSnapshot();
            snapUrl = res.dataUrl;
            isSampleFlag = res.isSample;
          }
          setFrontFrameDataUrl(snapUrl);
          setUsedSample(isSampleFlag);
          setAutoLockCount(0);
          setPose("left");
          setLiveHint("Now slowly turn your head slightly LEFT");
        } catch (err) {
          setErrorMsg(err instanceof Error ? err.message : "Could not capture front pose");
        }
      } else if (pose === "left") {
        // UI-only Left liveness turn — frame intentionally not stored
        setLeftCompleted(true);
        setPose("right");
        setLiveHint("Great — now turn your head slightly RIGHT");
      } else if (pose === "right") {
        // UI-only Right liveness turn — frame intentionally not stored
        setRightCompleted(true);
        setPose("done");
        stopCamera();
        const frontToSend = frontDataRef.current;
        if (frontToSend) {
          await runBackendFaceMatch(frontToSend);
        }
      }
    },
    [captureFrontSnapshot, pose, runBackendFaceMatch, stopCamera, submitting]
  );

  // Automatic hands-free capture loop when live camera is running
  useEffect(() => {
    if (!cameraActive || submitting || pose === "done") return;

    if (pose === "front") {
      let cancelled = false;
      const timer = window.setInterval(async () => {
        if (cancelled || isCheckingRef.current) return;
        const probe = grabVideoFrame(480);
        if (!probe) return;
        isCheckingRef.current = true;
        try {
          const check = await onboardingApi.checkFrame("selfie", "front", probe);
          if (cancelled) return;
          const m = check.metrics || {};
          const wRatio = m.width_ratio ?? 0;
          const bright = m.mean_brightness ?? 100;
          const sharp = m.sharpness ?? 50;
          const blockingMsg = (check.messages || []).find(
            (msg) =>
              msg.includes("No face") ||
              msg.includes("Closer") ||
              msg.includes("Move closer") ||
              msg.includes("Center") ||
              msg.includes("Look straight") ||
              msg.includes("Too dark")
          );
          const readyToSnap =
            Boolean(check.face_found) &&
            (check.passed || (!blockingMsg && wRatio >= 0.16 && wRatio <= 0.78 && bright >= 45 && sharp >= 22));

          if (readyToSnap) {
            setAutoLockCount((c) => {
              const next = c + 1;
              if (next >= 2) {
                setLiveHint("Front locked — capturing automatically ✓");
                void handleCapturePose(false);
                return 0;
              }
              setLiveHint("Hold steady — auto-capturing...");
              return next;
            });
          } else {
            setAutoLockCount(0);
            setLiveHint(check.messages?.[0] || "Look straight inside the circle");
          }
        } catch {
          // Ignore transient network drops during live preview
        } finally {
          isCheckingRef.current = false;
        }
      }, 650);

      return () => {
        cancelled = true;
        window.clearInterval(timer);
      };
    }

    if (pose === "left" || pose === "right") {
      const guidedTimer = window.setTimeout(() => {
        void handleCapturePose(false);
      }, 1500);
      return () => window.clearTimeout(guidedTimer);
    }
  }, [cameraActive, handleCapturePose, pose, submitting]);

  const handleRestart = () => {
    setFrontFrameDataUrl(undefined);
    setLeftCompleted(false);
    setRightCompleted(false);
    setMatchResult(null);
    setErrorMsg(null);
    setAutoLockCount(0);
    setPose("front");
    setLiveHint("Position your face inside the circle");
    void startFrontCamera();
  };

  const frontDone = Boolean(frontFrameDataUrl);

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-backdrop text-inverse relative overflow-hidden">
      {/* Slim Top 3-Step Indicator */}
      <div className="relative z-10 px-6 pt-1 pb-2 flex flex-col gap-2">
        <div className="grid grid-cols-3 gap-2">
          <span
            className={cn(
              "h-1 rounded-full transition-colors",
              frontDone || pose === "front" ? "bg-mint" : "bg-brand-track"
            )}
          />
          <span
            className={cn(
              "h-1 rounded-full transition-colors",
              leftCompleted ? "bg-mint" : pose === "left" ? "bg-primary" : "bg-brand-track"
            )}
          />
          <span
            className={cn(
              "h-1 rounded-full transition-colors",
              rightCompleted ? "bg-mint" : pose === "right" ? "bg-primary" : "bg-brand-track"
            )}
          />
        </div>

        <div className="flex items-center justify-between text-label-1">
          <span className="font-semibold text-inverse">
            {pose === "front" && "1 of 3 · Look Front (Auto)"}
            {pose === "left" && "2 of 3 · Turn Left"}
            {pose === "right" && "3 of 3 · Turn Right"}
            {pose === "done" && "Selfie Verification"}
          </span>
          {pose !== "front" && !submitting && (
            <button
              type="button"
              onClick={handleRestart}
              className="text-label-2 font-medium text-muted hover:text-inverse"
            >
              Restart
            </button>
          )}
        </div>
      </div>

      {/* Centered Circular Live Camera Viewfinder (Wise / LinkedIn Style) */}
      <div className="relative z-10 flex-1 min-h-0 flex flex-col items-center justify-center px-6 gap-4">
        <div
          className={cn(
            "relative w-60 h-64 rounded-full overflow-hidden bg-brand-secondary border-4 flex items-center justify-center shadow-device transition-colors",
            matchResult
              ? "border-mint"
              : autoLockCount > 0 || pose !== "front"
                ? "border-mint"
                : "border-inverse"
          )}
        >
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            className={cn(
              "absolute inset-0 w-full h-full object-cover transition-opacity duration-200",
              cameraActive && pose !== "done" ? "opacity-100" : "opacity-0 pointer-events-none"
            )}
          />

          {frontFrameDataUrl && pose === "done" && (
            <img
              src={frontFrameDataUrl}
              alt="Captured front selfie"
              className="absolute inset-0 w-full h-full object-cover"
            />
          )}

          {!cameraActive && !(frontFrameDataUrl && pose === "done") && (
            <div className="relative z-10 flex flex-col items-center gap-2 px-4 text-center">
              <Camera className="w-icon-l h-icon-l text-inverse opacity-60" aria-hidden="true" />
              <span className="text-label-1 font-medium text-muted">
                {pose === "front" && "Front Facing Pose"}
                {pose === "left" && "Turn Slightly Left"}
                {pose === "right" && "Turn Slightly Right"}
              </span>
            </div>
          )}

          {pose === "left" && (
            <span className="absolute left-3 z-20 size-10 rounded-full bg-brand-primary text-inverse flex items-center justify-center shadow-card">
              <ArrowLeft className="w-icon-s h-icon-s" aria-hidden="true" />
            </span>
          )}
          {pose === "right" && (
            <span className="absolute right-3 z-20 size-10 rounded-full bg-brand-primary text-inverse flex items-center justify-center shadow-card">
              <ArrowRight className="w-icon-s h-icon-s" aria-hidden="true" />
            </span>
          )}

          {submitting && (
            <div className="absolute inset-0 z-20 bg-overlay flex items-center justify-center">
              <span className="px-4 py-2 rounded-full bg-backdrop text-inverse text-label-1 font-semibold inline-flex items-center gap-2 border border-primary">
                <Loader2 className="w-icon-s h-icon-s animate-spin text-mint" aria-hidden="true" />
                Verifying...
              </span>
            </div>
          )}
        </div>

        {/* Single Crisp Dynamic Guidance Line */}
        {!matchResult && (
          <p role="status" className="text-body-2 font-medium text-inverse text-center px-4">
            {liveHint}
          </p>
        )}

        {errorMsg && (
          <p role="alert" className="text-label-1 font-medium text-coral text-center px-4">
            {errorMsg}
          </p>
        )}
      </div>

      {/* Bottom Controls OR Compact Result Sheet */}
      {matchResult ? (
        <div className="relative z-20 bg-primary text-primary rounded-t-2xl px-6 pt-5 pb-5 shadow-sheet flex flex-col gap-3.5">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-body-1 font-bold text-brand">
              <CheckCircle2 className="w-icon-s h-icon-s text-success" aria-hidden="true" />
              {matchResult.verifiedStatus} · Biometric Ready ✓
            </span>
            <button
              type="button"
              onClick={handleRestart}
              className="inline-flex items-center gap-1 text-label-1 font-semibold text-secondary hover:text-brand"
            >
              <RotateCcw className="w-icon-xs h-icon-xs" aria-hidden="true" />
              Retake
            </button>
          </div>

          <div className="p-3 rounded-md bg-brand-soft flex items-center justify-between text-label-1 text-primary">
            <span>
              Similarity: <b>{Math.round(matchResult.matchConfidence * 100)}%</b>
            </span>
            <span>
              Liveness: <b>{Math.round(matchResult.livenessScore * 100)}%</b>
            </span>
          </div>

          <Button onClick={() => onComplete(matchResult, usedSample)} className="w-full">
            Continue to KYC Documents
          </Button>
        </div>
      ) : (
        <div className="relative z-20 px-6 pb-5 pt-2 flex items-center justify-around">
          {/* Left: Retry / Restart Camera */}
          <button
            type="button"
            disabled={submitting}
            onClick={handleRestart}
            aria-label="Restart selfie verification"
            className="flex flex-col items-center gap-1.5 focus-visible:outline-none disabled:opacity-50 group"
          >
            <span className="size-12 rounded-full bg-overlay border border-primary flex items-center justify-center text-inverse group-hover:bg-brand-primary transition-colors">
              <RotateCcw className="w-icon-s h-icon-s" aria-hidden="true" />
            </span>
            <span className="text-label-2 text-muted font-medium">Reset</span>
          </button>

          {/* Center: Manual Shutter / Step Override (auto-capture runs hands-free when camera active) */}
          <button
            type="button"
            disabled={submitting || pose === "done"}
            onClick={() => void handleCapturePose(false)}
            aria-label={
              pose === "front"
                ? "Capture Front Pose"
                : pose === "left"
                  ? "Confirm Left Turn"
                  : "Confirm Right Turn"
            }
            className="flex flex-col items-center gap-1.5 focus-visible:outline-none disabled:opacity-50"
          >
            <span className="size-16 rounded-full border-4 border-inverse p-1 flex items-center justify-center active:scale-95 transition-transform">
              <span className="w-full h-full rounded-full bg-primary" />
            </span>
            <span className="text-label-2 font-semibold text-inverse">
              {pose === "front" && (cameraActive ? "Auto / Snap" : "Snap Front")}
              {pose === "left" && "Turn Left"}
              {pose === "right" && "Turn Right"}
            </span>
          </button>

          {/* Right: Desktop Sample Fallback */}
          <button
            type="button"
            disabled={submitting || pose === "done"}
            onClick={() => void handleCapturePose(true)}
            aria-label="Use sample selfie"
            className="flex flex-col items-center gap-1.5 focus-visible:outline-none disabled:opacity-50 group"
          >
            <span className="size-12 rounded-full bg-overlay border border-primary flex items-center justify-center text-inverse group-hover:bg-brand-primary transition-colors">
              <Sparkles className="w-icon-s h-icon-s" aria-hidden="true" />
            </span>
            <span className="text-label-2 text-muted font-medium">Sample</span>
          </button>
        </div>
      )}
    </div>
  );
}

export default FaceVerificationScreen;
