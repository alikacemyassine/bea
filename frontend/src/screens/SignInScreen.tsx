/*
 * Screen: SignInScreen
 * Connected to real FastAPI /api/v1/auth/login/pin, /login/face & /login/2fa/verify
 * Supports Double Authentication (PIN + 6-digit OTP / Live Face ID, or AI Face + OTP)
 * Generated: 2026-11-27
 */
import React, { useState } from "react";
import { ShieldCheck } from "lucide-react";
import Button from "../components/Button";
import Input from "../components/Input";
import Modal from "../components/Modal";
import { FaceIdIcon, FingerprintIcon, SignInLockIllustration } from "../components/Illustrations";
import { authApi, setSessionToken, setStoredPhone } from "../lib/api";
import { captureQuickFaceFrame } from "../lib/camera";

export interface SignInScreenProps {
  defaultPhone?: string;
  onSuccess: (payload: {
    userId: string;
    fullName: string;
    phone: string;
    digitalIdStatus: string;
    authMethod?: string;
  }) => void;
  onGoSignUp: () => void;
  onGoForgot: () => void;
  onOpenAdmin?: () => void;
}

interface TwoFactorState {
  challengeId: string;
  firstFactor: "pin" | "ai_face";
  userId: string;
  fullName: string;
  phone: string;
  faceEnrolled: boolean;
  demoOtp: string;
  step1Note: string;
}

