import {
  InterviewQuestionItem,
  KycDocProcessResponse,
  KycDossierResponse,
} from "../types/bank";

const TOKEN_STORAGE_KEY = "bea_session_token";
const PHONE_STORAGE_KEY = "bea_user_phone";

export function normalizeDzPhone(raw: string): string {
  const digits = raw.replace(/\D/g, "");
  if (digits.startsWith("213") && digits.length >= 12) {
    return "0" + digits.slice(3);
  }
  return digits || raw.trim();
}

export function getSessionToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setSessionToken(token: string | null): void {
  try {
    if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage limits
  }
}

export function getStoredPhone(): string {
  try {
    return window.localStorage.getItem(PHONE_STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setStoredPhone(phone: string): void {
  try {
    if (phone) window.localStorage.setItem(PHONE_STORAGE_KEY, phone);
    else window.localStorage.removeItem(PHONE_STORAGE_KEY);
  } catch {
    // ignore
  }
}

function extractApiError(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== "object") return fallback;
  const rec = payload as Record<string, unknown>;
  const detail = rec.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as Record<string, unknown>;
    return String(first.msg || first.type || fallback);
  }
  if (detail && typeof detail === "object") {
    const dObj = detail as Record<string, unknown>;
    if (typeof dObj.reason === "string") return dObj.reason;
    if (typeof dObj.status === "string") return `Verification rejected (${dObj.status})`;
    return JSON.stringify(detail);
  }
  return fallback;
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getSessionToken();
  const headers = new Headers(init.headers);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, { ...init, headers });
  const text = await resp.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }

  if (!resp.ok) {
    throw new Error(extractApiError(parsed, `HTTP ${resp.status}: ${resp.statusText}`));
  }
  return parsed as T;
}

export const authApi = {
  register: (body: { full_name: string; phone: string; pin: string; preferred_lang?: string }) =>
    apiFetch<{
      user_id: string;
      full_name: string;
      digital_id_status: string;
      session_token: string;
      initial_balance_dzd: number;
    }>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({
        ...body,
        phone: normalizeDzPhone(body.phone),
        preferred_lang: body.preferred_lang ?? "fr",
      }),
    }),

  loginPin: (body: { phone: string; pin: string; require_2fa?: boolean }) =>
    apiFetch<{
      requires_2fa?: boolean;
      challenge_id?: string;
      first_factor?: "pin" | "ai_face";
      face_enrolled?: boolean;
      demo_otp?: string;
      user_id: string;
      full_name: string;
      auth_method?: string;
      digital_id_status: string;
      session_token: string | null;
    }>("/api/v1/auth/login/pin", {
      method: "POST",
      body: JSON.stringify({
        phone: normalizeDzPhone(body.phone),
        pin: body.pin,
        require_2fa: body.require_2fa ?? false,
      }),
    }),

  loginFace: (body: { phone: string; frames_b64: string[]; require_2fa?: boolean }) =>
    apiFetch<{
      requires_2fa?: boolean;
      challenge_id?: string;
      first_factor?: "pin" | "ai_face";
      face_enrolled?: boolean;
      demo_otp?: string;
      user_id: string;
      full_name: string;
      auth_method?: string;
      biometric_score: number;
      liveness_score: number;
      digital_id_status: string;
      session_token: string | null;
    }>("/api/v1/auth/login/face", {
      method: "POST",
      body: JSON.stringify({
        phone: normalizeDzPhone(body.phone),
        frames_b64: body.frames_b64,
        require_2fa: body.require_2fa ?? false,
      }),
    }),

  verifyLogin2FA: (body: {
    challenge_id: string;
    method: "otp" | "face";
    otp_code?: string;
    frames_b64?: string[];
  }) =>
    apiFetch<{
      user_id: string;
      full_name: string;
      auth_method: string;
      biometric_score?: number | null;
      liveness_score?: number | null;
      digital_id_status: string;
      session_token: string;
    }>("/api/v1/auth/login/2fa/verify", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  resendLogin2FA: (challengeId: string) =>
    apiFetch<{
      challenge_id: string;
      demo_otp: string;
      expires_at: string;
      message: string;
    }>("/api/v1/auth/login/2fa/resend", {
      method: "POST",
      body: JSON.stringify({ challenge_id: challengeId }),
    }),

  resetPin: (body: { phone: string; verification_code: string; new_pin: string }) =>
    apiFetch<{ status: string; message: string }>("/api/v1/auth/reset-pin", {
      method: "POST",
      body: JSON.stringify({ ...body, phone: normalizeDzPhone(body.phone) }),
    }),

  deactivateDevice: () =>
    apiFetch<{ user_id: string; is_locked: boolean; card_frozen: boolean; message: string }>(
      "/api/v1/auth/devices/deactivate",
      { method: "POST" }
    ),
};

