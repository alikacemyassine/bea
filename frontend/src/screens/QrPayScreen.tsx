/*
 * Screen: QrPayScreen
 * Two-tab BEA QR Pay & Receive screen wired to real /api/v1/payments/qr/* + /biometric/*
 * Generated: 2026-11-27
 */
import { useEffect, useState } from "react";
import { CheckCircle2, QrCode, ScanLine } from "lucide-react";
import Button from "../components/Button";
import { FaceIdIcon } from "../components/Illustrations";
import Input from "../components/Input";
import { formatMoney } from "../data/mockBank";
import { biometricApi, paymentsApi } from "../lib/api";
import { captureQuickFaceFrame } from "../lib/camera";
import { cn } from "../lib/utils";
import { BankAccount } from "../types/bank";

export interface QrPayScreenProps {
  userName: string;
  account: BankAccount;
  useDemoSelfieFallback: boolean;
  onPaidSuccess: (merchant: string, amount: number, newBalance: number, txId: string) => void;
}

const PRESET_QRS = [
  { id: "bea_sonelgaz", merchant: "Sonelgaz Alger Centre", amount: 6840 },
  { id: "bea_algerie_telecom", merchant: "Algérie Télécom Fibre", amount: 2600 },
];

export function QrPayScreen({
  userName,
  account,
  useDemoSelfieFallback,
  onPaidSuccess,
}: QrPayScreenProps) {
  const [tab, setTab] = useState<"pay" | "receive">("pay");
  const [selectedMerchantId, setSelectedMerchantId] = useState("bea_sonelgaz");
  const [merchantName, setMerchantName] = useState("Sonelgaz Alger Centre");
  const [amountStr, setAmountStr] = useState("6840");
  const [receiveAmount, setReceiveAmount] = useState("5000");
  const [receivePayload, setReceivePayload] = useState("");
  const [txAuthToken, setTxAuthToken] = useState<string | null>(null);
  const [otpCode, setOtpCode] = useState("");
  const [scanning, setScanning] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [paidDone, setPaidDone] = useState<string | null>(null);

  const amount = Number(amountStr);
  const needsOtp = Number.isFinite(amount) && amount >= 20000;
  const canPay =
    !account.frozen &&
    Number.isFinite(amount) &&
    amount > 0 &&
    amount <= account.balance &&
    Boolean(txAuthToken) &&
    (!needsOtp || otpCode.trim().length >= 4) &&
    !submitting;

  useEffect(() => {
    if (tab !== "receive") return;
    let active = true;
    const amt = Number(receiveAmount);
    paymentsApi
      .getReceiveQr(Number.isFinite(amt) && amt > 0 ? amt : undefined)
      .then((res) => {
        if (active) setReceivePayload(res.qr_string);
      })
      .catch(() => {
        if (active) setReceivePayload(`BEA-PAY-V1|recipient=${account.holderName}|amount=${receiveAmount || "OPEN"}`);
      });
    return () => {
      active = false;
    };
  }, [tab, receiveAmount, account.holderName]);

  const verifyFaceForQr = async () => {
    if (scanning || !Number.isFinite(amount) || amount <= 0) return;
    setErrorMsg(null);
    setScanning(true);
    try {
      const chg = await biometricApi.createChallenge({
        recipient_id: selectedMerchantId,
        amount_dzd: amount,
        tx_type: "qr_pay",
      });
      const frame = await captureQuickFaceFrame(useDemoSelfieFallback);
      const ver = await biometricApi.verifyChallenge({
        challenge_id: chg.challenge_id,
        nonce: chg.nonce,
        frames_b64: [frame],
      });
      setTxAuthToken(ver.tx_auth_token);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Face ID verification failed");
    } finally {
      setScanning(false);
    }
  };

  const handlePayQr = async () => {
    if (!canPay || !txAuthToken) return;
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await paymentsApi.payQr({
        recipient_id: selectedMerchantId,
        amount_dzd: amount,
        tx_auth_token: txAuthToken,
        otp_code: needsOtp ? otpCode.trim() : undefined,
        note: `QR pay to ${merchantName}`,
      });
      setPaidDone(res.notification);
      setTxAuthToken(null);
      onPaidSuccess(merchantName, amount, res.balance_dzd, res.tx_id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "QR payment failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col px-6 pt-2 pb-6 gap-4 bg-primary">
      <div className="flex items-center gap-2 p-1 rounded-md bg-brand-soft">
        <button
          type="button"
          onClick={() => {
            setTab("pay");
            setPaidDone(null);
          }}
          className={cn(
            "flex-1 py-2 rounded-sm text-label-1 font-semibold inline-flex items-center justify-center gap-1.5 transition-colors",
            tab === "pay" ? "bg-primary text-brand shadow-sm" : "text-secondary"
          )}
        >
          <ScanLine className="w-icon-xs h-icon-xs" aria-hidden="true" />
          Scan &amp; Pay
        </button>
        <button
          type="button"
          onClick={() => setTab("receive")}
          className={cn(
            "flex-1 py-2 rounded-sm text-label-1 font-semibold inline-flex items-center justify-center gap-1.5 transition-colors",
            tab === "receive" ? "bg-primary text-brand shadow-sm" : "text-secondary"
          )}
        >
          <QrCode className="w-icon-xs h-icon-xs" aria-hidden="true" />
          My Receive QR
        </button>
      </div>

      {tab === "pay" ? (
        <div className="flex flex-col gap-4">
          <div className="p-4 rounded-lg bg-brand-secondary text-inverse flex flex-col items-center gap-3 text-center">
            <ScanLine className="w-icon-l h-icon-l text-muted animate-pulse" aria-hidden="true" />
            <p className="text-body-3 font-medium">Select an Algerian merchant QR preset or edit amount</p>
            <div className="flex gap-2 flex-wrap justify-center">
              {PRESET_QRS.map((q) => (
                <button
                  key={q.id}
                  type="button"
                  onClick={() => {
                    setSelectedMerchantId(q.id);
                    setMerchantName(q.merchant);
                    setAmountStr(String(q.amount));
                    setPaidDone(null);
                    setTxAuthToken(null);
                    setErrorMsg(null);
                  }}
                  className="px-3 py-1 rounded-full bg-brand-track text-inverse text-label-2 font-semibold hover:bg-brand-primary"
                >
                  {q.merchant} ({q.amount.toLocaleString("en-US")} DZD)
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-xl bg-card shadow-card border border-tertiary p-5 flex flex-col gap-3">
            <p className="text-label-1 font-semibold text-brand">
              Paying from {account.label} ({formatMoney(account.balance, "DZD")})
            </p>
            <Input
              label="Merchant"
              value={merchantName}
              readOnly
            />
            <Input
              label="Amount (DZD)"
              type="number"
              min="1"
              value={amountStr}
              onChange={(e) => {
                setAmountStr(e.target.value);
                setPaidDone(null);
                setTxAuthToken(null);
              }}
            />

            {needsOtp && (
              <div className="flex items-end gap-2">
                <Input
                  label="High-Value OTP (>= 20,000 DZD)"
                  placeholder="123456"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value)}
                />
                <Button size="md" variant="secondary" onClick={() => setOtpCode("123456")}>
                  Fill OTP
                </Button>
              </div>
            )}

            <div className="flex flex-col items-center gap-1.5 py-1">
              <button
                type="button"
                onClick={verifyFaceForQr}
                aria-label="Verify Face ID for QR payment"
                className="p-2.5 rounded-lg hover:bg-brand-soft"
              >
                <FaceIdIcon active={Boolean(txAuthToken)} className={scanning ? "animate-pulse" : ""} />
              </button>
              <span className="text-label-2 text-secondary font-medium">
                {txAuthToken
                  ? "Zero-Trust Face ID Token Ready ✓"
                  : scanning
                    ? "Verifying Face ID challenge..."
                    : "Tap Face ID to authorize QR payment"}
              </span>
            </div>

            {errorMsg && (
              <p role="alert" className="text-label-1 font-medium text-coral text-center">
                {errorMsg}
              </p>
            )}

            {paidDone && (
              <div
                role="status"
                className="p-3 rounded-md bg-brand-soft border border-mint text-brand text-label-1 font-semibold flex items-center gap-2 justify-center"
              >
                <CheckCircle2 className="w-icon-s h-icon-s text-success shrink-0" aria-hidden="true" />
                <span>{paidDone}</span>
              </div>
            )}

            <Button disabled={!canPay} loading={submitting} onClick={handlePayQr} className="w-full">
              Confirm QR Pay
            </Button>
          </div>
        </div>
      ) : (
        <div className="rounded-xl bg-card shadow-card border border-tertiary p-6 flex flex-col items-center gap-4 text-center">
          <h2 className="text-heading-3 font-bold text-primary">{userName}</h2>
          <p className="text-label-1 text-secondary">{account.maskedNumber}</p>

          <div className="p-4 rounded-xl bg-primary border-2 border-brand shadow-tile">
            <svg viewBox="0 0 120 120" fill="none" aria-label="BEA Receive QR Code" className="w-40 h-40">
              <rect x="8" y="8" width="32" height="32" rx="4" stroke="var(--colors-brand-primary)" strokeWidth="6" />
              <rect x="18" y="18" width="12" height="12" fill="var(--colors-brand-primary)" />
              <rect x="80" y="8" width="32" height="32" rx="4" stroke="var(--colors-brand-primary)" strokeWidth="6" />
              <rect x="90" y="18" width="12" height="12" fill="var(--colors-brand-primary)" />
              <rect x="8" y="80" width="32" height="32" rx="4" stroke="var(--colors-brand-primary)" strokeWidth="6" />
              <rect x="18" y="90" width="12" height="12" fill="var(--colors-brand-primary)" />
              <rect x="50" y="14" width="10" height="10" fill="var(--colors-brand-primary)" />
              <rect x="52" y="34" width="16" height="16" fill="var(--colors-accent-coral)" rx="3" />
              <rect x="46" y="58" width="12" height="12" fill="var(--colors-brand-primary)" />
              <rect x="66" y="58" width="14" height="10" fill="var(--colors-brand-primary)" />
              <rect x="88" y="58" width="20" height="12" fill="var(--colors-brand-primary)" />
              <rect x="54" y="80" width="12" height="24" fill="var(--colors-brand-primary)" />
              <rect x="76" y="86" width="14" height="14" fill="var(--colors-brand-primary)" />
              <rect x="98" y="82" width="12" height="28" fill="var(--colors-brand-primary)" />
            </svg>
          </div>

          <Input
            label="Request Amount (DZD)"
            type="number"
            min="1"
            value={receiveAmount}
            onChange={(e) => setReceiveAmount(e.target.value)}
          />
          <p className="text-label-2 font-medium text-brand break-all">
            {receivePayload || `BEA-PAY-V1|recipient=${userName}|amount=${receiveAmount || "OPEN"}`}
          </p>
        </div>
      )}
    </div>
  );
}

export default QrPayScreen;
