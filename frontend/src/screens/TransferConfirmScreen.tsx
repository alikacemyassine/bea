/*
 * Screen: TransferConfirmScreen
 * Real Zero-Trust Challenge -> ArcFace Verify -> Optional High-Value OTP (>= 20,000 DZD) -> P2P Debit
 * Generated: 2026-11-27
 */
import { useState } from "react";
import Button from "../components/Button";
import { FaceIdIcon } from "../components/Illustrations";
import Input from "../components/Input";
import { formatMoney } from "../data/mockBank";
import { biometricApi, paymentsApi } from "../lib/api";
import { captureQuickFaceFrame } from "../lib/camera";
import { PendingTransfer } from "../types/bank";

export interface TransferConfirmScreenProps {
  draft: PendingTransfer;
  useDemoSelfieFallback: boolean;
  onConfirmSuccess: (payload: {
    txId: string;
    newBalanceDzd: number;
    method: string;
    txHash?: string;
    challengeId?: string;
  }) => void;
}

const HIGH_VALUE_THRESHOLD_DZD = 20000;

export function TransferConfirmScreen({
  draft,
  useDemoSelfieFallback,
  onConfirmSuccess,
}: TransferConfirmScreenProps) {
  const [txAuthToken, setTxAuthToken] = useState<string | null>(null);
  const [challengeStatus, setChallengeStatus] = useState<string>(
    "Tap Face ID icon to run Zero-Trust challenge"
  );
  const [faceScanning, setFaceScanning] = useState(false);
  const [otpCode, setOtpCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const needsOtp = draft.amount >= HIGH_VALUE_THRESHOLD_DZD;
  const canConfirm =
    Boolean(txAuthToken) && (!needsOtp || otpCode.trim().length >= 4) && !submitting;

  const handleFaceChallenge = async () => {
    if (faceScanning) return;
    setErrorMsg(null);
    setFaceScanning(true);
    setChallengeStatus("Issuing server challenge nonce...");
    try {
      const targetKey = draft.recipientId || draft.recipientPhone || "recipient";
      const chg = await biometricApi.createChallenge({
        recipient_id: targetKey,
        amount_dzd: draft.amount,
        tx_type: "p2p",
      });
      setChallengeStatus(`Cue "${chg.active_cue}" — verifying face vs vault...`);
      const frame = await captureQuickFaceFrame(useDemoSelfieFallback);
      const ver = await biometricApi.verifyChallenge({
        challenge_id: chg.challenge_id,
        nonce: chg.nonce,
        frames_b64: [frame],
      });
      setTxAuthToken(ver.tx_auth_token);
      setChallengeStatus(
        `Face ID verified (${Math.round(ver.biometric_score * 100)}% match · token issued)`
      );
    } catch (err) {
      setChallengeStatus("Face ID check failed");
      setErrorMsg(err instanceof Error ? err.message : "Biometric challenge failed");
    } finally {
      setFaceScanning(false);
    }
  };

  const handleConfirm = async () => {
    if (!txAuthToken || submitting) return;
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await paymentsApi.transferP2P({
        recipient_id: draft.recipientId || undefined,
        recipient_phone: draft.recipientPhone || undefined,
        amount_dzd: draft.amount,
        tx_auth_token: txAuthToken,
        otp_code: needsOtp ? otpCode.trim() : undefined,
        note: draft.content,
      });
      const rec = res.receipt as Record<string, string | undefined>;
      onConfirmSuccess({
        txId: res.tx_id,
        newBalanceDzd: res.balance_dzd,
        method: needsOtp ? "Face ID + OTP" : "Face ID",
        txHash: rec.tx_hash,
        challengeId: rec.challenge_id,
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Transfer failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col px-6 pt-2 pb-6 gap-3.5 bg-primary">
      <p className="text-label-1 font-semibold text-tertiary">Confirm transaction information</p>

      <div className="flex flex-col gap-2.5">
        <Input label="From" value={draft.fromLabel} readOnly />
        <Input label="To" value={draft.toName} readOnly />
        {draft.beneficiaryBank && (
          <Input label="Beneficiary bank" value={draft.beneficiaryBank} readOnly />
        )}
        <Input label="Account / Phone" value={draft.recipientPhone || draft.cardNumber} readOnly />
        <Input label="Content" value={draft.content} readOnly />
        <Input label="Amount" value={formatMoney(draft.amount, "DZD")} readOnly />
      </div>

      {/* Zero-Trust Biometric Face ID Challenge */}
      <div className="flex flex-col items-center gap-1.5 pt-1">
        <p className="w-full text-label-1 font-medium text-tertiary">
          Step 1 · Zero-Trust Face ID Authorization
        </p>
        <button
          type="button"
          onClick={handleFaceChallenge}
          aria-label="Scan Face ID to verify transaction"
          className="p-2.5 rounded-lg hover:bg-brand-soft active:scale-95 transition-transform focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
        >
          <FaceIdIcon active={Boolean(txAuthToken)} className={faceScanning ? "animate-pulse" : ""} />
        </button>
        <span className="text-label-2 font-medium text-secondary text-center">
          {challengeStatus}
        </span>
      </div>

      {/* High-Value Step-Up OTP matching backend >= 20,000 DZD threshold */}
      {needsOtp && (
        <div className="flex flex-col gap-1.5">
          <div className="flex items-end gap-2.5">
            <Input
              label="Step 2 · High-Value OTP (>= 20,000 DZD)"
              placeholder="OTP (123456)"
              value={otpCode}
              onChange={(e) => setOtpCode(e.target.value)}
            />
            <Button
              size="md"
              variant="secondary"
              onClick={() => setOtpCode("123456")}
              className="shrink-0"
            >
              Get OTP
            </Button>
          </div>
          <span className="text-label-2 text-brand font-medium">
            Demo OTP code: 123456
          </span>
        </div>
      )}

      {errorMsg && (
        <p role="alert" className="text-label-1 font-medium text-coral text-center">
          {errorMsg}
        </p>
      )}

      <Button disabled={!canConfirm} loading={submitting} onClick={handleConfirm} className="w-full mt-1">
        Confirm
      </Button>
    </div>
  );
}

export default TransferConfirmScreen;
