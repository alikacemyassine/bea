/*
 * Screen: IdCardScanScreen
 * Minimal Wise / LinkedIn-style full-bleed ID camera viewfinder (Front -> Back MRZ) with auto-capture
 * Connected to real FastAPI /api/v1/mobile-demo/check-frame & /api/v1/onboarding/id-card
 * Generated: 2026-11-27
 */
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Camera, CheckCircle2, Loader2, RotateCcw, Sparkles, Upload } from "lucide-react";
import Button from "../components/Button";
import { onboardingApi } from "../lib/api";
import { cn } from "../lib/utils";
import { IdScanResult } from "../types/bank";

export interface IdCardScanScreenProps {
  holderName: string;
  onComplete: (result: IdScanResult) => void;
}

export function IdCardScanScreen({ holderName, onComplete }: IdCardScanScreenProps) {
  const [side, setSide] = useState<"front" | "back">("front");
  const [cameraActive, setCameraActive] = useState(false);
  const [frontPreviewUrl, setFrontPreviewUrl] = useState<string | undefined>(undefined);
  const [backPreviewUrl, setBackPreviewUrl] = useState<string | undefined>(undefined);
  const [movingToBack, setMovingToBack] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [liveHint, setLiveHint] = useState("Position front of card within the frame");
  const [autoLockCount, setAutoLockCount] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [extractedResult, setExtractedResult] = useState<IdScanResult | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const isCheckingRef = useRef(false);
  const frontUrlRef = useRef<string | undefined>(undefined);
  frontUrlRef.current = frontPreviewUrl;

  const stopCamera = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCameraActive(false);
  }, []);

  const startCamera = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) return;
    try {
      stopCamera();
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } },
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
    }
  }, [stopCamera]);

  useEffect(() => {
    void startCamera();
    return () => stopCamera();
  }, [startCamera, stopCamera]);

  const grabVideoFrame = (maxWidth = 1280): string | undefined => {
    const vid = videoRef.current;
    if (!vid || !vid.videoWidth || !vid.videoHeight) return undefined;
    const scale = vid.videoWidth > maxWidth ? maxWidth / vid.videoWidth : 1;
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(vid.videoWidth * scale);
    canvas.height = Math.round(vid.videoHeight * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) return undefined;
    ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.92);
  };

  const processBothSides = useCallback(
    async (frontUrl: string, backUrl: string) => {
      setProcessing(true);
      setErrorMsg(null);
      try {
        const res = await onboardingApi.submitIdCard({
          front_b64: frontUrl,
          back_b64: backUrl,
          allow_full_frame: true,
        });
        const ext = res.extracted;
        setExtractedResult({
          frontCaptured: true,
          backCaptured: true,
          frontPreviewUrl: frontUrl,
          backPreviewUrl: backUrl,
          nin: ext.nin || "Not detected",
          fullName: ext.full_name_latin || ext.full_name_arabic || holderName,
          dob: ext.date_of_birth || "-",
          issueDate: ext.issue_date || "-",
          mrzValid: Boolean(ext.mrz_valid),
          anomalies: ext.anomalies || [],
        });
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Could not read ID card. Please rescan.");
      } finally {
        setProcessing(false);
      }
    },
    [holderName]
  );

  const handleCapturedSide = useCallback(
    async (dataUrl?: string) => {
      if (processing || movingToBack) return;
      setErrorMsg(null);
      setAutoLockCount(0);

      let resolvedUrl = dataUrl;
      if (!resolvedUrl) {
        setProcessing(true);
        try {
          const asset = await onboardingApi.getSampleAsset(side === "front" ? "id_front" : "id_back");
          resolvedUrl = asset.data_url;
        } catch (err) {
          setErrorMsg(err instanceof Error ? err.message : "Could not capture ID frame");
          setProcessing(false);
          return;
        }
        setProcessing(false);
      }

      try {
        await onboardingApi.checkFrame("card", side, resolvedUrl);
      } catch {
        // Non-blocking frame check
      }

      if (side === "front") {
        setFrontPreviewUrl(resolvedUrl);
        setMovingToBack(true);
        window.setTimeout(() => {
          setMovingToBack(false);
          setSide("back");
          setLiveHint("Flip card and fit back side (MRZ) inside frame");
        }, 650);
      } else {
        setBackPreviewUrl(resolvedUrl);
        stopCamera();
        const frontToUse = frontUrlRef.current;
        if (frontToUse) {
          await processBothSides(frontToUse, resolvedUrl);
        }
      }
    },
    [movingToBack, processBothSides, processing, side, stopCamera]
  );

  // Automatic card alignment + capture when rear camera sees sharp 4-corner card
  useEffect(() => {
    const alreadyCaptured = side === "front" ? Boolean(frontPreviewUrl) : Boolean(backPreviewUrl);
    if (!cameraActive || alreadyCaptured || processing || movingToBack || extractedResult) return;

    let cancelled = false;
    let intervalId: number | undefined;

    // Give user 1.4s on "back" flip before polling so front side isn't snapped right away
    const startDelayMs = side === "back" ? 1400 : 500;
    const delayId = window.setTimeout(() => {
      intervalId = window.setInterval(async () => {
        if (cancelled || isCheckingRef.current) return;
        const probe = grabVideoFrame(720);
        if (!probe) return;
        isCheckingRef.current = true;
        try {
          const res = await onboardingApi.checkFrame("card", side, probe);
          if (cancelled) return;
          if (res.card_found && res.passed) {
            setAutoLockCount((c) => {
              const next = c + 1;
              if (next >= 2) {
                setLiveHint("Card aligned — capturing automatically ✓");
                void handleCapturedSide(grabVideoFrame(1280) || probe);
                return 0;
              }
              setLiveHint("Hold steady — locking card edges...");
              return next;
            });
          } else {
            setAutoLockCount(0);
            if (res.messages?.[0] && res.messages[0] !== "Card quality OK") {
              setLiveHint(res.messages[0]);
            } else {
              setLiveHint(
                side === "front"
                  ? "Position front of card within the frame"
                  : "Flip card and fit back side (MRZ) inside frame"
              );
            }
          }
        } catch {
          // Ignore transient preview errors
        } finally {
          isCheckingRef.current = false;
        }
      }, 750);
    }, startDelayMs);

    return () => {
      cancelled = true;
      window.clearTimeout(delayId);
      if (intervalId !== undefined) window.clearInterval(intervalId);
    };
  }, [backPreviewUrl, cameraActive, extractedResult, frontPreviewUrl, handleCapturedSide, movingToBack, processing, side]);

  const handleUploadFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        void handleCapturedSide(reader.result);
      }
    };
    reader.readAsDataURL(file);
    e.target.value = "";
  };

  const handleRescan = () => {
    setFrontPreviewUrl(undefined);
    setBackPreviewUrl(undefined);
    setExtractedResult(null);
    setErrorMsg(null);
    setAutoLockCount(0);
    setSide("front");
    setLiveHint("Position front of card within the frame");
    void startCamera();
  };

  const currentPreview = side === "front" ? frontPreviewUrl : backPreviewUrl;
  const sideCaptured = Boolean(currentPreview);

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-backdrop text-inverse relative overflow-hidden">
      {/* Live Full-Bleed Camera Backdrop */}
      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        className={cn(
          "absolute inset-0 w-full h-full object-cover transition-opacity duration-200",
          cameraActive && !sideCaptured ? "opacity-100" : "opacity-0 pointer-events-none"
        )}
      />

      {currentPreview && (
        <img
          src={currentPreview}
          alt={side === "front" ? "Front of ID card" : "Back of ID card"}
          className="absolute inset-0 w-full h-full object-contain bg-backdrop"
        />
      )}

      <div
        aria-hidden="true"
        className={cn(
          "absolute inset-0 transition-opacity pointer-events-none",
          processing || extractedResult ? "bg-overlay opacity-100" : "bg-overlay opacity-40"
        )}
      />

      {/* Slim Top Step Indicator */}
      <div className="relative z-10 px-6 pt-1 pb-2 flex flex-col gap-2">
        <div className="grid grid-cols-2 gap-2">
          <span
            className={cn(
              "h-1 rounded-full transition-colors",
              frontPreviewUrl || side === "front" ? "bg-mint" : "bg-brand-track"
            )}
          />
          <span
            className={cn(
              "h-1 rounded-full transition-colors",
              backPreviewUrl ? "bg-mint" : side === "back" ? "bg-primary" : "bg-brand-track"
            )}
          />
        </div>
        <div className="flex items-center justify-between text-label-1">
          <span className="font-semibold text-inverse">
            {side === "front" ? "Front of CNIBE · 1 of 2 (Auto)" : "Back of CNIBE · 2 of 2 (Auto)"}
          </span>
          {frontPreviewUrl && side === "back" && !extractedResult && (
            <button
              type="button"
              onClick={handleRescan}
              className="text-label-2 font-medium text-muted hover:text-inverse"
            >
              Restart
            </button>
          )}
        </div>
      </div>

      {/* Centered Card Alignment Frame */}
      <div className="relative z-10 flex-1 min-h-0 flex flex-col items-center justify-center px-6 gap-4">
        <div className="relative w-full max-w-sm aspect-video rounded-xl flex items-center justify-center">
          <span
            aria-hidden="true"
            className={cn(
              "absolute top-0 left-0 w-7 h-7 border-t-4 border-l-4 rounded-tl-md transition-colors",
              sideCaptured || autoLockCount > 0 ? "border-mint" : "border-inverse"
            )}
          />
          <span
            aria-hidden="true"
            className={cn(
              "absolute top-0 right-0 w-7 h-7 border-t-4 border-r-4 rounded-tr-md transition-colors",
              sideCaptured || autoLockCount > 0 ? "border-mint" : "border-inverse"
            )}
          />
          <span
            aria-hidden="true"
            className={cn(
              "absolute bottom-0 left-0 w-7 h-7 border-b-4 border-l-4 rounded-bl-md transition-colors",
              sideCaptured || autoLockCount > 0 ? "border-mint" : "border-inverse"
            )}
          />
          <span
            aria-hidden="true"
            className={cn(
              "absolute bottom-0 right-0 w-7 h-7 border-b-4 border-r-4 rounded-br-md transition-colors",
              sideCaptured || autoLockCount > 0 ? "border-mint" : "border-inverse"
            )}
          />

          {!sideCaptured && !processing && (
            <>
              {side === "front" ? (
                <div
                  aria-hidden="true"
                  className="absolute left-5 top-5 w-14 h-16 rounded-xs border border-inverse opacity-40"
                />
              ) : (
                <div
                  aria-hidden="true"
                  className="absolute inset-x-5 bottom-4 flex flex-col gap-1.5 opacity-40"
                >
                  <span className="h-1.5 rounded-full bg-primary" />
                  <span className="h-1.5 rounded-full bg-primary" />
                  <span className="h-1.5 rounded-full bg-primary" />
                </div>
              )}

              {!cameraActive && (
                <Camera className="w-icon-l h-icon-l text-inverse opacity-60" aria-hidden="true" />
              )}
            </>
          )}

          {movingToBack && (
            <span className="px-4 py-2 rounded-full bg-mint text-primary text-label-1 font-bold inline-flex items-center gap-1.5 shadow-card">
              <CheckCircle2 className="w-icon-xs h-icon-xs" aria-hidden="true" />
              Front captured ✓
            </span>
          )}

          {processing && (
            <span className="px-4 py-2 rounded-full bg-backdrop text-inverse text-label-1 font-semibold inline-flex items-center gap-2 border border-primary">
              <Loader2 className="w-icon-s h-icon-s animate-spin text-mint" aria-hidden="true" />
              Reading ID card...
            </span>
          )}
        </div>

        {!extractedResult && (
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

      {/* Minimal Bottom Controls OR Verified ID Sheet */}
      {extractedResult ? (
        <div className="relative z-20 bg-primary text-primary rounded-t-2xl px-6 pt-5 pb-5 shadow-sheet flex flex-col gap-3.5">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-body-1 font-bold text-brand">
              <CheckCircle2 className="w-icon-s h-icon-s text-success" aria-hidden="true" />
              ID Scanned · {extractedResult.mrzValid ? "MRZ Valid ✓" : "Checked"}
            </span>
            <button
              type="button"
              onClick={handleRescan}
              className="inline-flex items-center gap-1 text-label-1 font-semibold text-secondary hover:text-brand"
            >
              <RotateCcw className="w-icon-xs h-icon-xs" aria-hidden="true" />
              Rescan
            </button>
          </div>

          <div className="p-3 rounded-md bg-brand-soft grid grid-cols-2 gap-1.5 text-label-1 text-primary">
            <span className="col-span-2 truncate">
              Name: <b>{extractedResult.fullName}</b>
            </span>
            <span className="truncate">
              NIN: <b>{extractedResult.nin}</b>
            </span>
            <span className="truncate">
              DOB: <b>{extractedResult.dob}</b>
            </span>
          </div>

          <Button onClick={() => onComplete(extractedResult)} className="w-full">
            Continue to Selfie
          </Button>
        </div>
      ) : (
        <div className="relative z-20 px-6 pb-5 pt-2 flex items-center justify-around">
          <label className="flex flex-col items-center gap-1.5 cursor-pointer group focus-within:outline-none">
            <span className="size-12 rounded-full bg-overlay border border-primary flex items-center justify-center text-inverse group-hover:bg-brand-primary transition-colors">
              <Upload className="w-icon-s h-icon-s" aria-hidden="true" />
            </span>
            <span className="text-label-2 text-muted font-medium">Upload</span>
            <input
              key={side}
              type="file"
              accept="image/*"
              capture="environment"
              onChange={handleUploadFile}
              className="sr-only"
            />
          </label>

          <button
            type="button"
            disabled={processing || movingToBack}
            onClick={() => void handleCapturedSide(grabVideoFrame(1280))}
            aria-label={side === "front" ? "Capture Front ID" : "Capture Back ID"}
            className="flex flex-col items-center gap-1.5 focus-visible:outline-none disabled:opacity-50"
          >
            <span className="size-16 rounded-full border-4 border-inverse p-1 flex items-center justify-center active:scale-95 transition-transform">
              <span className="w-full h-full rounded-full bg-primary" />
            </span>
            <span className="text-label-2 font-semibold text-inverse">
              {side === "front" ? (cameraActive ? "Auto / Snap" : "Snap Front") : cameraActive ? "Auto / Snap" : "Snap Back"}
            </span>
          </button>

          <button
            type="button"
            disabled={processing || movingToBack}
            onClick={() => void handleCapturedSide(undefined)}
            aria-label={side === "front" ? "Use sample front ID" : "Use sample back ID"}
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

export default IdCardScanScreen;