export const onboardingApi = {
  getSampleAsset: (assetKey: "id_front" | "id_back" | "selfie") =>
    apiFetch<{ asset_key: string; filename: string; data_url: string }>(
      `/api/v1/onboarding/sample-asset/${assetKey}`
    ),

  checkFrame: async (mode: "card" | "selfie" | "face", side: string, dataUrl: string) => {
    const blob = await (await fetch(dataUrl)).blob();
    const fd = new FormData();
    fd.append("mode", mode);
    fd.append("side", side);
    fd.append("frame", blob, `${mode}_${side}.jpg`);
    return apiFetch<{
      passed: boolean;
      face_found?: boolean;
      card_found?: boolean;
      metrics?: Record<string, number | null>;
      messages?: string[];
    }>("/api/v1/mobile-demo/check-frame", {
      method: "POST",
      body: fd,
    });
  },

  submitIdCard: (body: { front_b64: string; back_b64: string; allow_full_frame?: boolean }) =>
    apiFetch<{
      user_id: string;
      card_looks_authentic: boolean;
      extracted: {
        full_name_latin: string | null;
        full_name_arabic: string | null;
        nin: string | null;
        nin_format_valid: boolean | null;
        date_of_birth: string | null;
        issue_date: string | null;
        expiry_date: string | null;
        mrz_valid: boolean | null;
        anomalies: string[];
      };
    }>("/api/v1/onboarding/id-card", {
      method: "POST",
      body: JSON.stringify({ allow_full_frame: true, ...body }),
    }),

  submitFaceMatch: (body: { selfie_frames_b64: string[]; anti_spoofing?: boolean }) =>
    apiFetch<{
      user_id: string;
      verified_status: string;
      mode: string;
      liveness_passed: boolean;
      liveness_score: number;
      cosine_similarity: number;
      cosine_distance: number;
      age_metadata?: { regime?: string };
    }>("/api/v1/onboarding/face-match", {
      method: "POST",
      body: JSON.stringify({ anti_spoofing: true, ...body }),
    }),

  processSingleKycDoc: (params: {
    slotId: string;
    file?: File;
    sampleKey?: string;
  }) => {
    const fd = new FormData();
    fd.append("slot_id", params.slotId);
    if (params.file) {
      fd.append("file", params.file, params.file.name);
    } else if (params.sampleKey) {
      fd.append("sample_key", params.sampleKey);
    }
    return apiFetch<KycDocProcessResponse>("/api/v1/onboarding/kyc-doc/process", {
      method: "POST",
      body: fd,
    });
  },

  uploadKycDossier: (params: {
    files: File[];
    sampleKeys: string[];
    cachedHashes?: string[];
    declaredAddress: string;
    lang: "fr" | "en";
  }) => {
    const fd = new FormData();
    for (const f of params.files) {
      fd.append("files", f, f.name);
    }
    fd.append("sample_keys", params.sampleKeys.join(","));
    if (params.cachedHashes && params.cachedHashes.length > 0) {
      fd.append("cached_hashes", params.cachedHashes.join(","));
    }
    fd.append("declared_address", params.declaredAddress);
    fd.append("lang", params.lang);
    return apiFetch<KycDossierResponse>("/api/v1/onboarding/kyc-dossier/upload", {
      method: "POST",
      body: fd,
    });
  },

  fetchProtectedAudioBlobUrl: async (clipUrl: string): Promise<string> => {
    const token = getSessionToken();
    const resp = await fetch(clipUrl, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) throw new Error(`Audio HTTP ${resp.status}`);
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  },

  transcribeSpeech: (params: {
    wavBlob: Blob;
    language: "fr" | "en";
    engine?: string;
    context?: string;
  }) => {
    const fd = new FormData();
    fd.append("audio", params.wavBlob, "interview_reply.wav");
    fd.append("language", params.language);
    fd.append("engine", params.engine ?? "auto");
    if (params.context) fd.append("context", params.context);
    return apiFetch<{
      text: string;
      language: string;
      language_probability: number;
      duration_sec: number;
      engine_used?: string;
    }>("/api/v1/mobile-demo/stt/transcribe", {
      method: "POST",
      body: fd,
    });
  },

  submitInterviewExpression: (turnId: string, framesB64: string[]) =>
    apiFetch<{
      turn_id: string;
      dominant_emotion: string;
      emotion_distribution: Record<string, number>;
      stress_ratio: number;
      stress_level: "low" | "moderate" | "high" | "unavailable";
      face_presence_ratio: number;
      sample_count: number;
      total_frames: number;
    }>("/api/v1/onboarding/interview-expression", {
      method: "POST",
      body: JSON.stringify({ turn_id: turnId, frames_b64: framesB64 }),
    }),

  submitTruthCheck: (answers: string[], turnExpressions?: Record<string, unknown>) =>
    apiFetch<{
      digital_id_status: string;
      report: {
        verdict: string;
        confidence_score?: number;
        overall_score?: number;
        truth_score?: number;
        summary?: string;
        reasons?: string[];
        anomalies?: string[];
        identity_qa_assessment?: Record<string, unknown>;
      };
      interview_analysis?: Record<string, unknown>;
    }>("/api/v1/onboarding/truth-check", {
      method: "POST",
      body: JSON.stringify({ answers, turn_expressions: turnExpressions ?? null }),
    }),

  getStatus: () =>
    apiFetch<{
      user_id: string;
      digital_id_status: string;
      steps_completed: number;
      id_confirmed?: boolean;
      face_confirmed?: boolean;
      kyc_confirmed?: boolean;
      next_step?: string;
      id_summary?: {
        full_name?: string;
        nin?: string | null;
        date_of_birth?: string | null;
        mrz_valid?: boolean;
      } | null;
      verdict?: string | null;
      questions?: InterviewQuestionItem[];
    }>("/api/v1/onboarding/status"),
};

