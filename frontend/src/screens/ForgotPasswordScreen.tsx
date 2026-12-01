/*
 * Screen: ForgotPasswordScreen
 * Captures verified phone & SMS OTP code to forward to ChangePasswordScreen
 * Generated: 2026-11-27
 */
import { useState } from "react";
import { Delete } from "lucide-react";
import Button from "../components/Button";
import Input from "../components/Input";
import { normalizeDzPhone } from "../lib/api";

export interface ForgotPasswordScreenProps {
  onVerified: (payload: { phone: string; code: string }) => void;
}

const KEYPAD_KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "del"] as const;

export function ForgotPasswordScreen({ onVerified }: ForgotPasswordScreenProps) {
  const [step, setStep] = useState<"phone" | "code">("phone");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [resentNotice, setResentNotice] = useState(false);

  const normalizedPhone = normalizeDzPhone(phone);
  const canSendPhone = phone.replace(/\D/g, "").length >= 6;
  const canVerifyCode = code.trim().length >= 4;

  const handlePadPress = (key: (typeof KEYPAD_KEYS)[number]) => {
    if (step === "phone") {
      if (key === "del") setPhone((p) => p.slice(0, -1));
      else if (key !== "." && phone.length < 12) setPhone((p) => p + key);
    } else {
      if (key === "del") setCode((c) => c.slice(0, -1));
      else if (key !== "." && code.length < 6) setCode((c) => c + key);
    }
  };

  return (
    <div className="flex-1 flex flex-col justify-between bg-primary">
      <div className="px-6 pt-3 pb-4">
        <div className="rounded-xl bg-card shadow-card p-5 flex flex-col gap-4 border border-tertiary">
          {step === "phone" ? (
            <>
              <Input
                type="tel"
                label="Type your phone number"
                startAdornment="(+213)"
                placeholder="0550 00 00 00"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
              <p className="text-body-2 text-primary leading-relaxed">
                We texted you a code to verify your phone number
              </p>
              <Button
                disabled={!canSendPhone}
                onClick={() => {
                  setStep("code");
                  setResentNotice(true);
                }}
              >
                Send
              </Button>
            </>
          ) : (
            <>
              <div className="flex items-end gap-2.5">
                <Input
                  type="text"
                  inputMode="numeric"
                  label="Type a code"
                  placeholder="Code (e.g. 8422)"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                />
                <Button
                  size="md"
                  className="shrink-0"
                  onClick={() => {
                    setCode("8422");
                    setResentNotice(true);
                  }}
                >
                  Resend
                </Button>
              </div>

              <p className="text-body-2 text-secondary leading-relaxed">
                Verifying BEA phone{" "}
                <span className="font-semibold text-brand">{normalizedPhone}</span>
              </p>
              <p className="text-body-3 text-secondary leading-relaxed">
                {resentNotice
                  ? "Demo SMS code sent: 8422. Valid for 10 minutes."
                  : "Tap Resend to auto-fill demo OTP 8422."}
              </p>

              <Button
                disabled={!canVerifyCode}
                onClick={() => onVerified({ phone: normalizedPhone, code: code.trim() })}
              >
                Change password
              </Button>
            </>
          )}
        </div>

        {step === "code" && (
          <div className="mt-6 flex justify-center">
            <button
              type="button"
              onClick={() => {
                setCode("");
                setStep("phone");
              }}
              className="text-body-2 font-semibold text-brand hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus rounded-xs px-2 py-1"
            >
              Change your phone number
            </button>
          </div>
        )}
      </div>

      <div className="bg-keypad px-2 pt-2 pb-3 grid grid-cols-3 gap-1.5 select-none">
        {KEYPAD_KEYS.map((k) => {
          if (k === "." || k === "del") {
            return (
              <button
                key={k}
                type="button"
                onClick={() => handlePadPress(k)}
                aria-label={k === "del" ? "Backspace" : "Decimal"}
                className="h-12 flex items-center justify-center rounded-sm text-heading-2 font-medium text-primary hover:bg-primary active:scale-95 transition-transform focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
              >
                {k === "del" ? <Delete className="w-icon-m h-icon-m" aria-hidden="true" /> : "."}
              </button>
            );
          }
          return (
            <button
              key={k}
              type="button"
              onClick={() => handlePadPress(k)}
              className="h-12 flex items-center justify-center rounded-sm bg-primary text-heading-2 font-medium text-primary shadow-sm hover:bg-brand-soft active:scale-95 transition-transform focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
            >
              {k}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export default ForgotPasswordScreen;
