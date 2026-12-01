import { BankAccount, Beneficiary, KycDocSlot, NotificationItem, TransactionRecord } from "../types/bank";

export const INITIAL_KYC_DOCUMENTS: KycDocSlot[] = [
  {
    id: "residence",
    title: "Certificat de Résidence (APC)",
    subtitle: "Document 1 of 5 · Official Commune Proof",
    requiredHint: "Clear photo or PDF showing full name & current Algerian street address.",
    status: "pending",
  },
  {
    id: "birth_s12",
    title: "Extrait de Naissance (S12)",
    subtitle: "Document 2 of 5 · Civil Registry Act",
    requiredHint: "Special birth certificate (S12) matching CNIBE date & place of birth.",
    status: "pending",
  },
  {
    id: "sonelgaz",
    title: "Facture Sonelgaz / SEAAL",
    subtitle: "Document 3 of 5 · Recent Utility Bill (< 3 months)",
    requiredHint: "Electricity, gas, or water bill confirming household address in Algeria.",
    status: "pending",
  },
  {
    id: "work_payslip",
    title: "Attestation de Travail & Fiche de Paie",
    subtitle: "Document 4 of 5 · Employment & Income (DZD)",
    requiredHint: "Current employer certificate and recent monthly salary slip in DZD.",
    status: "pending",
  },
  {
    id: "kyc_form",
    title: "Formulaire KYC BEA Algérie",
    subtitle: "Document 5 of 5 · Signed Bank Declaration",
    requiredHint: "Completed BEA Algérie account opening & source-of-funds declaration.",
    status: "pending",
  },
];

export const INITIAL_ACCOUNTS: BankAccount[] = [
  {
    id: "acc_cib_gold",
    label: "CIB **** **** **** 9018",
    holderName: "Karim Benali",
    tier: "BEA CIB Gold",
    maskedNumber: "6280  ••••  ••••  9018",
    fullDigits: "6280881034219018",
    balance: 450000,
    currency: "DZD",
    brand: "CIB",
    frozen: false,
    dailyLimitDzd: 100000,
    contactlessEnabled: true,
    onlineEnabled: true,
  },
  {
    id: "acc_bea_checking",
    label: "BEA Compte **** **** 1234",
    holderName: "Karim Benali",
    tier: "BEA Épargne DZD",
    maskedNumber: "6280  ••••  ••••  1234",
    fullDigits: "6280440099111234",
    balance: 1250000,
    currency: "DZD",
    brand: "CIB",
    frozen: false,
    dailyLimitDzd: 150000,
    contactlessEnabled: true,
    onlineEnabled: true,
  },
  {
    id: "acc_visa_intl",
    label: "VISA **** **** **** 6789",
    holderName: "Karim Benali",
    tier: "BEA Devises DZD/EUR",
    maskedNumber: "4756  ••••  ••••  6789",
    fullDigits: "4756098812346789",
    balance: 320000,
    currency: "DZD",
    brand: "VISA",
    frozen: false,
    dailyLimitDzd: 80000,
    contactlessEnabled: true,
    onlineEnabled: false,
  },
];

export const INITIAL_BENEFICIARIES: Beneficiary[] = [
  {
    id: "ben_amine",
    userId: "bea_amine",
    name: "Amine",
    initials: "AM",
    phone: "0559000001",
    cardNumber: "6280001234567891",
    bankName: "BEA Algérie",
    accent: "mint",
  },
  {
    id: "ben_yasmine",
    userId: "bea_yasmine",
    name: "Yasmine",
    initials: "YK",
    phone: "0559000002",
    cardNumber: "6280009876543210",
    bankName: "BNA Algérie",
    accent: "sky",
  },
  {
    id: "ben_meriem",
    userId: "bea_meriem",
    name: "Meriem",
    initials: "MB",
    phone: "0559000003",
    cardNumber: "6280005511223344",
    bankName: "CPA Banque",
    accent: "coral",
  },
];

