/*
 * Component: MobileShell
 * Responsive iPhone/Android mobile app frame (full edge-to-edge on mobile, centered phone viewport on desktop)
 * Generated: 2026-11-27
 */
import React from "react";
import { ChevronLeft } from "lucide-react";
import { cn } from "../lib/utils";
import { AppRoute } from "../types/bank";
import BeaLogo from "./BeaLogo";

export interface MobileShellProps {
  currentRoute: AppRoute;
  onNavigate?: (route: AppRoute) => void;
  variant?: "blue-full" | "blue-header" | "dark-header" | "white-header" | "white-clean";
  title?: string;
  onBack?: () => void;
  children: React.ReactNode;
}

const BANKING_FLOW_LINKS: Array<{ route: AppRoute; label: string }> = [
  { route: "splash", label: "Splash" },
  { route: "signin", label: "Sign In" },
  { route: "signup", label: "Sign Up" },
  { route: "forgot", label: "Forgot Password" },
  { route: "change-password", label: "Change Password" },
  { route: "home", label: "Home Dashboard" },
  { route: "transfer", label: "Transfer" },
  { route: "qr-pay", label: "QR Pay & Receive" },
  { route: "exchange", label: "Exchange" },
  { route: "card-security", label: "Card & Device Lock" },
];

const ONBOARDING_FLOW_LINKS: Array<{ route: AppRoute; label: string }> = [
  { route: "id-scan", label: "1. ID Scan (Front → Back)" },
  { route: "face-verify", label: "2. Live Selfie (F / L / R)" },
  { route: "kyc-docs", label: "3. KYC Docs (1 by 1)" },
  { route: "voice-interview", label: "4. Voice Interview FR/EN" },
];

export function MobileShell({
  currentRoute,
  onNavigate,
  variant = "white-header",
  title,
  onBack,
  children,
}: MobileShellProps) {
  const isBlueTop = variant === "blue-full" || variant === "blue-header";
  const isDark = variant === "dark-header";

  return (
    <div className="min-h-dvh w-full bg-backdrop flex items-center justify-center sm:p-6 gap-8">
      {/* Subtle Desktop Flow Switcher (hidden on mobile screens so mobile view stays 100% app-only) */}
      {onNavigate && (
        <aside className="hidden lg:flex flex-col gap-3 w-64 p-5 rounded-xl bg-brand-secondary text-inverse shadow-device max-h-full overflow-y-auto no-scrollbar">
          <div className="flex items-center gap-3 pb-3 border-b border-brand">
            <BeaLogo variant="light" className="h-8" />
            <div className="flex flex-col min-w-0">
              <span className="text-heading-4 font-bold tracking-tight truncate">BEA Algérie</span>
              <span className="text-label-2 text-muted truncate">Mobile &amp; AI KYC Preview</span>
            </div>
          </div>

          <span className="text-label-2 font-semibold uppercase tracking-wider text-muted">
            BEA Solution KYC Flow
          </span>
          <nav aria-label="Onboarding switcher" className="flex flex-col gap-1">
            {ONBOARDING_FLOW_LINKS.map((item) => {
              const active = currentRoute === item.route;
              return (
                <button
                  key={item.route}
                  type="button"
                  onClick={() => onNavigate(item.route)}
                  className={cn(
                    "w-full text-left px-3 py-1.5 rounded-sm text-label-1 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inverse",
                    active
                      ? "bg-brand-primary text-inverse border-l-4 border-focus"
                      : "text-inverse opacity-80 hover:bg-brand-track"
                  )}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>

          <span className="text-label-2 font-semibold uppercase tracking-wider text-muted pt-1">
            Mobile Banking
          </span>
          <nav aria-label="Screen switcher" className="flex flex-col gap-1">
            {BANKING_FLOW_LINKS.map((item) => {
              const active =
                currentRoute === item.route ||
                (currentRoute.startsWith("transfer") && item.route === "transfer");
              return (
                <button
                  key={item.route}
                  type="button"
                  onClick={() => onNavigate(item.route)}
                  className={cn(
                    "w-full text-left px-3 py-1.5 rounded-sm text-label-1 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inverse",
                    active
                      ? "bg-brand-primary text-inverse border-l-4 border-focus"
                      : "text-inverse opacity-80 hover:bg-brand-track"
                  )}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>
        </aside>
      )}

      {/* Mobile App Container */}
      <div
        className={cn(
          "relative w-full max-w-phone h-dvh sm:h-phone sm:rounded-2xl overflow-hidden flex flex-col shadow-device",
          isDark
            ? "bg-backdrop text-inverse"
            : variant === "blue-full"
              ? "bg-brand-primary text-inverse"
              : "bg-primary text-primary"
        )}
      >
        {/* App Bar (Back + Title) */}
        {(title || onBack) && variant !== "blue-full" && (
          <header
            className={cn(
              "shrink-0 flex items-center gap-3 px-5 pt-4 pb-3",
              isDark
                ? "bg-backdrop text-inverse"
                : isBlueTop
                  ? "bg-brand-primary text-inverse"
                  : "bg-primary text-primary"
            )}
          >
            {onBack && (
              <button
                type="button"
                onClick={onBack}
                aria-label="Go back"
                className={cn(
                  "p-1 -ml-1 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
                  isDark || isBlueTop
                    ? "hover:bg-brand-track text-inverse"
                    : "hover:bg-brand-soft text-primary"
                )}
              >
                <ChevronLeft className="w-icon-m h-icon-m stroke-icon-m" aria-hidden="true" />
              </button>
            )}
            {title && (
              <div className="flex-1 flex items-center justify-between gap-2 min-w-0">
                <h1 className="text-heading-2 font-semibold tracking-tight truncate">{title}</h1>
                <BeaLogo
                  variant={isDark || isBlueTop ? "light" : "brand"}
                  alt=""
                  className="h-6"
                />
              </div>
            )}
          </header>
        )}

        {/* Screen Body */}
        <div className="flex-1 min-h-0 flex flex-col overflow-y-auto no-scrollbar">{children}</div>

        {/* Bottom Home Indicator Pill */}
        <div
          aria-hidden="true"
          className={cn(
            "shrink-0 flex justify-center py-2",
            isDark
              ? "bg-backdrop"
              : variant === "blue-full"
                ? "bg-brand-primary"
                : "bg-primary"
          )}
        >
          <span
            className={cn(
              "w-32 h-1 rounded-full",
              isDark || variant === "blue-full" ? "bg-primary opacity-40" : "bg-muted"
            )}
          />
        </div>
      </div>
    </div>
  );
}

export default MobileShell;
