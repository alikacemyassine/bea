/*
 * Screen: CardSecurityScreen
 * Connected to real FastAPI /api/v1/wallet/card-controls & /api/v1/auth/devices/deactivate
 * Generated: 2026-11-27
 */
import { useState } from "react";
import { AlertTriangle, Lock, ShieldCheck, Smartphone, Unlock } from "lucide-react";
import Button from "../components/Button";
import Checkbox from "../components/Checkbox";
import Modal from "../components/Modal";
import { formatMoney } from "../data/mockBank";
import { authApi, walletApi } from "../lib/api";
import { BankAccount } from "../types/bank";

export interface CardSecurityScreenProps {
  account: BankAccount;
  digitalIdActive: boolean;
  onUpdateControls: (accountId: string, patch: Partial<BankAccount>) => void;
  onDeactivateDevice: () => void;
}

export function CardSecurityScreen({
  account,
  digitalIdActive,
  onUpdateControls,
  onDeactivateDevice,
}: CardSecurityScreenProps) {
  const [confirmDeactivateOpen, setConfirmDeactivateOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const toggleFreeze = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await walletApi.updateCardControls({ card_frozen: !account.frozen });
      onUpdateControls(account.id, { frozen: res.card_frozen });
      setStatusMsg(res.notification);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update card freeze");
    } finally {
      setBusy(false);
    }
  };

  const commitLimit = async (limit: number) => {
    setErrorMsg(null);
    try {
      const res = await walletApi.updateCardControls({ daily_limit_dzd: limit });
      onUpdateControls(account.id, { dailyLimitDzd: res.daily_limit_dzd });
      setStatusMsg(res.notification);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save daily limit");
    }
  };

  const handleDeactivate = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      await authApi.deactivateDevice();
      setConfirmDeactivateOpen(false);
      onDeactivateDevice();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Device lock failed");
      setConfirmDeactivateOpen(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col px-6 pt-2 pb-6 gap-4 bg-primary">
      <div className="rounded-xl bg-brand-secondary text-inverse p-5 shadow-card flex items-center justify-between">
        <div>
          <p className="text-label-1 text-muted">{account.tier}</p>
          <p className="text-body-1 font-semibold mt-0.5">{account.maskedNumber}</p>
          <p className="text-heading-3 font-bold mt-2">
            {formatMoney(account.balance, account.currency)}
          </p>
        </div>
        <span className="px-3 py-1 rounded-full bg-brand-track text-inverse text-label-2 font-bold">
          {account.frozen ? "FROZEN" : "ACTIVE"}
        </span>
      </div>

      {statusMsg && (
        <p role="status" className="px-3 py-2 rounded-sm bg-brand-soft text-brand text-label-1 font-medium text-center">
          {statusMsg}
        </p>
      )}
      {errorMsg && (
        <p role="alert" className="text-label-1 font-medium text-coral text-center">
          {errorMsg}
        </p>
      )}

      <div className="rounded-xl bg-card shadow-card border border-tertiary p-5 flex flex-col gap-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-body-1 font-bold text-primary">Card Freeze</h2>
            <p className="text-label-1 text-secondary">
              Instantly blocks POS, ATM, and transfer debits
            </p>
          </div>
          <Button
            size="sm"
            loading={busy}
            variant={account.frozen ? "primary" : "danger"}
            startIcon={
              account.frozen ? (
                <Unlock className="w-icon-xs h-icon-xs" />
              ) : (
                <Lock className="w-icon-xs h-icon-xs" />
              )
            }
            onClick={toggleFreeze}
          >
            {account.frozen ? "Unfreeze" : "Freeze"}
          </Button>
        </div>

        <div className="pt-2 border-t border-tertiary flex flex-col gap-2">
          <div className="flex items-center justify-between text-label-1">
            <label htmlFor="spend-limit" className="font-semibold text-primary">
              Daily Spend Limit
            </label>
            <span className="font-bold text-brand">
              {account.dailyLimitDzd.toLocaleString("en-US")} DZD
            </span>
          </div>
          <input
            id="spend-limit"
            type="range"
            min={20000}
            max={250000}
            step={10000}
            value={account.dailyLimitDzd}
            onChange={(e) =>
              onUpdateControls(account.id, { dailyLimitDzd: Number(e.target.value) })
            }
            onMouseUp={(e) => commitLimit(Number((e.target as HTMLInputElement).value))}
            onTouchEnd={(e) => commitLimit(Number((e.target as HTMLInputElement).value))}
            className="w-full"
          />
        </div>

        <div className="pt-2 border-t border-tertiary flex flex-col gap-3">
          <Checkbox
            checked={account.contactlessEnabled}
            onChange={(e) =>
              onUpdateControls(account.id, { contactlessEnabled: e.target.checked })
            }
            label="Contactless NFC Payments"
          />
          <Checkbox
            checked={account.onlineEnabled}
            onChange={(e) =>
              onUpdateControls(account.id, { onlineEnabled: e.target.checked })
            }
            label="Online & International E-Commerce"
          />
        </div>
      </div>

      <div className="rounded-xl bg-card shadow-card border border-tertiary p-5 flex flex-col gap-3">
        <div className="flex items-center gap-3">
          <div className="size-10 rounded-full bg-brand-soft flex items-center justify-center text-brand shrink-0">
            <ShieldCheck className="w-icon-m h-icon-m" aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-body-2 font-bold text-primary">Zero-Trust Digital ID</h2>
            <p className="text-label-1 text-secondary">
              {digitalIdActive
                ? "Encrypted ArcFace template & device key active"
                : "KYC pending — complete onboarding to activate"}
            </p>
          </div>
        </div>

        <Button
          variant="danger"
          size="md"
          startIcon={<Smartphone className="w-icon-s h-icon-s" />}
          onClick={() => setConfirmDeactivateOpen(true)}
          className="w-full mt-1"
        >
          Deactivate Lost Device
        </Button>
      </div>

      <Modal
        open={confirmDeactivateOpen}
        onClose={() => setConfirmDeactivateOpen(false)}
        title="Emergency Device Lock"
      >
        <div className="flex flex-col gap-4">
          <div className="p-3.5 rounded-md bg-brand-soft flex items-start gap-3">
            <AlertTriangle className="w-icon-m h-icon-m text-coral shrink-0" aria-hidden="true" />
            <p className="text-body-3 text-primary leading-relaxed">
              This will immediately revoke this phone&apos;s Digital ID session and freeze all cards
              in SQLite until BEA reactivates your device.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Button variant="secondary" size="md" onClick={() => setConfirmDeactivateOpen(false)}>
              Cancel
            </Button>
            <Button variant="danger" size="md" loading={busy} onClick={handleDeactivate}>
              Lock Now
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

export default CardSecurityScreen;
