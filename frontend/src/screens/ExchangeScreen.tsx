/*
 * Screen: ExchangeScreen
 * Connected to real FastAPI POST /api/v1/wallet/exchange
 * Generated: 2026-11-27
 */
import React, { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Check, ChevronsUpDown } from "lucide-react";
import Button from "../components/Button";
import { ExchangeIllustration } from "../components/Illustrations";
import Modal from "../components/Modal";
import { CURRENCIES, formatMoney } from "../data/mockBank";
import { walletApi } from "../lib/api";
import { cn } from "../lib/utils";

export interface ExchangeScreenProps {
  onCompleteExchange: (
    fromCode: string,
    toCode: string,
    fromAmt: number,
    toAmt: number,
    newBalanceDzd: number,
    txId: string
  ) => void;
}

export function ExchangeScreen({ onCompleteExchange }: ExchangeScreenProps) {
  const [fromCode, setFromCode] = useState("EUR");
  const [toCode, setToCode] = useState("DZD");
  const [fromAmountStr, setFromAmountStr] = useState("100");
  const [pickerTarget, setPickerTarget] = useState<"from" | "to" | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const fromCurrency = CURRENCIES.find((c) => c.code === fromCode) ?? CURRENCIES[1];
  const toCurrency = CURRENCIES.find((c) => c.code === toCode) ?? CURRENCIES[0];

  const exchangeRate = useMemo(
    () => toCurrency.rateFromDzd / fromCurrency.rateFromDzd,
    [fromCurrency.rateFromDzd, toCurrency.rateFromDzd]
  );

  const numericFrom = Number(fromAmountStr);
  const converted =
    Number.isFinite(numericFrom) && numericFrom > 0 ? numericFrom * exchangeRate : 0;

  const canExchange =
    Number.isFinite(numericFrom) && numericFrom > 0 && fromCode !== toCode && !submitting;

  const swapCurrencies = () => {
    setFromCode(toCode);
    setToCode(fromCode);
    setSuccessMsg(null);
    setErrorMsg(null);
  };

  const handleExchange = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canExchange) return;
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await walletApi.exchangeCurrency({
        from_currency: fromCode,
        to_currency: toCode,
        amount: numericFrom,
        converted_amount: Number(converted.toFixed(2)),
        rate: Number(exchangeRate.toFixed(4)),
      });
      onCompleteExchange(fromCode, toCode, numericFrom, converted, res.balance_dzd, res.tx_id);
      setSuccessMsg(
        `Exchanged ${formatMoney(numericFrom, fromCode)} -> ${formatMoney(converted, toCode)}`
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Exchange failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col px-6 pt-1 pb-6 gap-4 bg-primary">
      <div className="flex justify-center">
        <ExchangeIllustration />
      </div>

      <form
        onSubmit={handleExchange}
        className="rounded-xl bg-card shadow-card border border-tertiary p-5 flex flex-col gap-3"
      >
        <div className="flex flex-col gap-1.5">
          <label htmlFor="fx-from" className="text-label-1 font-medium text-tertiary">
            From
          </label>
          <div className="flex items-center h-11 rounded-md border border-primary focus-within:border-brand focus-within:ring-2 focus-within:ring-halo">
            <input
              id="fx-from"
              type="number"
              min="1"
              step="any"
              placeholder="Amount"
              value={fromAmountStr}
              onChange={(e) => {
                setFromAmountStr(e.target.value);
                setSuccessMsg(null);
              }}
              className="w-full min-w-0 px-3.5 bg-transparent text-body-1 font-medium text-primary placeholder:text-placeholder focus:outline-none"
            />
            <button
              type="button"
              onClick={() => setPickerTarget("from")}
              aria-label="Choose source currency"
              className="h-full px-3.5 border-l border-primary flex items-center gap-1.5 text-body-2 font-semibold text-secondary hover:text-primary shrink-0"
            >
              <span>{fromCode}</span>
              <ChevronsUpDown className="w-icon-xs h-icon-xs" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="flex justify-center py-1">
          <button
            type="button"
            onClick={swapCurrencies}
            aria-label="Swap currencies"
            className="inline-flex items-center gap-0.5 p-2 rounded-full hover:bg-brand-soft transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            <ArrowDown className="w-icon-m h-icon-m text-brand" aria-hidden="true" />
            <ArrowUp className="w-icon-m h-icon-m text-coral" aria-hidden="true" />
          </button>
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="fx-to" className="text-label-1 font-medium text-tertiary">
            To
          </label>
          <div className="flex items-center h-11 rounded-md border border-primary bg-subtle">
            <input
              id="fx-to"
              type="text"
              readOnly
              value={converted > 0 ? converted.toLocaleString("en-US", { maximumFractionDigits: 2 }) : ""}
              placeholder="Amount"
              className="w-full min-w-0 px-3.5 bg-transparent text-body-1 font-semibold text-primary placeholder:text-placeholder focus:outline-none"
            />
            <button
              type="button"
              onClick={() => setPickerTarget("to")}
              aria-label="Choose target currency"
              className="h-full px-3.5 border-l border-primary flex items-center gap-1.5 text-body-2 font-semibold text-secondary hover:text-primary shrink-0"
            >
              <span>{toCode}</span>
              <ChevronsUpDown className="w-icon-xs h-icon-xs" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="flex items-center justify-between pt-2 text-body-2">
          <span className="font-semibold text-brand">Currency rate</span>
          <span className="font-medium text-primary">
            1 {fromCode} = {exchangeRate.toFixed(exchangeRate >= 10 ? 2 : 4)} {toCode}
          </span>
        </div>

        {errorMsg && (
          <p role="alert" className="text-label-1 font-medium text-coral text-center">
            {errorMsg}
          </p>
        )}

        {successMsg && (
          <div role="status" className="p-2.5 rounded-sm bg-brand-soft text-brand text-label-1 font-medium text-center">
            {successMsg}
          </div>
        )}

        <Button type="submit" disabled={!canExchange} loading={submitting} className="w-full mt-2">
          Exchange
        </Button>
      </form>

      <Modal
        open={pickerTarget !== null}
        onClose={() => setPickerTarget(null)}
        title="Select the currency"
      >
        <div className="flex flex-col gap-1">
          {CURRENCIES.map((cur) => {
            const currentVal = pickerTarget === "from" ? fromCode : toCode;
            const selected = cur.code === currentVal;
            return (
              <button
                key={cur.code}
                type="button"
                onClick={() => {
                  if (pickerTarget === "from") setFromCode(cur.code);
                  else if (pickerTarget === "to") setToCode(cur.code);
                  setPickerTarget(null);
                  setSuccessMsg(null);
                }}
                className={cn(
                  "flex items-center justify-between py-3 px-2 rounded-sm text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
                  selected ? "text-brand font-semibold" : "text-secondary hover:bg-subtle hover:text-primary"
                )}
              >
                <span className="text-body-1">
                  {cur.code} ( {cur.name} )
                </span>
                {selected && <Check className="w-icon-s h-icon-s text-brand" aria-hidden="true" />}
              </button>
            );
          })}
        </div>
      </Modal>
    </div>
  );
}

export default ExchangeScreen;
