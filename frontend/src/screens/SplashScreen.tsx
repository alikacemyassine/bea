/*
 * Screen: SplashScreen
 * Figma source: Splash Screen.png
 * Generated: 2026-11-27
 */
import { useEffect, useState } from "react";
import { SplashBankEmblem } from "../components/Illustrations";

export interface SplashScreenProps {
  onFinish: () => void;
}

export function SplashScreen({ onFinish }: SplashScreenProps) {
  const [progress, setProgress] = useState(25);

  useEffect(() => {
    const t1 = window.setTimeout(() => setProgress(65), 250);
    const t2 = window.setTimeout(() => setProgress(100), 650);
    const t3 = window.setTimeout(() => onFinish(), 1100);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      window.clearTimeout(t3);
    };
  }, [onFinish]);

  return (
    <div className="flex-1 flex flex-col items-center justify-between py-20 px-6 bg-brand-primary text-inverse select-none">
      <div />
      <div className="flex flex-col items-center gap-4">
        <SplashBankEmblem />
        <p className="text-body-3 text-muted font-normal">Banque Extérieure d&apos;Algérie · Digital ID</p>
      </div>

      {/* Bottom progress bar matching Splash Screen.png */}
      <div className="w-36 flex flex-col items-center gap-3">
        <div
          role="progressbar"
          aria-label="Loading BEA Algérie"
          aria-valuenow={progress}
          aria-valuemin={0}
          aria-valuemax={100}
          className="w-full h-1.5 rounded-full bg-brand-track overflow-hidden"
        >
          <div
            className="h-full rounded-full bg-primary transition-all duration-300"
            style={{ width: `${progress}%` }}
          />
        </div>
        <button
          type="button"
          onClick={onFinish}
          className="text-label-2 text-muted hover:text-inverse focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inverse rounded-xs px-2 py-1"
        >
          Tap to continue
        </button>
      </div>
    </div>
  );
}

export default SplashScreen;
