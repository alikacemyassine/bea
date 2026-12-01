/*
 * Screen: SignUpScreen
 * Connected to real FastAPI POST /api/v1/auth/register
 * Generated: 2026-11-27
 */
import React, { useState } from "react";
import Button from "../components/Button";
import Checkbox from "../components/Checkbox";
import Input from "../components/Input";
import Modal from "../components/Modal";
import { SignUpPhoneIllustration } from "../components/Illustrations";
import { authApi, setSessionToken, setStoredPhone } from "../lib/api";

export interface SignUpScreenProps {
  onSuccess: (payload: { userId: string; fullName: string; phone: string }) => void;
  onGoSignIn: () => void;
}

export function SignUpScreen({ onSuccess, onGoSignIn }: SignUpScreenProps) {
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [pin, setPin] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [termsOpen, setTermsOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canSubmit =
    fullName.trim().length >= 2 &&
    phone.trim().length >= 6 &&
    pin.trim().length >= 4 &&
    pin.trim().length <= 12 &&
    agreed &&
    !loading;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await authApi.register({
        full_name: fullName.trim(),
        phone: phone.trim(),
        pin: pin.trim(),
        preferred_lang: "fr",
      });
      setSessionToken(res.session_token);
      setStoredPhone(phone.trim());
      onSuccess({ userId: res.user_id, fullName: res.full_name, phone: phone.trim() });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col bg-brand-primary">
      <div className="flex-1 bg-primary rounded-t-2xl px-6 pt-6 pb-5 flex flex-col justify-between gap-4">
        <div className="flex flex-col">
          <h2 className="text-heading-1 font-bold text-brand">Welcome to BEA,</h2>
          <p className="text-body-3 text-primary mt-1">Create your account &amp; Digital ID</p>

          <div className="my-2 flex justify-center">
            <SignUpPhoneIllustration className="w-40 h-32" />
          </div>

          <form onSubmit={handleSubmit} className="flex flex-col gap-3">
            <Input
              type="text"
              placeholder="Full Name (e.g. Karim Benali)"
              aria-label="Full name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              autoComplete="name"
            />
            <Input
              type="tel"
              placeholder="(+213) 0555 12 34 56"
              aria-label="Phone number"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              autoComplete="tel"
            />
            <Input
              type="password"
              placeholder="PIN / Password (4–12 chars)"
              aria-label="PIN or Password"
              value={pin}
              maxLength={12}
              onChange={(e) => setPin(e.target.value)}
              autoComplete="new-password"
            />

            <div className="pt-1 flex items-start gap-2.5">
              <Checkbox
                checked={agreed}
                onChange={(e) => setAgreed(e.target.checked)}
                aria-label="Agree to Terms and Conditions"
              />
              <p className="text-body-3 text-primary leading-relaxed">
                By creating an account you agree to our{" "}
                <button
                  type="button"
                  onClick={() => setTermsOpen(true)}
                  className="font-semibold text-brand hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus rounded-xs"
                >
                  Terms and Conditions
                </button>
              </p>
            </div>

            {errorMsg && (
              <p role="alert" className="text-label-1 font-medium text-coral text-center">
                {errorMsg}
              </p>
            )}

            <Button type="submit" disabled={!canSubmit} loading={loading} className="w-full mt-1">
              Sign up &amp; Start KYC
            </Button>
          </form>
        </div>

        <p className="text-center text-body-3 text-primary pt-1">
          Have an account?{" "}
          <button
            type="button"
            onClick={onGoSignIn}
            className="font-semibold text-brand hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus rounded-xs"
          >
            Sign In
          </button>
        </p>
      </div>

      <Modal open={termsOpen} onClose={() => setTermsOpen(false)} title="Terms and Conditions">
        <div className="flex flex-col gap-3 text-body-3 text-secondary leading-relaxed">
          <p>
            By opening your BEA Algérie digital account, you consent to Zero-Trust biometric
            transaction verification (Face ID / OTP) and Algerian KYC identity verification.
          </p>
          <Button
            size="md"
            onClick={() => {
              setAgreed(true);
              setTermsOpen(false);
            }}
          >
            Accept &amp; Continue
          </Button>
        </div>
      </Modal>
    </div>
  );
}

export default SignUpScreen;
