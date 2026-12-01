/*
 * Component: Illustrations
 * Figma source: Splash, Sign in, Sign up, Change password #2, Transfer #5 Success, Exchange #1 PNGs
 * All fills/strokes bind strictly to CSS design tokens in tokens/tokens.css
 * Generated: 2026-11-27
 */
import { cn } from "../lib/utils";
import BeaLogo from "./BeaLogo";

export function SplashBankEmblem({ className }: { className?: string }) {
  return (
    <div className={cn("inline-flex flex-col items-center gap-3", className)}>
      <BeaLogo variant="light" alt="BEA Algérie logo" className="h-20" />
      <span className="text-display-1 font-bold text-inverse tracking-tight">BEA Algérie</span>
    </div>
  );
}

export function SignInLockIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 220 180" fill="none" aria-hidden="true" className={cn("w-48 h-40", className)}>
      <circle cx="110" cy="94" r="62" fill="var(--colors-brand-halo)" />
      {/* Floating accent dots from Sign in.png */}
      <circle cx="88" cy="18" r="5" fill="var(--colors-brand-primary)" />
      <circle cx="182" cy="48" r="10" fill="var(--colors-accent-coral)" />
      <circle cx="34" cy="74" r="4" fill="var(--colors-accent-mint)" />
      <circle cx="166" cy="142" r="4" fill="var(--colors-accent-sky)" />
      <circle cx="62" cy="136" r="8" fill="var(--colors-accent-amber)" />
      {/* Padlock */}
      <path
        d="M93 78V66C93 56.6 100.6 49 110 49C119.4 49 127 56.6 127 66V78"
        stroke="var(--colors-brand-primary)"
        strokeWidth="7"
        strokeLinecap="round"
      />
      <rect x="85" y="76" width="50" height="40" rx="8" fill="var(--colors-brand-primary)" />
      <circle cx="110" cy="93" r="5.5" stroke="var(--colors-base-white)" strokeWidth="2.5" />
      <path d="M110 98.5V105" stroke="var(--colors-base-white)" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
}

export function SignUpPhoneIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 220 180" fill="none" aria-hidden="true" className={cn("w-48 h-40", className)}>
      <circle cx="110" cy="94" r="62" fill="var(--colors-brand-halo)" />
      <circle cx="88" cy="18" r="5" fill="var(--colors-brand-primary)" />
      <circle cx="182" cy="48" r="10" fill="var(--colors-accent-coral)" />
      <circle cx="34" cy="74" r="4" fill="var(--colors-accent-mint)" />
      <circle cx="166" cy="142" r="4" fill="var(--colors-accent-sky)" />
      <circle cx="62" cy="136" r="8" fill="var(--colors-accent-amber)" />
      {/* Smartphone */}
      <rect x="86" y="48" width="48" height="86" rx="8" fill="var(--colors-base-white)" />
      <rect x="89" y="51" width="42" height="80" rx="6" fill="var(--colors-brand-primary)" />
      <rect x="103" y="51" width="14" height="4" rx="2" fill="var(--colors-base-white)" />
      {/* User badge inside screen */}
      <circle cx="110" cy="84" r="6.5" stroke="var(--colors-base-white)" strokeWidth="2" />
      <path
        d="M99 102C99 96.5 103.5 93 110 93C116.5 93 121 96.5 121 102"
        stroke="var(--colors-base-white)"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <circle cx="96" cy="94" r="4.5" fill="var(--colors-brand-primary)" stroke="var(--colors-base-white)" strokeWidth="1.5" />
      <path d="M94 94L95.5 95.5L98 93" stroke="var(--colors-base-white)" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export function PasswordSuccessIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 280 180" fill="none" aria-hidden="true" className={cn("w-64 h-44", className)}>
      <ellipse cx="140" cy="156" rx="115" ry="18" fill="var(--colors-brand-soft)" />
      {/* Leaves */}
      <path d="M72 146C44 134 32 108 42 84C62 94 74 118 72 146Z" fill="var(--colors-accent-mint)" />
      <path d="M214 146C240 130 248 102 238 80C218 92 208 118 214 146Z" fill="var(--colors-accent-mint)" />
      {/* Phone */}
      <rect x="78" y="24" width="64" height="122" rx="12" fill="var(--colors-brand-primary)" />
      <rect x="83" y="30" width="54" height="110" rx="8" fill="var(--colors-base-white)" />
      <circle cx="110" cy="84" r="14" fill="var(--colors-brand-primary)" />
      <path d="M104 84L108.5 88.5L116 79" stroke="var(--colors-base-white)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
      {/* Shield + Lock + Key */}
      <path
        d="M158 58L182 66V90C182 106 171 118 158 123C145 118 134 106 134 90V66L158 58Z"
        fill="var(--colors-brand-primary)"
      />
      <rect x="194" y="114" width="28" height="24" rx="5" fill="var(--colors-accent-amber)" />
      <path d="M201 114V108C201 104 204 101 208 101C212 101 215 104 215 108V114" stroke="var(--colors-accent-amber)" strokeWidth="3" />
      <circle cx="100" cy="158" r="8" stroke="var(--colors-accent-amber)" strokeWidth="3" />
      <path d="M108 158H132M122 158V163M128 158V163" stroke="var(--colors-accent-amber)" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function TransferSuccessIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 280 180" fill="none" aria-hidden="true" className={cn("w-64 h-44", className)}>
      <ellipse cx="140" cy="154" rx="115" ry="20" fill="var(--colors-brand-soft)" />
      {/* Leaves */}
      <path d="M56 132C36 118 32 94 42 78C56 88 64 110 56 132Z" fill="var(--colors-accent-mint)" />
      <path d="M224 132C244 118 248 94 238 78C224 88 216 110 224 132Z" fill="var(--colors-accent-mint)" />
      {/* Wallet + Coins */}
      <rect x="64" y="76" width="60" height="44" rx="8" fill="var(--colors-brand-primary)" />
      <circle cx="88" cy="76" r="12" fill="var(--colors-accent-amber)" />
      <circle cx="88" cy="76" r="8" fill="var(--colors-accent-gold)" />
      <circle cx="62" cy="128" r="11" fill="var(--colors-accent-amber)" />
      <circle cx="62" cy="128" r="7" fill="var(--colors-accent-gold)" />
      {/* Smartphone */}
      <rect x="172" y="34" width="54" height="98" rx="10" fill="var(--colors-brand-primary)" />
      <rect x="176" y="39" width="46" height="88" rx="7" fill="var(--colors-base-white)" />
      <circle cx="199" cy="76" r="14" fill="var(--colors-accent-amber)" />
      <circle cx="199" cy="76" r="10" fill="var(--colors-accent-gold)" />
      {/* Joyful figure */}
      <circle cx="146" cy="54" r="14" fill="var(--colors-accent-amber)" />
      <circle cx="146" cy="54" r="10" fill="var(--colors-accent-gold)" />
      <circle cx="146" cy="74" r="5" fill="var(--colors-fg-primary)" />
      <rect x="140" y="80" width="12" height="22" rx="4" fill="var(--colors-accent-coral)" />
      <path d="M140 84L132 64M152 84L160 64" stroke="var(--colors-accent-coral)" strokeWidth="4" strokeLinecap="round" />
      <path d="M143 102V138M149 102L158 134" stroke="var(--colors-brand-primary)" strokeWidth="5" strokeLinecap="round" />
    </svg>
  );
}

