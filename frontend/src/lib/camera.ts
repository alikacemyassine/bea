import { onboardingApi } from "./api";

/**
 * Capture a crisp single front-facing frame via live webcam if available,
 * or return the synthetic BEA enrolled demo selfie for camera-less desktop verification.
 */
export async function captureQuickFaceFrame(preferDemo = false): Promise<string> {
  if (!preferDemo && navigator.mediaDevices?.getUserMedia) {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "user" }, width: { ideal: 640 }, height: { ideal: 640 } },
        audio: false,
      });
      try {
        const video = document.createElement("video");
        video.srcObject = stream;
        video.muted = true;
        video.playsInline = true;
        await video.play();
        await new Promise((r) => window.setTimeout(r, 450));
        if (video.videoWidth > 0 && video.videoHeight > 0) {
          const canvas = document.createElement("canvas");
          canvas.width = video.videoWidth;
          canvas.height = video.videoHeight;
          const ctx = canvas.getContext("2d");
          if (ctx) {
            ctx.drawImage(video, 0, 0);
            return canvas.toDataURL("image/jpeg", 0.9);
          }
        }
      } finally {
        stream.getTracks().forEach((t) => t.stop());
      }
    } catch {
      // Fall through to demo fixture when running on headless/camera-less desktop
    }
  }
  const sample = await onboardingApi.getSampleAsset("selfie");
  return sample.data_url;
}
