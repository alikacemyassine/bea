/*
 * Screen: TransferScreen
 * Selects real SQLite recipient ID / phone and validates live DZD balance
 * Generated: 2026-11-27
 */
import React, { useState } from "react";
import { Building2, Check, ChevronsUpDown, CreditCard, Plus, User } from "lucide-react";
import Button from "../components/Button";
import Checkbox from "../components/Checkbox";
import Input from "../components/Input";
import Modal from "../components/Modal";
import { formatMoney, numberToWordsDzd } from "../data/mockBank";
import { cn } from "../lib/utils";
import { BankAccount, Beneficiary, PendingTransfer, TransferMode } from "../types/bank";

export interface TransferScreenProps {
  accounts: BankAccount[];
  beneficiaries: Beneficiary[];
  onSubmitDraft: (draft: PendingTransfer) => void;
}

const MODE_OPTIONS: Array<{ id: TransferMode; label: string; icon: React.ReactNode }> = [
  { id: "card", label: "Transfer via CIB / card", icon: <CreditCard className="w-icon-m h-icon-m" /> },
  { id: "same-bank", label: "Transfer within BEA Algérie", icon: <User className="w-icon-m h-icon-m" /> },
  { id: "other-bank", label: "Another Algerian bank", icon: <Building2 className="w-icon-m h-icon-m" /> },
];