export function ExchangeIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 280 156" fill="none" aria-hidden="true" className={cn("w-64 h-36", className)}>
      {/* Big smartphone */}
      <rect x="100" y="14" width="76" height="128" rx="12" fill="var(--colors-brand-primary)" />
      <rect x="105" y="20" width="66" height="116" rx="8" fill="var(--colors-base-white)" />
      <circle cx="138" cy="56" r="14" fill="var(--colors-accent-amber)" />
      <circle cx="138" cy="56" r="10" fill="var(--colors-accent-gold)" />
      <circle cx="138" cy="100" r="14" fill="var(--colors-accent-amber)" />
      <circle cx="138" cy="100" r="10" fill="var(--colors-accent-gold)" />
      {/* Left figure holding £ coin */}
      <circle cx="66" cy="74" r="13" fill="var(--colors-accent-gold)" />
      <rect x="34" y="68" width="16" height="26" rx="4" fill="var(--colors-brand-primary)" />
      <path d="M38 94L32 138M46 94L52 138" stroke="var(--colors-brand-muted)" strokeWidth="6" strokeLinecap="round" />
      {/* Right figure raising $ coin */}
      <circle cx="228" cy="40" r="14" fill="var(--colors-accent-amber)" />
      <circle cx="228" cy="40" r="10" fill="var(--colors-accent-gold)" />
      <rect x="220" y="68" width="16" height="26" rx="4" fill="var(--colors-accent-coral)" />
      <path d="M224 94L220 138M232 94L244 134" stroke="var(--colors-brand-primary)" strokeWidth="6" strokeLinecap="round" />
      <path d="M220 72L216 52M236 72L240 52" stroke="var(--colors-accent-coral)" strokeWidth="4" strokeLinecap="round" />
    </svg>
  );
}

export function FingerprintIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" fill="none" aria-hidden="true" className={cn("w-14 h-14 text-brand", className)}>
      <path d="M32 12C20.95 12 12 20.95 12 32" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <path d="M52 32C52 20.95 43.05 12 32 12" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <path d="M18 42C16.7 39 16 35.6 16 32C16 23.16 23.16 16 32 16C40.84 16 48 23.16 48 32C48 37.5 46.5 42.5 43.8 46.5" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <path d="M22 48C20.7 44 20 38.2 20 32C20 25.37 25.37 20 32 20C38.63 20 44 25.37 44 32C44 39.2 41.5 45.2 38 49.5" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <path d="M27 51C25 46 24 39.5 24 32C24 27.58 27.58 24 32 24C36.42 24 40 27.58 40 32C40 38.5 38.2 44.5 34 50.5" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <path d="M32 28V38C32 43 30.5 47.5 28 51.5" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function FaceIdIcon({ active = false, className }: { active?: boolean; className?: string }) {
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      className={cn(
        "w-12 h-12 transition-colors duration-200",
        active ? "text-brand" : "text-muted",
        className
      )}
    >
      <path d="M20 10H14C11.79 10 10 11.79 10 14V20" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M44 10H50C52.21 10 54 11.79 54 14V20" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M20 54H14C11.79 54 10 52.21 10 50V44" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M44 54H50C52.21 54 54 52.21 54 50V44" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M23 24V28" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M41 24V28" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M32 23V35H29" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M23 41C25.5 44 28.5 45.5 32 45.5C35.5 45.5 38.5 44 41 41" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
    </svg>
  );
}