export const INITIAL_NOTIFICATIONS: NotificationItem[] = [
  {
    id: "n1",
    title: "BEA Digital ID Active",
    body: "Identité biométrique ArcFace validée pour les paiements DZD.",
    time: "2m ago",
    unread: true,
  },
  {
    id: "n2",
    title: "Virement Salaire Reçu",
    body: "+185,000 DZD de El Djazair Tech Solutions.",
    time: "2h ago",
    unread: true,
  },
  {
    id: "n3",
    title: "Taux de Change : EUR / DZD",
    body: "Cours officiel BEA mis à jour : 1 EUR = 146.80 DZD.",
    time: "Yesterday",
    unread: false,
  },
];

export const INITIAL_TRANSACTIONS: TransactionRecord[] = [
  {
    id: "tx_101",
    title: "El Djazair Tech Solutions",
    subtitle: "Domiciliation salaire mensuel",
    amount: 185000,
    kind: "credit",
    timestamp: "Today, 08:40",
    verifiedBy: "Face ID",
  },
  {
    id: "tx_102",
    title: "Sonelgaz Alger Centre",
    subtitle: "Facture Électricité & Gaz",
    amount: 6840,
    kind: "debit",
    timestamp: "Yesterday, 17:15",
    verifiedBy: "OTP",
  },
];

export interface CurrencyRateItem {
  code: string;
  symbol: string;
  name: string;
  rateFromDzd: number;
}

export const CURRENCIES: CurrencyRateItem[] = [
  { code: "DZD", symbol: "DZD", name: "Dinar Algérien", rateFromDzd: 1 },
  { code: "EUR", symbol: "€", name: "Euro", rateFromDzd: 1 / 146.8 },
  { code: "USD", symbol: "$", name: "Dollar Américain", rateFromDzd: 1 / 135.4 },
  { code: "GBP", symbol: "£", name: "Livre Sterling", rateFromDzd: 1 / 171.2 },
  { code: "TND", symbol: "DT", name: "Dinar Tunisien", rateFromDzd: 1 / 43.2 },
  { code: "MAD", symbol: "DH", name: "Dirham Marocain", rateFromDzd: 1 / 13.6 },
  { code: "AED", symbol: "AED", name: "Dirham Émirati", rateFromDzd: 1 / 36.8 },
];

export function formatMoney(amount: number, currency = "DZD"): string {
  const formatted = amount.toLocaleString("en-US", {
    minimumFractionDigits: amount % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  });
  if (currency === "DZD") return `${formatted} DZD`;
  const found = CURRENCIES.find((c) => c.code === currency);
  const sym = found ? found.symbol : currency;
  return `${sym}${formatted}`;
}

export function numberToWordsDzd(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "";
  const whole = Math.floor(value);
  const ones = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
  const teens = [
    "ten", "eleven", "twelve", "thirteen", "fourteen",
    "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
  ];
  const tens = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];

  const underThousand = (n: number): string => {
    const parts: string[] = [];
    if (n >= 100) {
      parts.push(`${ones[Math.floor(n / 100)]} hundred`);
      n %= 100;
    }
    if (n >= 20) {
      parts.push(`${tens[Math.floor(n / 10)]}${n % 10 ? " " + ones[n % 10] : ""}`);
    } else if (n >= 10) {
      parts.push(teens[n - 10]);
    } else if (n > 0) {
      parts.push(ones[n]);
    }
    return parts.join(" ");
  };

  if (whole >= 1_000_000) {
    return `${whole.toLocaleString("en-US")} dinars algériens (DZD)`;
  }

  let out = "";
  if (whole >= 1000) {
    out += `${underThousand(Math.floor(whole / 1000))} thousand`;
    if (whole % 1000) out += ` ${underThousand(whole % 1000)}`;
  } else {
    out = underThousand(whole);
  }
  if (!out) return "";
  return `${out.charAt(0).toUpperCase()}${out.slice(1)} Algerian ${whole === 1 ? "dinar" : "dinars"} (DZD)`;
}
