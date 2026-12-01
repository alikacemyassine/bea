/*
 * Component: BankCard
 * BEA Algérie World Debit Mastercard matte obsidian design
 */
import React, { forwardRef } from "react";
import { ArrowLeftRight, Lock } from "lucide-react";
import { cn } from "../lib/utils";
import { BankAccount } from "../types/bank";
import { formatMoney } from "../data/mockBank";
import BeaLogo from "./BeaLogo";

export interface BankCardProps extends React.HTMLAttributes<HTMLDivElement> {
  account: BankAccount;
  hideBalance?: boolean;
  onCardClick?: () => void;
  onExchangeClick?: () => void;
}

export const BankCard = forwardRef<HTMLDivElement, BankCardProps>(function BankCard(
  { account, hideBalance = false, onCardClick, onExchangeClick, className, ...rest },
  ref
) {
  return (
    <div ref={ref} className={cn("relative select-none", className)} {...rest}>
      <div
        role={onCardClick ? "button" : undefined}
        tabIndex={onCardClick ? 0 : undefined}
        onClick={onCardClick}
        onKeyDown={(e) => {
          if (onCardClick && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            onCardClick();
          }
        }}
        className={cn(
          "bea-world-debit-card relative overflow-hidden rounded-xl p-5 text-inverse border border-secondary transition-transform duration-150",
          onCardClick &&
            "cursor-pointer hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2"
        )}
      >
        {/* Subtle World Map Continents Watermark matching BEA World Debit Mastercard */}
        <svg
          viewBox="0 0 360 220"
          fill="none"
          aria-hidden="true"
          preserveAspectRatio="xMidYMid slice"
          className="absolute inset-0 w-full h-full pointer-events-none opacity-25"
        >
          {/* Americas */}
          <path
            d="M44 48 L66 44 L80 56 L72 78 L86 92 L78 106 L96 122 L88 158 L76 172 L68 148 L72 120 L58 100 L48 80 L40 62 Z"
            fill="#9BA8BA"
          />
          {/* Europe & North Africa */}
          <path
            d="M150 40 L182 32 L202 42 L196 58 L178 66 L160 66 L148 54 Z"
            fill="#9BA8BA"
          />
          {/* Africa */}
          <path
            d="M148 76 L186 72 L206 90 L214 114 L196 150 L180 166 L168 144 L162 114 L144 96 Z"
            fill="#9BA8BA"
          />
          <ellipse cx="212" cy="146" rx="4" ry="8" fill="#9BA8BA" />
          {/* Asia & Middle East */}
          <path
            d="M198 44 L242 28 L296 34 L322 52 L310 78 L286 96 L262 116 L246 102 L228 112 L212 88 L194 70 Z"
            fill="#9BA8BA"
          />
          {/* SE Asia Islands & Australia */}
          <path
            d="M278 134 L306 130 L318 148 L308 166 L282 162 L274 146 Z"
            fill="#9BA8BA"
          />
          <circle cx="264" cy="118" r="5" fill="#9BA8BA" />
          <circle cx="276" cy="122" r="4" fill="#9BA8BA" />
        </svg>

        <div className="relative z-10 flex flex-col gap-3.5">
          {/* Top Brand Row: BEA Logo + Arabic/French Header | world debit */}
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <BeaLogo variant="light" alt="" className="h-7 w-auto" />
              <div className="flex flex-col min-w-0">
                <span className="text-label-2 font-bold leading-tight text-inverse truncate" dir="rtl">
                  بنك الجزائر الخارجي
                </span>
                <span className="text-label-2 opacity-85 leading-tight text-inverse truncate">
                  Banque Extérieure d&apos;Algérie
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {account.frozen && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-coral text-inverse text-label-2 font-semibold">
                  <Lock className="w-icon-xs h-icon-xs" aria-hidden="true" />
                  Frozen
                </span>
              )}
              {onExchangeClick && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onExchangeClick();
                  }}
                  aria-label="Open currency exchange"
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-brand-primary text-inverse text-label-2 font-medium hover:bg-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                >
                  <ArrowLeftRight className="w-icon-xs h-icon-xs" aria-hidden="true" />
                  FX
                </button>
              )}
              <div className="flex flex-col items-end leading-none opacity-95">
                <span className="text-body-3 font-medium">world</span>
                <span className="text-body-3 font-normal opacity-80">debit</span>
              </div>
            </div>
          </div>

          {/* Middle Row: Arrow + Brushed Silver EMV Chip | Balance */}
          <div className="flex items-center justify-between gap-3 pt-1">
            <div className="flex items-center gap-2">
              <svg viewBox="0 0 12 18" className="w-2.5 h-3.5 text-inverse opacity-90" aria-hidden="true">
                <polygon points="10,1 10,17 1,9" fill="currentColor" />
              </svg>
              <svg viewBox="0 0 46 34" className="w-10 h-7" aria-hidden="true">
                <defs>
                  <linearGradient id="beaChipGrad" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stopColor="#E2E6EC" />
                    <stop offset="50%" stopColor="#B2BAC6" />
                    <stop offset="100%" stopColor="#8C95A4" />
                  </linearGradient>
                </defs>
                <rect x="1" y="1" width="44" height="32" rx="6" fill="url(#beaChipGrad)" stroke="#6B7482" strokeWidth="1.2" />
                <line x1="15" y1="1" x2="15" y2="33" stroke="#5A6370" strokeWidth="1" />
                <line x1="31" y1="1" x2="31" y2="33" stroke="#5A6370" strokeWidth="1" />
                <line x1="1" y1="12" x2="15" y2="12" stroke="#5A6370" strokeWidth="1" />
                <line x1="1" y1="22" x2="15" y2="22" stroke="#5A6370" strokeWidth="1" />
                <line x1="31" y1="12" x2="45" y2="12" stroke="#5A6370" strokeWidth="1" />
                <line x1="31" y1="22" x2="45" y2="22" stroke="#5A6370" strokeWidth="1" />
                <rect x="15" y="10" width="16" height="14" rx="2" fill="none" stroke="#5A6370" strokeWidth="1" />
              </svg>
            </div>

            <div className="text-right">
              <span className="block text-label-2 uppercase tracking-wider opacity-70">{account.tier}</span>
              <span className="text-heading-2 font-semibold tracking-tight">
                {hideBalance ? "••••••" : formatMoney(account.balance, account.currency)}
              </span>
            </div>
          </div>

          {/* Card Number Row */}
          <div className="text-body-1 font-medium tracking-widest opacity-95 pt-0.5">
            {account.maskedNumber}
          </div>

          {/* Bottom Row: Cardholder Name + Expiry | Overlapping Mastercard Emblem */}
          <div className="flex items-end justify-between gap-2 pt-1">
            <div className="flex flex-col gap-1 min-w-0">
              <div className="flex items-center gap-2 opacity-85">
                <div className="flex flex-col text-label-2 leading-none opacity-75">
                  <span>EXPIRE</span>
                  <span>A FIN</span>
                </div>
                <span className="text-body-3 font-medium tracking-wider">12/28</span>
              </div>
              <span className="text-body-2 font-medium tracking-wider uppercase truncate opacity-95">
                {account.holderName}
              </span>
            </div>

            <div className="flex flex-col items-center shrink-0">
              <svg viewBox="0 0 60 36" className="w-12 h-7" aria-hidden="true">
                <circle cx="21" cy="18" r="14" fill="#EB001B" />
                <circle cx="39" cy="18" r="14" fill="#F79E1B" fillOpacity="0.92" />
                <path
                  d="M30 7.2 A14 14 0 0 1 30 28.8 A14 14 0 0 1 30 7.2 Z"
                  fill="#FF5F00"
                />
              </svg>
              <span className="text-label-2 font-semibold tracking-tight text-inverse opacity-95 -mt-0.5">
                mastercard.
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
});

export default BankCard;
