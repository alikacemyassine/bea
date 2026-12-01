/*
 * Screen: ChangePasswordScreen
 * Connected to real FastAPI POST /api/v1/auth/reset-pin
 * Generated: 2026-11-27
 */
import React, { useState } from "react";
import Button from "../components/Button";
import Input from "../components/Input";
import { PasswordSuccessIllustration } from "../components/Illustrations";
import { authApi } from "../lib/api";

export interface ChangePasswordScreenProps {
  phone?: string;
  verificationCode?: string;
  onDone: () => void;
}

export function ChangePasswordScreen({
  phone = "",
  verificationCode = "8422",
  onDone,
}: ChangePasswordScreenProps) {
  const [phoneInput, setPhoneInput] = useState(phone);
  const [newPin, setNewPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  const mismatch = confirmPin.length > 0 && newPin.trim() !== confirmPin.trim();
  const canSave =
    (phoneInput.trim().length >= 6) &&
    newPin.trim().length >= 4 &&
    newPin.trim().length <= 12 &&
    newPin === confirmPin &&
    !loading;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSave) return;
    setErrorMsg(null);
    setLoading(true);
    try {
      await authApi.resetPin({
        phone: phoneInput.trim(),
        verification_code: verificationCode || "8422",
        new_pin: newPin.trim(),
      });
      setSuccess(true);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update password");
    } finally {
      setLoading(false);
    }
  };

  if (success) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center px-6 py-8 bg-primary text-center gap-6">
        <PasswordSuccessIllustration />
        <div className="flex flex-col gap-3 max-w-xs">
          <h2 className="text-heading-2 font-bold text-brand">Password changed successfully!</h2>
          <p className="text-body-2 text-primary leading-relaxed">
            Your BEA Algérie PIN/password was updated cleanly. Sign in with your new credentials.
          </p>
        </div>
        <Button onClick={onDone} className="w-full mt-2">
          Ok
        </Button>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col px-6 pt-3 pb-6 bg-primary">
      <form
        onSubmit={handleSave}
        className="rounded-xl bg-card shadow-card border border-tertiary p-5 flex flex-col gap-4"
      >
        {!phone && (
          <Input
            type="tel"
            label="Phone number"
            placeholder="0550 00 00 00"
            value={phoneInput}
            onChange={(e) => setPhoneInput(e.target.value)}
          />
        )}
        <Input
          type="password"
          label="Type your new PIN / password (4–12 chars)"
          placeholder="Minimum 4 characters"
          maxLength={12}
          value={newPin}
          onChange={(e) => setNewPin(e.target.value)}
          autoComplete="new-password"
        />
        <Input
          type="password"
          label="Confirm PIN / password"
          placeholder="Re-type password"
          maxLength={12}
          value={confirmPin}
          onChange={(e) => setConfirmPin(e.target.value)}
          error={mismatch}
          errorMessage="Passwords do not match"
          autoComplete="new-password"
        />

        {errorMsg && (
          <p role="alert" className="text-label-1 font-medium text-coral text-center">
            {errorMsg}
          </p>
        )}

        <Button type="submit" disabled={!canSave} loading={loading} className="w-full mt-2">
          Change password
        </Button>
      </form>
    </div>
  );
}

export default ChangePasswordScreen;