export function TransferScreen({ accounts, beneficiaries, onSubmitDraft }: TransferScreenProps) {
  const [selectedAccountId, setSelectedAccountId] = useState(accounts[0].id);
  const [accountPickerOpen, setAccountPickerOpen] = useState(false);
  const [directoryOpen, setDirectoryOpen] = useState(false);

  const [mode, setMode] = useState<TransferMode>("card");
  const [selectedBeneficiary, setSelectedBeneficiary] = useState<Beneficiary | null>(null);
  const [toName, setToName] = useState("");
  const [recipientPhone, setRecipientPhone] = useState("");
  const [beneficiaryBank, setBeneficiaryBank] = useState("BEA Algérie");
  const [amountStr, setAmountStr] = useState("");
  const [content, setContent] = useState("");
  const [saveBeneficiary, setSaveBeneficiary] = useState(false);

  const activeAccount = accounts.find((a) => a.id === selectedAccountId) ?? accounts[0];
  const parsedAmount = Number(amountStr);
  const amountWords = numberToWordsDzd(parsedAmount);

  const insufficient = parsedAmount > 0 && parsedAmount > activeAccount.balance;
  const canConfirm =
    !activeAccount.frozen &&
    (Boolean(selectedBeneficiary) || recipientPhone.trim().length >= 6) &&
    Number.isFinite(parsedAmount) &&
    parsedAmount > 0 &&
    !insufficient;

  const pickBeneficiary = (b: Beneficiary) => {
    setSelectedBeneficiary(b);
    setToName(b.name);
    setRecipientPhone(b.phone);
    setBeneficiaryBank(b.bankName);
  };

  const resetForNewBeneficiary = () => {
    setSelectedBeneficiary(null);
    setToName("");
    setRecipientPhone("");
    setSaveBeneficiary(true);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!canConfirm) return;
    onSubmitDraft({
      fromAccountId: activeAccount.id,
      fromLabel: activeAccount.label,
      recipientId: selectedBeneficiary?.userId ?? "",
      recipientPhone: recipientPhone.trim(),
      toName: toName.trim() || recipientPhone.trim(),
      cardNumber: selectedBeneficiary?.cardNumber || recipientPhone.trim(),
      mode,
      beneficiaryBank: mode === "other-bank" ? beneficiaryBank.trim() : undefined,
      amount: parsedAmount,
      content: content.trim() || "Mobile transfer",
      saveBeneficiary,
    });
  };

  return (
    <div className="flex-1 flex flex-col px-6 pt-2 pb-6 gap-4 bg-primary">
      {/* Source Account Selector */}
      <div>
        <button
          type="button"
          onClick={() => setAccountPickerOpen(true)}
          className="w-full h-11 px-4 rounded-md border border-primary bg-primary flex items-center justify-between text-body-2 font-medium text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
        >
          <span className="truncate">{activeAccount.label}</span>
          <ChevronsUpDown className="w-icon-s h-icon-s text-tertiary shrink-0" aria-hidden="true" />
        </button>
        <p className="text-label-1 font-semibold text-brand mt-1.5 px-1">
          Available balance : {formatMoney(activeAccount.balance, "DZD")}
          {activeAccount.frozen ? " (Card Frozen)" : ""}
        </p>
      </div>

      {/* Choose Transaction Type */}
      <div>
        <h2 className="text-label-1 font-semibold text-tertiary mb-2">Choose transaction</h2>
        <div className="flex gap-3 overflow-x-auto no-scrollbar pb-1">
          {MODE_OPTIONS.map((opt) => {
            const active = mode === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => setMode(opt.id)}
                className={cn(
                  "shrink-0 w-32 h-24 p-3 rounded-md flex flex-col justify-between text-left transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
                  active
                    ? "bg-brand-primary text-inverse shadow-card"
                    : "bg-muted text-inverse hover:opacity-90"
                )}
              >
                <span aria-hidden="true">{opt.icon}</span>
                <span className="text-label-1 font-medium leading-tight">{opt.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Choose Beneficiary */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-label-1 font-semibold text-tertiary">Choose beneficiary</h2>
          <button
            type="button"
            onClick={() => setDirectoryOpen(true)}
            className="text-label-1 font-semibold text-brand hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus rounded-xs"
          >
            Find beneficiary
          </button>
        </div>

        <div className="flex gap-3 overflow-x-auto no-scrollbar py-1">
          <button
            type="button"
            onClick={resetForNewBeneficiary}
            aria-label="Add new beneficiary"
            className={cn(
              "shrink-0 w-20 h-24 rounded-md bg-card shadow-tile flex flex-col items-center justify-center gap-2 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
              selectedBeneficiary === null ? "ring-2 ring-halo" : ""
            )}
          >
            <span className="size-11 rounded-full bg-brand-soft text-inverse flex items-center justify-center">
              <Plus className="w-icon-m h-icon-m text-brand" aria-hidden="true" />
            </span>
          </button>

          {beneficiaries.map((b) => {
            const selected = selectedBeneficiary?.id === b.id;
            return (
              <button
                key={b.id}
                type="button"
                onClick={() => pickBeneficiary(b)}
                className={cn(
                  "shrink-0 w-20 h-24 p-2 rounded-md shadow-tile flex flex-col items-center justify-center gap-1.5 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
                  selected ? "bg-brand-primary text-inverse" : "bg-card text-primary hover:bg-brand-soft"
                )}
              >
                <span
                  className={cn(
                    "size-11 rounded-full flex items-center justify-center text-body-2 font-bold text-inverse",
                    b.accent === "coral" && "bg-coral",
                    b.accent === "sky" && "bg-sky",
                    b.accent === "mint" && "bg-mint",
                    b.accent === "amber" && "bg-amber"
                  )}
                >
                  {b.initials}
                </span>
                <span className="text-body-2 font-medium truncate w-full text-center">{b.name}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Transfer Form */}
      <form
        onSubmit={handleSubmit}
        className="rounded-xl bg-card shadow-card border border-tertiary p-5 flex flex-col gap-3"
      >
        <Input
          placeholder="Recipient Name"
          aria-label="Beneficiary name"
          value={toName}
          onChange={(e) => setToName(e.target.value)}
        />
        <Input
          placeholder="Recipient BEA Phone (e.g. 0559000001)"
          aria-label="Recipient phone"
          value={recipientPhone}
          onChange={(e) => {
            setRecipientPhone(e.target.value);
            if (selectedBeneficiary && e.target.value !== selectedBeneficiary.phone) {
              setSelectedBeneficiary(null);
            }
          }}
        />
        {mode === "other-bank" && (
          <Input
            placeholder="Beneficiary bank"
            aria-label="Beneficiary bank"
            value={beneficiaryBank}
            onChange={(e) => setBeneficiaryBank(e.target.value)}
          />
        )}
        <Input
          type="number"
          min="1"
          step="any"
          placeholder="Amount (DZD)"
          aria-label="Amount in DZD"
          value={amountStr}
          onChange={(e) => setAmountStr(e.target.value)}
          error={insufficient}
          errorMessage="Insufficient wallet balance"
          helperText={!insufficient && amountWords ? amountWords : undefined}
        />
        <Input
          placeholder="Content"
          aria-label="Transfer note"
          value={content}
          onChange={(e) => setContent(e.target.value)}
        />

        <div className="pt-1">
          <Checkbox
            checked={saveBeneficiary}
            onChange={(e) => setSaveBeneficiary(e.target.checked)}
            label="Save to directory of beneficiary"
          />
        </div>

        <Button type="submit" disabled={!canConfirm} className="w-full mt-1">
          Confirm
        </Button>
      </form>

      <Modal
        open={accountPickerOpen}
        onClose={() => setAccountPickerOpen(false)}
        title="Choose account / card"
      >
        <div className="flex flex-col gap-2.5">
          {accounts.map((acc) => {
            const active = acc.id === activeAccount.id;
            return (
              <button
                key={acc.id}
                type="button"
                onClick={() => {
                  setSelectedAccountId(acc.id);
                  setAccountPickerOpen(false);
                }}
                className={cn(
                  "flex items-center justify-between p-3.5 rounded-md border text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
                  active ? "border-brand bg-brand-soft" : "border-secondary hover:bg-subtle"
                )}
              >
                <div>
                  <p className="text-body-2 font-semibold text-primary">{acc.label}</p>
                  <p className="text-label-1 text-secondary">
                    {acc.tier} · {formatMoney(acc.balance, "DZD")}
                  </p>
                </div>
                {active && <Check className="w-icon-s h-icon-s text-brand" aria-hidden="true" />}
              </button>
            );
          })}
        </div>
      </Modal>

      <Modal open={directoryOpen} onClose={() => setDirectoryOpen(false)} title="BEA Recipient Directory">
        <div className="flex flex-col gap-2.5">
          {beneficiaries.map((b) => (
            <button
              key={b.id}
              type="button"
              onClick={() => {
                pickBeneficiary(b);
                setDirectoryOpen(false);
              }}
              className="flex items-center justify-between p-3 rounded-md border border-secondary hover:bg-brand-soft text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
            >
              <div>
                <p className="text-body-2 font-semibold text-primary">{b.name}</p>
                <p className="text-label-1 text-secondary">
                  {b.bankName} · {b.phone}
                </p>
              </div>
              <span className="text-label-1 font-semibold text-brand">Select</span>
            </button>
          ))}
        </div>
      </Modal>
    </div>
  );
}

export default TransferScreen;