export function SignInScreen({
  defaultPhone = "",
  onSuccess,
  onGoSignUp,
  onGoForgot,
  onOpenAdmin,
}: SignInScreenProps) {
  const [phone, setPhone] = useState(defaultPhone);
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [bioOpen, setBioOpen] = useState(false);
  const [bioState, setBioState] = useState<"scanning" | "ok" | "error">("scanning");
  const [bioMessage, setBioMessage] = useState("Capturing live frame for ArcFace verification...");

  const [twoFactor, setTwoFactor] = useState<TwoFactorState | null>(null);
  const [otpCode, setOtpCode] = useState("");
  const [verifying2FA, setVerifying2FA] = useState(false);
  const [resendNotice, setResendNotice] = useState<string | null>(null);

  const canSubmit = phone.trim().length >= 6 && pin.trim().length >= 4 && !loading;
  const canVerifyOtp = otpCode.trim().length >= 4 && !verifying2FA;

  const completeSignIn = (payload: {
    sessionToken: string;
    userId: string;
    fullName: string;
    phone: string;
    digitalIdStatus: string;
    authMethod?: string;
  }) => {
    setSessionToken(payload.sessionToken);
    setStoredPhone(payload.phone);
    onSuccess({
      userId: payload.userId,
      fullName: payload.fullName,
      phone: payload.phone,
      digitalIdStatus: payload.digitalIdStatus,
      authMethod: payload.authMethod,
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    setErrorMsg(null);
    setLoading(true);
    try {
      const targetPhone = phone.trim();
      const res = await authApi.loginPin({
        phone: targetPhone,
        pin: pin.trim(),
        require_2fa: true,
      });

      if (res.requires_2fa && res.challenge_id) {
        setOtpCode("");
        setResendNotice(null);
        setTwoFactor({
          challengeId: res.challenge_id,
          firstFactor: "pin",
          userId: res.user_id,
          fullName: res.full_name,
          phone: targetPhone,
          faceEnrolled: Boolean(res.face_enrolled),
          demoOtp: res.demo_otp || "123456",
          step1Note: "Step 1 Verified (PIN)",
        });
        return;
      }

      if (res.session_token) {
        completeSignIn({
          sessionToken: res.session_token,
          userId: res.user_id,
          fullName: res.full_name,
          phone: targetPhone,
          digitalIdStatus: res.digital_id_status,
          authMethod: res.auth_method,
        });
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Sign in failed");
    } finally {
      setLoading(false);
    }
  };

  const triggerBiometricSignIn = async () => {
    const targetPhone = phone.trim() || "0550000000";
    if (!phone.trim()) setPhone("0550000000");
    setErrorMsg(null);
    setBioState("scanning");
    setBioMessage("Verifying live face against encrypted Digital ID vault...");
    setBioOpen(true);

    try {
      const frame = await captureQuickFaceFrame(targetPhone === "0550000000");
      const res = await authApi.loginFace({
        phone: targetPhone,
        frames_b64: [frame],
        require_2fa: true,
      });
      setBioState("ok");
      const bioPct = Math.round(res.biometric_score * 100);
      const livePct = Math.round(res.liveness_score * 100);
      setBioMessage(`Matched (${bioPct}% sim · ${livePct}% live) — continue 2FA OTP`);

      window.setTimeout(() => {
        setBioOpen(false);
        if (res.requires_2fa && res.challenge_id) {
          setOtpCode("");
          setResendNotice(null);
          setTwoFactor({
            challengeId: res.challenge_id,
            firstFactor: "ai_face",
            userId: res.user_id,
            fullName: res.full_name,
            phone: targetPhone,
            faceEnrolled: true,
            demoOtp: res.demo_otp || "123456",
            step1Note: `Step 1 Verified (Face ID · ${bioPct}%)`,
          });
        } else if (res.session_token) {
          completeSignIn({
            sessionToken: res.session_token,
            userId: res.user_id,
            fullName: res.full_name,
            phone: targetPhone,
            digitalIdStatus: res.digital_id_status,
            authMethod: res.auth_method,
          });
        }
      }, 650);
    } catch (err) {
      setBioState("error");
      setBioMessage(err instanceof Error ? err.message : "Face ID verification failed");
    }
  };

  const handleVerifyOtp2FA = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!twoFactor || !canVerifyOtp) return;
    setErrorMsg(null);
    setVerifying2FA(true);
    try {
      const res = await authApi.verifyLogin2FA({
        challenge_id: twoFactor.challengeId,
        method: "otp",
        otp_code: otpCode.trim(),
      });
      completeSignIn({
        sessionToken: res.session_token,
        userId: res.user_id,
        fullName: res.full_name,
        phone: twoFactor.phone,
        digitalIdStatus: res.digital_id_status,
        authMethod: res.auth_method,
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Invalid 2FA verification code");
    } finally {
      setVerifying2FA(false);
    }
  };

  const handleVerifyFace2FA = async () => {
    if (!twoFactor || verifying2FA) return;
    setErrorMsg(null);
    setVerifying2FA(true);
    setBioState("scanning");
    setBioMessage("Running Step 2 live Face ID against your BEA Digital ID...");
    setBioOpen(true);

    try {
      const frame = await captureQuickFaceFrame(twoFactor.userId === "bea_demo_karim");
      const res = await authApi.verifyLogin2FA({
        challenge_id: twoFactor.challengeId,
        method: "face",
        frames_b64: [frame],
      });
      setBioState("ok");
      setBioMessage("Double Authentication Verified (PIN + Face ID)");
      window.setTimeout(() => {
        setBioOpen(false);
        completeSignIn({
          sessionToken: res.session_token,
          userId: res.user_id,
          fullName: res.full_name,
          phone: twoFactor.phone,
          digitalIdStatus: res.digital_id_status,
          authMethod: res.auth_method,
        });
      }, 550);
    } catch (err) {
      setBioState("error");
      const msg = err instanceof Error ? err.message : "Step 2 Face ID verification failed";
      setBioMessage(msg);
      setErrorMsg(msg);
    } finally {
      setVerifying2FA(false);
    }
  };

  const handleResendOtp = async () => {
    if (!twoFactor) return;
    setErrorMsg(null);
    try {
      const res = await authApi.resendLogin2FA(twoFactor.challengeId);
      setResendNotice(`${res.message} (Demo code: ${res.demo_otp})`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not resend OTP");
    }
  };

  const maskedPhone = twoFactor
    ? `${twoFactor.phone.slice(0, 4)} ••• ${twoFactor.phone.slice(-2)}`
    : "";

  return (
    <div className="flex-1 flex flex-col bg-brand-primary">
      <div className="flex-1 bg-primary rounded-t-2xl px-6 pt-6 pb-5 flex flex-col justify-between gap-4">
        {twoFactor ? (
          <div className="flex flex-col gap-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-heading-1 font-bold text-brand">Double Auth (2FA)</h2>
                <p className="text-body-3 text-primary mt-0.5">
                  Hi {twoFactor.fullName}, complete Step 2 for BEA Algérie
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setTwoFactor(null);
                  setOtpCode("");
                  setErrorMsg(null);
                  setResendNotice(null);
                }}
                className="px-2.5 py-1 rounded-full bg-brand-soft text-brand text-label-2 font-semibold hover:bg-brand-halo"
              >
                Change
              </button>
            </div>

            <div className="p-3.5 rounded-md bg-brand-soft border border-mint flex items-center gap-3">
              <ShieldCheck className="w-icon-m h-icon-m text-brand shrink-0" aria-hidden="true" />
              <div className="min-w-0">
                <p className="text-label-1 font-bold text-primary truncate">{twoFactor.step1Note}</p>
                <p className="text-label-2 text-secondary truncate">
                  Verification SMS dispatched to {maskedPhone}
                </p>
              </div>
            </div>

            <form onSubmit={handleVerifyOtp2FA} className="flex flex-col gap-3">
              <div className="flex items-end gap-2.5">
                <Input
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  label="Step 2 · 6-Digit SMS OTP"
                  placeholder="Enter 6-digit code"
                  aria-label="6-digit 2FA verification code"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value)}
                  autoComplete="one-time-code"
                />
                <Button
                  type="button"
                  size="md"
                  variant="secondary"
                  onClick={() => {
                    setOtpCode(twoFactor.demoOtp);
                    setErrorMsg(null);
                  }}
                  className="shrink-0"
                >
                  Fill Demo OTP
                </Button>
              </div>

              <div className="flex items-center justify-between text-label-2">
                <span className="text-brand font-medium">Demo OTP: {twoFactor.demoOtp}</span>
                <button
                  type="button"
                  onClick={() => void handleResendOtp()}
                  className="font-semibold text-brand hover:underline"
                >
                  Resend code
                </button>
              </div>

              {resendNotice && (
                <p role="status" className="text-label-2 font-medium text-success">
                  {resendNotice}
                </p>
              )}

              {errorMsg && (
                <p role="alert" className="text-label-1 font-medium text-coral text-center">
                  {errorMsg}
                </p>
              )}

              <Button type="submit" disabled={!canVerifyOtp} loading={verifying2FA} className="w-full">
                Verify &amp; Sign In
              </Button>
            </form>

            {twoFactor.firstFactor === "pin" && twoFactor.faceEnrolled && (
              <div className="pt-2 border-t border-tertiary flex flex-col gap-2">
                <p className="text-label-2 text-tertiary text-center">
                  Or complete Step 2 using your enrolled Digital ID face template
                </p>
                <Button
                  type="button"
                  variant="secondary"
                  disabled={verifying2FA}
                  onClick={() => void handleVerifyFace2FA()}
                  className="w-full"
                >
                  Verify Step 2 with Live Face ID
                </Button>
              </div>
            )}
          </div>
        ) : (
          <div className="flex flex-col">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-heading-1 font-bold text-brand">Welcome Back</h2>
                <p className="text-body-3 text-primary mt-0.5">Sign in to BEA Algérie (2FA)</p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setPhone("0550000000");
                  setPin("1234");
                  setErrorMsg(null);
                }}
                className="px-2.5 py-1 rounded-full bg-brand-soft text-brand text-label-2 font-semibold hover:bg-brand-halo"
              >
                Fill Demo
              </button>
            </div>

            <div className="my-3 flex justify-center">
              <SignInLockIllustration className="w-40 h-32" />
            </div>

            <form onSubmit={handleSubmit} className="flex flex-col gap-3">
              <Input
                type="tel"
                placeholder="Phone (e.g. 0550000000)"
                aria-label="Phone number"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                autoComplete="username"
              />
              <Input
                type="password"
                placeholder="PIN (4–12 chars)"
                aria-label="PIN or Password"
                value={pin}
                onChange={(e) => setPin(e.target.value)}
                autoComplete="current-password"
              />

              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={onGoForgot}
                  className="text-label-1 font-medium text-tertiary hover:text-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus rounded-xs px-1"
                >
                  Forgot your password ?
                </button>
              </div>

              {errorMsg && (
                <p role="alert" className="text-label-1 font-medium text-coral text-center">
                  {errorMsg}
                </p>
              )}

              <Button type="submit" disabled={!canSubmit} loading={loading} className="w-full">
                Continue to 2FA
              </Button>
            </form>

            <div className="mt-4 flex flex-col items-center gap-1">
              <button
                type="button"
                onClick={triggerBiometricSignIn}
                aria-label="Sign in with Digital ID Biometrics"
                className="p-2 rounded-full hover:bg-brand-soft active:scale-95 transition-transform focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
              >
                <FingerprintIcon className="w-12 h-12" />
              </button>
              <span className="text-label-2 text-secondary">
                Tap to sign in with BEA Digital ID (AI Face + OTP)
              </span>
            </div>
          </div>
        )}

        <p className="text-center text-body-3 text-primary pt-1">
          Don&apos;t have an account?{" "}
          <button
            type="button"
            onClick={onGoSignUp}
            className="font-semibold text-brand hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus rounded-xs"
          >
            Sign Up
          </button>
        </p>

        {onOpenAdmin && (
          <div className="pt-2 border-t border-tertiary text-center">
            <button
              type="button"
              onClick={onOpenAdmin}
              className="inline-flex items-center gap-1.5 text-label-2 font-semibold text-secondary hover:text-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus rounded-xs px-2 py-1"
            >
              <ShieldCheck className="w-icon-xs h-icon-xs" aria-hidden="true" />
              Compliance Officer Portal (/admin)
            </button>
          </div>
        )}
      </div>

      <Modal open={bioOpen} onClose={() => setBioOpen(false)} title="BEA Digital ID Login">
        <div className="flex flex-col items-center gap-4 py-4 text-center">
          <div className="size-20 rounded-full bg-brand-soft flex items-center justify-center">
            <FaceIdIcon
              active={bioState === "ok"}
              className={bioState === "scanning" ? "animate-pulse" : ""}
            />
          </div>
          <p
            className={
              bioState === "error"
                ? "text-body-2 font-medium text-coral"
                : "text-body-2 font-medium text-primary"
            }
          >
            {bioMessage}
          </p>
        </div>
      </Modal>
    </div>
  );
}

export default SignInScreen;