export const biometricApi = {
  createChallenge: (body: { recipient_id: string; amount_dzd: number; tx_type: string }) =>
    apiFetch<{
      challenge_id: string;
      nonce: string;
      tx_hash: string;
      active_cue: string;
      expires_at: string;
    }>("/api/v1/biometric/challenge", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  verifyChallenge: (body: { challenge_id: string; nonce: string; frames_b64: string[] }) =>
    apiFetch<{
      verified: boolean;
      tx_auth_token: string;
      biometric_score: number;
      liveness_score: number;
    }>("/api/v1/biometric/verify", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};

export const walletApi = {
  getBalance: () =>
    apiFetch<{
      user_id: string;
      full_name: string;
      currency: string;
      balance_dzd: number;
      daily_limit_dzd: number;
      daily_spent_dzd: number;
      card_frozen: boolean;
      digital_id_status: string;
      updated_at: string;
    }>("/api/v1/wallet/balance"),

  listTransactions: (limit = 30) =>
    apiFetch<{
      user_id: string;
      count: number;
      transactions: Array<{
        tx_id: string;
        sender_id: string;
        recipient_id: string;
        amount_dzd: number;
        tx_type: string;
        auth_method: string;
        direction: "DEBIT" | "CREDIT";
        receipt: Record<string, unknown>;
        created_at: string;
      }>;
      notifications: Array<{ tx_id: string; message: string; timestamp: string }>;
    }>(`/api/v1/wallet/transactions?limit=${limit}`),

  getDirectory: () =>
    apiFetch<{
      recipients: Array<{
        user_id: string;
        full_name: string;
        phone: string;
        digital_id_status: string;
      }>;
    }>("/api/v1/wallet/directory"),

  updateCardControls: (body: { card_frozen?: boolean; daily_limit_dzd?: number }) =>
    apiFetch<{
      user_id: string;
      card_frozen: boolean;
      daily_limit_dzd: number;
      notification: string;
    }>("/api/v1/wallet/card-controls", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  exchangeCurrency: (body: {
    from_currency: string;
    to_currency: string;
    amount: number;
    converted_amount: number;
    rate: number;
  }) =>
    apiFetch<{
      status: string;
      tx_id: string;
      balance_dzd: number;
      receipt: Record<string, unknown>;
    }>("/api/v1/wallet/exchange", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};

export const paymentsApi = {
  getReceiveQr: (amountDzd?: number) =>
    apiFetch<{
      qr_payload: {
        scheme: string;
        recipient_id: string;
        recipient_name: string;
        currency: string;
        amount_dzd: number | null;
      };
      qr_string: string;
    }>(`/api/v1/payments/qr/receive${amountDzd && amountDzd > 0 ? `?amount_dzd=${amountDzd}` : ""}`),

  payQr: (body: {
    recipient_id: string;
    amount_dzd: number;
    tx_auth_token: string;
    otp_code?: string;
    note?: string;
  }) =>
    apiFetch<{
      status: string;
      tx_id: string;
      balance_dzd: number;
      receipt: Record<string, unknown>;
      notification: string;
    }>("/api/v1/payments/qr/pay", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  transferP2P: (body: {
    recipient_id?: string;
    recipient_phone?: string;
    amount_dzd: number;
    tx_auth_token: string;
    otp_code?: string;
    note?: string;
  }) =>
    apiFetch<{
      status: string;
      tx_id: string;
      balance_dzd: number;
      receipt: Record<string, unknown>;
      notification: string;
    }>("/api/v1/payments/p2p", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};


// ---------------------------------------------------------------------------
// Enterprise Compliance Admin API Client (Role-Separated Bearer Token)
// ---------------------------------------------------------------------------
const ADMIN_TOKEN_KEY = "bea_admin_token";

export function getAdminToken(): string | null {
  try {
    return localStorage.getItem(ADMIN_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAdminToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(ADMIN_TOKEN_KEY, token);
    } else {
      localStorage.removeItem(ADMIN_TOKEN_KEY);
    }
  } catch {
    // ignore storage failures
  }
}

function resolveApiBase(): string {
  try {
    const envBase = (import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL;
    return envBase ? envBase.replace(/\/+$/, "") : "";
  } catch {
    return "";
  }
}

async function adminFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getAdminToken();
  const headers = new Headers(init.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(`${resolveApiBase()}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      detail = errJson?.detail || errJson?.message || detail;
    } catch {
      // keep status text
    }
    if (res.status === 401 || res.status === 403) {
      if (path !== "/api/v1/admin/login") {
        setAdminToken(null);
      }
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function fetchAdminImageBlobUrl(path: string): Promise<string> {
  const token = getAdminToken();
  const headers = new Headers();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(`${resolveApiBase()}${path}`, { headers });
  if (!res.ok) {
    throw new Error(`Image fetch failed (${res.status})`);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export interface AdminStatsResponse {
  admin_id: string;
  total_users: number;
  active_count: number;
  manual_review_count: number;
  pending_count: number;
  rejected_count: number;
  locked_count: number;
  frozen_count: number;
  total_balance_dzd: number;
  avg_confidence_score: number;
  tx_count_24h: number;
  tx_volume_24h_dzd: number;
  documents_count: number;
  audit_logs_count: number;
}

export interface AdminUserSummary {
  user_id: string;
  full_name: string;
  phone: string;
  nin: string | null;
  digital_id_status: string;
  verdict: string | null;
  is_locked: boolean;
  card_frozen: boolean;
  device_id: string | null;
  daily_limit_dzd: number;
  balance_dzd: number;
  preferred_lang: string;
  confidence_score: number | null;
  face_match_status: string | null;
  cosine_similarity: number | null;
  stress_level: string | null;
  documents_count: number;
  tx_count: number;
  created_at: string;
  onboarding_updated_at: string | null;
}

export interface AdminKycDocument {
  doc_id: string;
  user_id: string;
  slot_id: string;
  doc_type: string;
  file_name: string;
  file_hash: string;
  pages_count: number;
  page_urls: string[];
  ocr_raw_text: string;
  extracted_fields: Record<string, unknown>;
  document_flags: string[];
  anomalies: string[];
  authentic: boolean;
  ocr_confidence: number;
  created_at: string;
}

export interface AdminAuditEntry {
  log_id: string;
  admin_id: string;
  target_user_id: string;
  full_name?: string;
  phone?: string;
  action: string;
  previous_state: Record<string, unknown> | null;
  new_state: Record<string, unknown> | null;
  reason: string;
  created_at: string;
}

export interface AdminTransactionEntry {
  tx_id: string;
  user_id: string;
  tx_type: string;
  direction: string;
  counterparty: string;
  amount_dzd: number;
  currency: string;
  note: string | null;
  biometric_verified: number;
  otp_verified: number;
  status: string;
  created_at: string;
  receipt: Record<string, unknown> | null;
}

export interface AdminUserDetailResponse {
  user: {
    user_id: string;
    full_name: string;
    phone: string;
    digital_id_status: string;
    device_id: string | null;
    is_locked: boolean;
    card_frozen: boolean;
    daily_limit_dzd: number;
    preferred_lang: string;
    created_at: string;
  };
  wallet: {
    balance_dzd: number;
    updated_at: string | null;
  };
  onboarding: {
    verdict: string | null;
    updated_at: string | null;
    id_card: Record<string, unknown> | null;
    biometric: Record<string, unknown> | null;
    kyc_profile: Record<string, unknown> | null;
    questions: Array<{ id?: string; category?: string; text?: string; ground_truth_hint?: string }>;
    report: Record<string, unknown> | null;
    interview_analysis: Record<string, unknown> | null;
  };
  media_urls: {
    id_front_url: string | null;
    id_back_url: string | null;
    id_portrait_url: string | null;
    id_bordered_url?: string | null;
    selfie_url: string | null;
  };
  documents: AdminKycDocument[];
  recent_transactions: AdminTransactionEntry[];
  audit_logs: AdminAuditEntry[];
}

export type AdminLifecycleAction =
  | "ACTIVATE"
  | "STOP_LOCK"
  | "UNLOCK"
  | "FREEZE_CARD"
  | "UNFREEZE_CARD"
  | "REJECT";

export const adminApi = {
  login: async (username: string, password: string) => {
    const res = await adminFetch<{
      admin_id: string;
      username: string;
      role: string;
      session_token: string;
    }>("/api/v1/admin/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setAdminToken(res.session_token);
    return res;
  },
  logout: () => setAdminToken(null),
  stats: () => adminFetch<AdminStatsResponse>("/api/v1/admin/stats"),
  users: (params: { q?: string; status?: string; limit?: number; offset?: number } = {}) => {
    const sp = new URLSearchParams();
    if (params.q) sp.set("q", params.q);
    if (params.status) sp.set("status", params.status);
    if (params.limit) sp.set("limit", String(params.limit));
    if (params.offset) sp.set("offset", String(params.offset));
    const qs = sp.toString();
    return adminFetch<{ total: number; count: number; items: AdminUserSummary[] }>(
      `/api/v1/admin/users${qs ? `?${qs}` : ""}`,
    );
  },
  userDetail: (userId: string) =>
    adminFetch<AdminUserDetailResponse>(`/api/v1/admin/users/${encodeURIComponent(userId)}`),
  userDocuments: (userId: string) =>
    adminFetch<{ user_id: string; count: number; documents: AdminKycDocument[] }>(
      `/api/v1/admin/users/${encodeURIComponent(userId)}/documents`,
    ),
  userTransactions: (userId: string, limit = 100) =>
    adminFetch<{ user_id: string; total: number; count: number; items: AdminTransactionEntry[] }>(
      `/api/v1/admin/users/${encodeURIComponent(userId)}/transactions?limit=${limit}`,
    ),
  updateUserStatus: (userId: string, action: AdminLifecycleAction, reason: string) =>
    adminFetch<{
      status: string;
      log_id: string;
      action: AdminLifecycleAction;
      user_id: string;
      previous_state: Record<string, unknown>;
      new_state: Record<string, unknown>;
    }>(`/api/v1/admin/users/${encodeURIComponent(userId)}/status`, {
      method: "POST",
      body: JSON.stringify({ action, reason }),
    }),
  auditLogs: (userId?: string, limit = 100) => {
    const sp = new URLSearchParams({ limit: String(limit) });
    if (userId) sp.set("user_id", userId);
    return adminFetch<{ count: number; items: AdminAuditEntry[] }>(`/api/v1/admin/audit-logs?${sp.toString()}`);
  },
};
