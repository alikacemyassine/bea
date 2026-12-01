export type AppRoute =
  | "splash"
  | "signin"
  | "signup"
  | "forgot"
  | "change-password"
  | "id-scan"
  | "face-verify"
  | "kyc-docs"
  | "voice-interview"
  | "home"
  | "transfer"
  | "transfer-confirm"
  | "transfer-success"
  | "exchange"
  | "qr-pay"
  | "card-security";

export type TransferMode = "card" | "same-bank" | "other-bank";

export interface BankAccount {
  id: string;
  label: string;
  holderName: string;
  tier: string;
  maskedNumber: string;
  fullDigits: string;
  balance: number;
  currency: string;
  brand: "VISA" | "CIB";
  frozen: boolean;
  dailyLimitDzd: number;
  contactlessEnabled: boolean;
  onlineEnabled: boolean;
}

export interface Beneficiary {
  id: string;
  userId: string;
  name: string;
  initials: string;
  phone: string;
  cardNumber: string;
  bankName: string;
  accent: "coral" | "sky" | "mint" | "amber";
}

export interface PendingTransfer {
  fromAccountId: string;
  fromLabel: string;
  recipientId: string;
  recipientPhone?: string;
  toName: string;
  cardNumber: string;
  mode: TransferMode;
  beneficiaryBank?: string;
  amount: number;
  content: string;
  saveBeneficiary: boolean;
}

export interface TransactionRecord {
  id: string;
  title: string;
  subtitle: string;
  amount: number;
  kind: "debit" | "credit" | "exchange";
  timestamp: string;
  verifiedBy: string;
  txHash?: string;
  challengeId?: string;
}

export interface NotificationItem {
  id: string;
  title: string;
  body: string;
  time: string;
  unread: boolean;
}

export interface IdScanResult {
  frontCaptured: boolean;
  backCaptured: boolean;
  frontPreviewUrl?: string;
  backPreviewUrl?: string;
  nin: string;
  fullName: string;
  dob: string;
  issueDate: string;
  mrzValid: boolean;
  anomalies?: string[];
}

export interface SelfieCaptureResult {
  // Guided UI captures front -> left -> right, while ONLY frontFrameDataUrl is sent to backend
  frontFrameDataUrl?: string;
  frontCompleted: boolean;
  leftCompleted: boolean;
  rightCompleted: boolean;
  livenessScore: number;
  matchConfidence: number;
  verifiedStatus?: string;
  mode?: string;
}

export interface KycDocSlot {
  id: string;
  title: string;
  subtitle: string;
  requiredHint: string;
  file?: File;
  sampleKey?: string;
  fileName?: string;
  fileHash?: string;
  ocrStatus?: "idle" | "processing" | "done" | "error";
  ocrSummary?: string;
  previewSummary?: string;
  status: "pending" | "uploaded";
}

export interface KycDocProcessResponse {
  slot_id: string;
  file_hash: string;
  status: string;
  cached: boolean;
  pages_count: number;
  ocr_chars: number;
  document_flags: string[];
  anomalies_count: number;
}

export interface InterviewQuestionItem {
  id: string;
  category?: string;
  text: string;
  expected_fact?: string;
}

export interface OnboardingAudioClips {
  intro_url: string | null;
  questions: Array<{ id: string; url: string }>;
  acks: Array<{ turn: number; text: string; url: string }>;
}

export interface KycDossierResponse {
  user_id: string;
  kyc_profile: Record<string, unknown>;
  minimum_identity_questions: InterviewQuestionItem[];
  audio_clips: OnboardingAudioClips;
}
