import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  FileText,
  History,
  Lock,
  Mic,
  ReceiptText,
  ShieldAlert,
  ShieldCheck,
  Unlock,
  UserCheck,
  UserX,
} from "lucide-react";
import Button from "../components/Button";
import {
  adminApi,
  AdminKycDocument,
  AdminLifecycleAction,
  AdminTransactionEntry,
  AdminUserDetailResponse,
} from "../lib/api";
import { cn } from "../lib/utils";
import AuthImg from "./AuthImg";

export interface AdminUserCockpitProps {
  userId: string;
  onBack: () => void;
  onUserUpdated: () => void;
}

type CockpitTab = "documents" | "interview" | "transactions" | "audit";
type DocViewMode = "fields" | "json" | "raw";

interface PairedInterviewTurn {
  turn_id: string;
  question_id: string;
  category: string;
  question: string;
  answer: string;
}

function pairInterviewTurns(
  rawTurns: Array<Record<string, unknown>>,
  questions: Array<Record<string, unknown>> = [],
): PairedInterviewTurn[] {
  if (rawTurns.length === 0) return [];
  const hasRoleStream = rawTurns.some((t) => typeof t.role === "string" || typeof t.text === "string");
  if (!hasRoleStream) {
    return rawTurns.map((t, idx) => ({
      turn_id: String(t.turn_id || `t${idx + 1}`),
      question_id: String(t.question_id || questions[idx]?.id || `iq${idx + 1}`),
      category: String(t.category || questions[idx]?.category || `Turn ${idx + 1}`),
      question: String(t.question || questions[idx]?.text || ""),
      answer: String(t.answer || ""),
    }));
  }

  const orderedIds: string[] = [];
  const byTurn = new Map<string, PairedInterviewTurn>();
  rawTurns.forEach((entry, rawIdx) => {
    const tid = String(entry.turn_id || `t${Math.floor(rawIdx / 2) + 1}`);
    let slot = byTurn.get(tid);
    if (!slot) {
      const idx = orderedIds.length;
      const qMeta = questions[idx] || {};
      slot = {
        turn_id: tid,
        question_id: String(entry.question_id || qMeta.id || `iq${idx + 1}`),
        category: String(entry.category || qMeta.category || `Turn ${idx + 1}`),
        question: String(entry.question || qMeta.text || ""),
        answer: String(entry.answer || ""),
      };
      orderedIds.push(tid);
      byTurn.set(tid, slot);
    }
    const role = String(entry.role || "").toLowerCase();
    const txt = String(entry.text || "");
    if (entry.question_id) slot.question_id = String(entry.question_id);
    if (role === "interviewer" && txt) {
      slot.question = txt;
    } else if ((role === "applicant" || role === "customer" || role === "user") && txt) {
      slot.answer = slot.answer ? `${slot.answer} ${txt}` : txt;
    }
  });
  return orderedIds.map((k) => byTurn.get(k)!);
}

const ACTION_CONFIG: Record<
  AdminLifecycleAction,
  { title: string; subtitle: string; defaultReason: string; variant: "primary" | "secondary" | "danger" }
> = {
  ACTIVATE: {
    title: "Approve & Activate Account",
    subtitle: "Sets Digital ID to ACTIVE, unlocks login/device access, unfreezes cards, and marks onboarding ACCEPTED.",
    defaultReason: "KYC dossier, ArcFace match, and voice interview verified by compliance officer.",
    variant: "primary",
  },
  FREEZE_CARD: {
    title: "Freeze Customer Cards",
    subtitle: "Blocks POS, ATM, QR, and P2P payment debits while leaving KYC dossier view intact.",
    defaultReason: "Temporary card freeze pending compliance check.",
    variant: "secondary",
  },
  UNFREEZE_CARD: {
    title: "Unfreeze Customer Cards",
    subtitle: "Restores active card and transfer permissions.",
    defaultReason: "Card freeze lifted after officer verification.",
    variant: "primary",
  },
  STOP_LOCK: {
    title: "Stop & Lock User Account",
    subtitle: "Immediately locks the account, freezes cards, and revokes mobile device session tokens.",
    defaultReason: "Account stopped by compliance officer due to risk or customer request.",
    variant: "danger",
  },
  UNLOCK: {
    title: "Unlock User Account",
    subtitle: "Restores mobile sign-in capability without altering Digital ID status.",
    defaultReason: "Account lock cleared following identity re-confirmation.",
    variant: "primary",
  },
  REJECT: {
    title: "Reject KYC & Lock Account",
    subtitle: "Marks Digital ID as REJECTED, sets onboarding verdict to REJECTED, and revokes device access.",
    defaultReason: "Document anomalies or identity mismatch confirmed during manual review.",
    variant: "danger",
  },
};

function statusBadgeClass(status: string | null | undefined, locked?: boolean): string {
  if (locked) return "bg-coral text-inverse";
  if (status === "ACTIVE" || status === "ACCEPTED") return "bg-mint text-primary border border-mint";
  if (status === "MANUAL_REVIEW" || status === "NEEDS_MANUAL_REVIEW") {
    return "bg-amber text-primary border border-tertiary";
  }
  if (status === "REJECTED") return "bg-coral text-inverse";
  return "bg-brand-soft text-brand border border-tertiary";
}

function stressBadgeClass(level: string | null | undefined): string {
  const norm = (level || "").toLowerCase();
  if (norm === "low") return "bg-mint text-primary";
  if (norm === "moderate") return "bg-amber text-primary";
  if (norm === "high") return "bg-coral text-inverse";
  return "bg-subtle text-secondary";
}

function formatDzd(amount: number): string {
  return `${Number(amount || 0).toLocaleString("en-US", { maximumFractionDigits: 2 })} DZD`;
}

function formatFieldValue(val: unknown): string {
  if (val === null || val === undefined || val === "") return "—";
  if (typeof val === "boolean") return val ? "Yes (Valid)" : "No";
  if (Array.isArray(val)) return val.length ? val.join(" | ") : "—";
  if (typeof val === "object") return JSON.stringify(val);
  return String(val);
}

export function AdminUserCockpit({ userId, onBack, onUserUpdated }: AdminUserCockpitProps) {
  const [detail, setDetail] = useState<AdminUserDetailResponse | null>(null);
  const [transactions, setTransactions] = useState<AdminTransactionEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [tab, setTab] = useState<CockpitTab>("documents");
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [selectedPageIdx, setSelectedPageIdx] = useState(0);
  const [docViewMode, setDocViewMode] = useState<DocViewMode>("fields");
  const [receiptModalTx, setReceiptModalTx] = useState<AdminTransactionEntry | null>(null);

  const [pendingAction, setPendingAction] = useState<AdminLifecycleAction | null>(null);
  const [actionReason, setActionReason] = useState("");
  const [actionBusy, setActionBusy] = useState(false);

  const loadDetail = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [d, txRes] = await Promise.all([
        adminApi.userDetail(userId),
        adminApi.userTransactions(userId, 100),
      ]);
      setDetail(d);
      setTransactions(txRes.items || []);
      if (d.documents.length > 0) {
        setSelectedDocId((prev) =>
          prev && d.documents.some((doc) => doc.doc_id === prev) ? prev : d.documents[0].doc_id,
        );
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load customer dossier");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDetail();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userId]);

  const openActionModal = (action: AdminLifecycleAction) => {
    setPendingAction(action);
    setActionReason(ACTION_CONFIG[action].defaultReason);
  };

  const confirmLifecycleAction = async () => {
    if (!pendingAction) return;
    setActionBusy(true);
    setErrorMsg(null);
    try {
      await adminApi.updateUserStatus(
        userId,
        pendingAction,
        actionReason.trim() || ACTION_CONFIG[pendingAction].defaultReason,
      );
      setPendingAction(null);
      await loadDetail();
      onUserUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Status update failed");
    } finally {
      setActionBusy(false);
    }
  };

  if (loading && !detail) {
    return (
      <div className="rounded-xl bg-card border border-tertiary p-10 text-center text-body-2 text-secondary shadow-card">
        Loading full customer KYC dossier, scanned documents, and biometrics...
      </div>
    );
  }

  if (errorMsg && !detail) {
    return (
      <div className="rounded-xl bg-card border border-error p-8 flex flex-col items-center gap-4 text-center">
        <AlertTriangle className="w-icon-l h-icon-l text-coral" aria-hidden="true" />
        <p className="text-body-1 font-semibold text-primary">{errorMsg}</p>
        <div className="flex gap-3">
          <Button variant="secondary" size="sm" onClick={onBack}>
            Back to Directory
          </Button>
          <Button size="sm" onClick={() => void loadDetail()}>
            Retry
          </Button>
        </div>
      </div>
    );
  }

  if (!detail) return null;

  const { user, wallet, onboarding, media_urls, documents, audit_logs } = detail;
  const idCard = (onboarding.id_card || {}) as Record<string, unknown>;
  const bio = (onboarding.biometric || {}) as Record<string, unknown>;
  const kycProfile = (onboarding.kyc_profile || {}) as Record<string, unknown>;
  const report = (onboarding.report || {}) as Record<string, unknown>;
  const interview = (onboarding.interview_analysis || {}) as Record<string, unknown>;
  const qaAssessment = (report.identity_qa_assessment || {}) as Record<string, unknown>;

  const activeDoc: AdminKycDocument | null =
    documents.find((d) => d.doc_id === selectedDocId) || documents[0] || null;
  const activePageUrls = activeDoc?.page_urls || [];
  const safePageIdx = Math.min(selectedPageIdx, Math.max(0, activePageUrls.length - 1));

  const rawTurns = (interview.turns as Array<Record<string, unknown>> | undefined) || [];
  const rawQuestions =
    ((onboarding as { questions?: Array<Record<string, unknown>> }).questions as
      | Array<Record<string, unknown>>
      | undefined) || [];
  const turns = pairInterviewTurns(rawTurns, rawQuestions);
  const turnExpressions = (interview.turn_expressions as Record<string, Record<string, unknown>> | undefined) || {};
  const perQuestion =
    (interview.per_question_analysis as Array<Record<string, unknown>> | undefined) ||
    (qaAssessment.per_question_analysis as Array<Record<string, unknown>> | undefined) ||
    [];
  const overallStressLevel = String(
    interview.overall_stress_level || qaAssessment.overall_stress_level || "unavailable",
  );
  const redFlags = (interview.red_flags as string[] | undefined) || (report.anomalies as string[] | undefined) || [];

  const confidenceScore = typeof report.confidence_score === "number" ? report.confidence_score : null;
  const cosineSim = typeof bio.cosine_similarity === "number" ? bio.cosine_similarity : null;
  const truthScore =
    typeof interview.truth_score === "number"
      ? interview.truth_score
      : typeof qaAssessment.truth_score === "number"
        ? (qaAssessment.truth_score as number)
        : null;

  return (
    <div className="flex flex-col gap-5">
      {/* Top Customer Header + Officer Control Strip */}
      <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <button
              type="button"
              onClick={onBack}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-tertiary bg-subtle text-label-1 font-semibold text-primary hover:bg-brand-soft"
            >
              <ArrowLeft className="w-icon-xs h-icon-xs" aria-hidden="true" />
              All Customers
            </button>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-heading-2 font-bold text-primary">{user.full_name}</h2>
                <span
                  className={cn(
                    "px-2.5 py-0.5 rounded-full text-label-2 font-bold",
                    statusBadgeClass(user.digital_id_status, false),
                  )}
                >
                  ID: {user.digital_id_status}
                </span>
                {user.is_locked && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-coral text-inverse text-label-2 font-bold">
                    <Lock className="w-icon-xs h-icon-xs" aria-hidden="true" />
                    LOCKED / STOPPED
                  </span>
                )}
                {user.card_frozen && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-amber text-primary text-label-2 font-bold">
                    <CreditCard className="w-icon-xs h-icon-xs" aria-hidden="true" />
                    CARD FROZEN
                  </span>
                )}
              </div>
              <p className="text-label-1 text-secondary mt-1">
                ID: <span className="font-mono font-semibold text-primary">{user.user_id}</span> · Phone:{" "}
                <span className="font-semibold text-primary">{user.phone}</span> · NIN:{" "}
                <span className="font-mono font-semibold text-primary">{String(idCard.nin || "Not scanned")}</span> · Balance:{" "}
                <span className="font-bold text-brand">{formatDzd(wallet.balance_dzd)}</span>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(user.digital_id_status !== "ACTIVE" || user.is_locked || user.card_frozen) && (
              <Button
                size="sm"
                variant="primary"
                startIcon={<UserCheck className="w-icon-xs h-icon-xs" />}
                onClick={() => openActionModal("ACTIVATE")}
              >
                Approve &amp; Activate
              </Button>
            )}
            <Button
              size="sm"
              variant="secondary"
              startIcon={<CreditCard className="w-icon-xs h-icon-xs" />}
              onClick={() => openActionModal(user.card_frozen ? "UNFREEZE_CARD" : "FREEZE_CARD")}
            >
              {user.card_frozen ? "Unfreeze Card" : "Freeze Card"}
            </Button>
            {user.is_locked ? (
              <Button
                size="sm"
                variant="secondary"
                startIcon={<Unlock className="w-icon-xs h-icon-xs" />}
                onClick={() => openActionModal("UNLOCK")}
              >
                Unlock Account
              </Button>
            ) : (
              <Button
                size="sm"
                variant="danger"
                startIcon={<Lock className="w-icon-xs h-icon-xs" />}
                onClick={() => openActionModal("STOP_LOCK")}
              >
                Stop / Lock User
              </Button>
            )}
            {user.digital_id_status !== "REJECTED" && (
              <Button
                size="sm"
                variant="ghost"
                startIcon={<UserX className="w-icon-xs h-icon-xs" />}
                onClick={() => openActionModal("REJECT")}
              >
                Reject KYC
              </Button>
            )}
          </div>
        </div>

        {errorMsg && (
          <p role="alert" className="px-3.5 py-2 rounded-md bg-coral text-inverse text-label-1 font-medium">
            {errorMsg}
          </p>
        )}
      </div>

      {/* Main 12-Column Investigator Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Column: Risk Summary, Identity Profile, Biometric Side-by-Side */}
        <div className="lg:col-span-4 flex flex-col gap-5">
          {/* Risk Score & Decision Summary */}
          <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-3.5">
            <div className="flex items-center justify-between">
              <h3 className="text-body-1 font-bold text-primary flex items-center gap-2">
                <ShieldCheck className="w-icon-s h-icon-s text-brand" aria-hidden="true" />
                3-Way KYC Risk Verdict
              </h3>
              <span className={cn("px-2.5 py-0.5 rounded-full text-label-2 font-bold", statusBadgeClass(onboarding.verdict))}>
                {onboarding.verdict || "INCOMPLETE"}
              </span>
            </div>

            <div className="grid grid-cols-3 gap-2.5">
              <div className="rounded-lg bg-subtle p-3 border border-tertiary">
                <p className="text-label-2 text-secondary">Confidence</p>
                <p className="text-heading-3 font-bold text-brand mt-0.5">
                  {confidenceScore !== null ? `${confidenceScore}%` : "—"}
                </p>
              </div>
              <div className="rounded-lg bg-subtle p-3 border border-tertiary">
                <p className="text-label-2 text-secondary">ArcFace Sim</p>
                <p className="text-heading-3 font-bold text-primary mt-0.5">
                  {cosineSim !== null ? `${Math.round(cosineSim * 100)}%` : "—"}
                </p>
              </div>
              <div className="rounded-lg bg-subtle p-3 border border-tertiary">
                <p className="text-label-2 text-secondary">Interview Truth</p>
                <p className="text-heading-3 font-bold text-primary mt-0.5">
                  {truthScore !== null ? `${Math.round(truthScore * 100)}%` : "—"}
                </p>
              </div>
            </div>

            <div className="flex items-center justify-between text-label-1 pt-1 border-t border-tertiary">
              <span className="text-secondary">Stress Signal</span>
              <span className={cn("px-2.5 py-0.5 rounded-full text-label-2 font-bold uppercase", stressBadgeClass(overallStressLevel))}>
                {overallStressLevel}
              </span>
            </div>

            {redFlags.length > 0 && (
              <div className="rounded-lg bg-brand-soft border border-tertiary p-3 flex flex-col gap-1">
                <p className="text-label-2 font-bold text-coral flex items-center gap-1.5">
                  <ShieldAlert className="w-icon-xs h-icon-xs" aria-hidden="true" />
                  Compliance Flags ({redFlags.length})
                </p>
                <ul className="list-disc pl-4 text-label-2 text-primary flex flex-col gap-0.5">
                  {redFlags.slice(0, 5).map((flag, idx) => (
                    <li key={idx}>{flag}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {/* Extracted Customer Dossier Card */}
          <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-3">
            <h3 className="text-body-1 font-bold text-primary">Extracted Identity Profile</h3>
            <div className="divide-y divide-tertiary text-label-1">
              {[
                ["Latin Name", String(idCard.full_name_latin || user.full_name || "—")],
                ["Arabic Name", String(idCard.full_name_arabic || "—")],
                ["National ID (NIN)", String(idCard.nin || "—")],
                ["Card No.", String(idCard.document_number || "—")],
                ["Date of Birth", String(idCard.date_of_birth || "—")],
                ["Issue / Expiry", `${String(idCard.issue_date || "—")} → ${String(idCard.expiry_date || "—")}`],
                ["Authority", String(idCard.issuing_authority || "—")],
                ["Address", String(kycProfile.address || kycProfile.declared_address || "—")],
                ["Occupation", String(kycProfile.profession || kycProfile.occupation || "—")],
                ["Employer", String(kycProfile.employer || "—")],
                ["MRZ Valid", idCard.mrz_valid ? "Verified ICAO 9303" : "Pending / Unverified"],
              ].map(([label, val]) => (
                <div key={label} className="py-2 flex items-start justify-between gap-3">
                  <span className="text-secondary shrink-0">{label}</span>
                  <span className="font-semibold text-primary text-right break-all">{val}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Side-by-Side Biometric Comparison */}
          <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-3.5">
            <div className="flex items-center justify-between">
              <h3 className="text-body-1 font-bold text-primary">Biometric Identity Match</h3>
              <span className="px-2.5 py-0.5 rounded-full bg-brand-soft text-brand text-label-2 font-bold">
                {String(bio.verified_status || "UNVERIFIED")}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-1.5">
                <span className="text-label-2 font-semibold text-secondary">CNIBE ID Portrait</span>
                <AuthImg
                  src={media_urls.id_portrait_url}
                  alt="CNIBE ID Portrait"
                  zoomable
                  className="h-36"
                  placeholderLabel="Portrait N/A"
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <span className="text-label-2 font-semibold text-secondary">Live Selfie Capture</span>
                <AuthImg
                  src={media_urls.selfie_url}
                  alt="Live Selfie"
                  zoomable
                  className="h-36"
                  placeholderLabel="Selfie N/A"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-1.5">
                <span className="text-label-2 font-semibold text-secondary">
                  {media_urls.id_bordered_url ? "Detected Face Box (CNIBE)" : "CNIBE Front"}
                </span>
                <AuthImg
                  src={media_urls.id_bordered_url || media_urls.id_front_url}
                  alt={media_urls.id_bordered_url ? "Detected ID Face Box" : "CNIBE Front"}
                  zoomable
                  className="h-28"
                  placeholderLabel="Front N/A"
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <span className="text-label-2 font-semibold text-secondary">CNIBE Back (MRZ)</span>
                <AuthImg
                  src={media_urls.id_back_url}
                  alt="CNIBE Back MRZ"
                  zoomable
                  className="h-28"
                  placeholderLabel="Back N/A"
                />
              </div>
            </div>
            {Boolean((bio.portrait_info as Record<string, unknown> | undefined)?.found) && (
              <p className="text-label-2 text-secondary pt-1 border-t border-tertiary">
                Face Detector:{" "}
                <span className="font-semibold text-primary">
                  {String((bio.portrait_info as Record<string, unknown>).detector_used || "yunet")}
                </span>{" "}
                · Region:{" "}
                <span className="font-semibold text-primary">
                  {String((bio.portrait_info as Record<string, unknown>).portrait_region || "left_side")}
                </span>{" "}
                · Conf:{" "}
                <span className="font-semibold text-primary">
                  {Math.round(Number((bio.portrait_info as Record<string, unknown>).confidence || 0) * 100)}%
                </span>
              </p>
            )}
          </div>
        </div>

        {/* Right Column: Deep Tabbed Workspace */}
        <div className="lg:col-span-8 flex flex-col gap-4">
          {/* Sub-Tab Selector */}
          <div className="rounded-xl bg-card border border-tertiary shadow-card p-2 flex flex-wrap gap-2">
            {[
              { id: "documents" as const, label: `Scanned Docs & OCR (${documents.length})`, icon: FileText },
              { id: "interview" as const, label: `Multimodal Interview (${turns.length})`, icon: Mic },
              { id: "transactions" as const, label: `Transactions (${transactions.length})`, icon: ReceiptText },
              { id: "audit" as const, label: `Audit Trail (${audit_logs.length})`, icon: History },
            ].map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTab(item.id)}
                  className={cn(
                    "inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-label-1 font-semibold transition-colors",
                    active ? "bg-brand-primary text-inverse" : "text-secondary hover:bg-brand-soft hover:text-brand",
                  )}
                >
                  <Icon className="w-icon-xs h-icon-xs" aria-hidden="true" />
                  {item.label}
                </button>
              );
            })}
          </div>

          {/* TAB 1: SCANNED DOCUMENTS & PER-DOC JSON/OCR */}
          {tab === "documents" && (
            <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-5">
              {documents.length === 0 ? (
                <div className="py-12 text-center flex flex-col items-center gap-2 text-secondary">
                  <FileText className="w-icon-l h-icon-l text-tertiary" aria-hidden="true" />
                  <p className="text-body-2 font-semibold text-primary">No per-document OCR records stored yet</p>
                  <p className="text-label-1">
                    Documents scanned through CNIBE ID Scan or KYC Document Upload appear here automatically.
                  </p>
                </div>
              ) : (
                <>
                  <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-2.5">
                    {documents.map((doc) => {
                      const selected = activeDoc?.doc_id === doc.doc_id;
                      return (
                        <button
                          key={doc.doc_id}
                          type="button"
                          onClick={() => {
                            setSelectedDocId(doc.doc_id);
                            setSelectedPageIdx(0);
                          }}
                          className={cn(
                            "p-3.5 rounded-xl border text-left transition-all flex flex-col gap-1.5",
                            selected
                              ? "border-brand bg-brand-soft shadow-sm"
                              : "border-tertiary bg-primary hover:bg-subtle",
                          )}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-label-2 font-bold uppercase text-brand">{doc.slot_id}</span>
                            {doc.authentic ? (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-mint text-primary text-label-2 font-bold">
                                <CheckCircle2 className="w-icon-xs h-icon-xs" aria-hidden="true" />
                                Authentic
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-coral text-inverse text-label-2 font-bold">
                                <AlertTriangle className="w-icon-xs h-icon-xs" aria-hidden="true" />
                                Flagged
                              </span>
                            )}
                          </div>
                          <p className="text-body-3 font-bold text-primary truncate">{doc.doc_type}</p>
                          <p className="text-label-2 text-secondary truncate">
                            {doc.file_name} · {doc.pages_count} page{doc.pages_count === 1 ? "" : "s"}
                          </p>
                        </button>
                      );
                    })}
                  </div>

                  {activeDoc && (
                    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 pt-4 border-t border-tertiary">
                      {/* Image Preview Column */}
                      <div className="xl:col-span-5 flex flex-col gap-3">
                        <div className="flex items-center justify-between">
                          <h4 className="text-body-2 font-bold text-primary">
                            Scanned Page {safePageIdx + 1} of {Math.max(1, activePageUrls.length)}
                          </h4>
                          {activePageUrls.length > 1 && (
                            <div className="flex gap-1.5">
                              {activePageUrls.map((_, idx) => (
                                <button
                                  key={idx}
                                  type="button"
                                  onClick={() => setSelectedPageIdx(idx)}
                                  className={cn(
                                    "px-2.5 py-1 rounded-md text-label-2 font-bold",
                                    safePageIdx === idx
                                      ? "bg-brand-primary text-inverse"
                                      : "bg-subtle text-secondary hover:bg-brand-soft",
                                  )}
                                >
                                  P{idx + 1}
                                </button>
                              ))}
                            </div>
                          )}
                        </div>
                        <AuthImg
                          src={activePageUrls[safePageIdx] || null}
                          alt={`${activeDoc.doc_type} Page ${safePageIdx + 1}`}
                          zoomable
                          className="h-64"
                          placeholderLabel="Page image missing on disk"
                        />
                        <div className="rounded-lg bg-subtle border border-tertiary p-3 text-label-2 text-secondary flex flex-col gap-1">
                          <span>
                            SHA-256: <span className="font-mono text-primary">{activeDoc.file_hash.slice(0, 20)}...</span>
                          </span>
                          <span>
                            Scanned at: <span className="text-primary">{activeDoc.created_at}</span>
                          </span>
                        </div>
                      </div>

                      {/* Structured OCR Inspector Column */}
                      <div className="xl:col-span-7 flex flex-col gap-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap gap-1.5">
                            {activeDoc.document_flags.map((f) => (
                              <span
                                key={f}
                                className="px-2.5 py-0.5 rounded-full bg-mint text-primary text-label-2 font-bold"
                              >
                                {f}
                              </span>
                            ))}
                            {activeDoc.anomalies.map((a) => (
                              <span
                                key={a}
                                className="px-2.5 py-0.5 rounded-full bg-coral text-inverse text-label-2 font-bold"
                              >
                                {a}
                              </span>
                            ))}
                          </div>

                          <div className="inline-flex rounded-lg bg-subtle p-1 border border-tertiary">
                            {[
                              { id: "fields" as const, label: "Structured Fields" },
                              { id: "json" as const, label: "JSON Payload" },
                              { id: "raw" as const, label: "Raw OCR Text" },
                            ].map((mode) => (
                              <button
                                key={mode.id}
                                type="button"
                                onClick={() => setDocViewMode(mode.id)}
                                className={cn(
                                  "px-2.5 py-1 rounded-md text-label-2 font-semibold transition-colors",
                                  docViewMode === mode.id ? "bg-brand-primary text-inverse" : "text-secondary hover:text-primary",
                                )}
                              >
                                {mode.label}
                              </button>
                            ))}
                          </div>
                        </div>

                        {docViewMode === "fields" && (
                          <div className="rounded-xl border border-tertiary bg-primary divide-y divide-tertiary">
                            {Object.entries(activeDoc.extracted_fields || {}).length === 0 ? (
                              <p className="p-4 text-label-1 text-secondary">
                                No structured fields parsed for this slot — switch to Raw OCR Text to inspect raw output.
                              </p>
                            ) : (
                              Object.entries(activeDoc.extracted_fields).map(([key, val]) => (
                                <div key={key} className="px-4 py-2.5 flex items-start justify-between gap-4 text-label-1">
                                  <span className="font-semibold text-secondary uppercase text-label-2">{key.replace(/_/g, " ")}</span>
                                  <span className="font-semibold text-primary text-right break-all">
                                    {formatFieldValue(val)}
                                  </span>
                                </div>
                              ))
                            )}
                          </div>
                        )}

                        {docViewMode === "json" && (
                          <pre className="rounded-xl border border-tertiary bg-subtle p-4 text-label-2 font-mono text-primary overflow-auto max-h-64 whitespace-pre-wrap">
                            {JSON.stringify(
                              {
                                doc_id: activeDoc.doc_id,
                                slot_id: activeDoc.slot_id,
                                doc_type: activeDoc.doc_type,
                                authentic: activeDoc.authentic,
                                document_flags: activeDoc.document_flags,
                                anomalies: activeDoc.anomalies,
                                extracted_fields: activeDoc.extracted_fields,
                              },
                              null,
                              2,
                            )}
                          </pre>
                        )}

                        {docViewMode === "raw" && (
                          <pre className="rounded-xl border border-tertiary bg-subtle p-4 text-label-2 font-mono text-primary overflow-auto max-h-64 whitespace-pre-wrap">
                            {activeDoc.ocr_raw_text || "(No raw OCR text captured)"}
                          </pre>
                        )}
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {/* TAB 2: MULTIMODAL INTERVIEW (SPEECH + FACIAL EXPRESSION + LLM ANALYSIS) */}
          {tab === "interview" && (
            <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-5">
              <div className="rounded-xl bg-subtle border border-tertiary p-4 flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <Activity className="w-icon-s h-icon-s text-brand" aria-hidden="true" />
                    <h3 className="text-body-1 font-bold text-primary">
                      LLM Coherence &amp; Facial Stress Synthesis
                    </h3>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={cn("px-2.5 py-0.5 rounded-full text-label-2 font-bold uppercase", stressBadgeClass(overallStressLevel))}>
                      Stress: {overallStressLevel}
                    </span>
                    <span className="px-2.5 py-0.5 rounded-full bg-brand-soft text-brand text-label-2 font-bold">
                      Recommended: {String(interview.recommended_action || qaAssessment.recommended_action || "MANUAL_REVIEW")}
                    </span>
                  </div>
                </div>

                <p className="text-body-3 text-primary leading-relaxed">
                  {String(
                    interview.coherence_summary ||
                      qaAssessment.coherence_summary ||
                      "No LLM interview synthesis available yet.",
                  )}
                </p>
                {Boolean(interview.behavioral_notes || qaAssessment.behavioral_notes) && (
                  <p className="text-label-1 text-secondary">
                    <span className="font-semibold text-primary">Behavioral Telemetry Note:</span>{" "}
                    {String(interview.behavioral_notes || qaAssessment.behavioral_notes)}
                  </p>
                )}
              </div>

              {turns.length === 0 && Object.keys(turnExpressions).length === 0 ? (
                <p className="py-8 text-center text-body-2 text-secondary">
                  No voice interview turns have been submitted for this customer yet.
                </p>
              ) : (
                <div className="flex flex-col gap-3.5">
                  {turns.map((turn, idx) => {
                    const tid = String(turn.turn_id || `t${idx + 1}`);
                    const qid = String(turn.question_id || `iq${idx + 1}`);
                    const expr =
                      turnExpressions[tid] ||
                      turnExpressions[qid] ||
                      turnExpressions[`t${idx + 1}`];
                    const llmItem =
                      perQuestion.find(
                        (p) => String(p.question_id) === tid || String(p.question_id) === qid,
                      ) || perQuestion[idx];
                    const stressRatio = typeof expr?.stress_ratio === "number" ? expr.stress_ratio : 0;
                    const presenceRatio =
                      typeof expr?.face_presence_ratio === "number" ? expr.face_presence_ratio : null;
                    const dist = (expr?.emotion_distribution as Record<string, number> | undefined) || {};
                    const stressPct = Math.round(stressRatio * 100);

                    return (
                      <div key={tid} className="rounded-xl border border-tertiary bg-primary p-4 flex flex-col gap-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-label-1 font-bold text-brand">
                            Turn {idx + 1} · {String(turn.category || "Identity Verification").toUpperCase()}
                          </span>
                          <div className="flex items-center gap-2">
                            {llmItem && (
                              <span
                                className={cn(
                                  "px-2.5 py-0.5 rounded-full text-label-2 font-bold",
                                  llmItem.factual_match ? "bg-mint text-primary" : "bg-coral text-inverse",
                                )}
                              >
                                {llmItem.factual_match ? "Factual Match" : "Discrepancy"}
                              </span>
                            )}
                            {expr && (
                              <span
                                className={cn(
                                  "px-2.5 py-0.5 rounded-full text-label-2 font-bold uppercase",
                                  stressBadgeClass(String(expr.stress_level || "unavailable")),
                                )}
                              >
                                {String(expr.dominant_emotion || "neutral")} · {stressPct}% stress
                              </span>
                            )}
                          </div>
                        </div>

                        <p className="text-body-3 font-semibold text-primary">Q: {String(turn.question || "")}</p>
                        <div className="rounded-lg bg-subtle px-3.5 py-2.5 border border-tertiary">
                          <p className="text-label-2 font-semibold text-secondary mb-0.5">Customer Voice Transcript</p>
                          <p className="text-body-3 text-primary italic">&ldquo;{String(turn.answer || "")}&rdquo;</p>
                        </div>

                        {Boolean(llmItem?.answer_summary) && (
                          <p className="text-label-1 text-secondary">
                            <span className="font-semibold text-primary">LLM Evaluation:</span>{" "}
                            {String(llmItem?.answer_summary)}
                          </p>
                        )}

                        {expr ? (
                          <div className="pt-2 border-t border-tertiary flex flex-col gap-2">
                            <div className="flex flex-wrap items-center justify-between gap-2 text-label-2 text-secondary">
                              <span>
                                Expression Frames: <strong className="text-primary">{Number(expr.sample_count || 0)}</strong> /{" "}
                                {Number(expr.total_frames || 0)} detected
                              </span>
                              <span>
                                Face Presence:{" "}
                                <strong className="text-primary">
                                  {presenceRatio !== null ? `${Math.round(presenceRatio * 100)}%` : "—"}
                                </strong>
                              </span>
                            </div>
                            <div className="h-2 w-full rounded-full bg-subtle overflow-hidden">
                              <div
                                className={cn(
                                  "h-full rounded-full transition-all",
                                  stressPct >= 50 ? "bg-coral" : stressPct >= 25 ? "bg-amber" : "bg-mint",
                                )}
                                style={{ width: `${Math.min(100, Math.max(4, stressPct))}%` }}
                              />
                            </div>
                            {Object.keys(dist).length > 0 && (
                              <div className="flex flex-wrap gap-1.5">
                                {Object.entries(dist).map(([emo, ratio]) => (
                                  <span
                                    key={emo}
                                    className="px-2 py-0.5 rounded-full bg-subtle border border-tertiary text-label-2 text-secondary"
                                  >
                                    {emo}: {Math.round(Number(ratio) * 100)}%
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>
                        ) : (
                          <p className="text-label-2 text-tertiary">
                            No webcam facial frames captured during this turn.
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* TAB 3: CUSTOMER TRANSACTIONS LEDGER */}
          {tab === "transactions" && (
            <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-4">
              {transactions.length === 0 ? (
                <p className="py-10 text-center text-body-2 text-secondary">
                  No wallet transactions recorded for this customer.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse">
                    <thead>
                      <tr className="border-b border-tertiary text-label-2 font-bold uppercase text-secondary">
                        <th className="py-2.5 pr-4">Date</th>
                        <th className="py-2.5 pr-4">Type</th>
                        <th className="py-2.5 pr-4">Counterparty / Note</th>
                        <th className="py-2.5 pr-4">Security</th>
                        <th className="py-2.5 pr-4 text-right">Amount</th>
                        <th className="py-2.5 text-right">Receipt</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-tertiary text-label-1">
                      {transactions.map((tx) => {
                        const isCredit = tx.direction === "CREDIT";
                        return (
                          <tr key={tx.tx_id} className="hover:bg-subtle">
                            <td className="py-3 pr-4 text-secondary whitespace-nowrap">
                              {tx.created_at.slice(0, 19).replace("T", " ")}
                            </td>
                            <td className="py-3 pr-4 font-semibold text-primary uppercase">{tx.tx_type}</td>
                            <td className="py-3 pr-4">
                              <p className="font-semibold text-primary">{tx.counterparty}</p>
                              {tx.note && <p className="text-label-2 text-secondary">{tx.note}</p>}
                            </td>
                            <td className="py-3 pr-4">
                              <div className="flex gap-1">
                                {tx.biometric_verified ? (
                                  <span className="px-2 py-0.5 rounded-full bg-mint text-primary text-label-2 font-bold">
                                    Face
                                  </span>
                                ) : null}
                                {tx.otp_verified ? (
                                  <span className="px-2 py-0.5 rounded-full bg-brand-soft text-brand text-label-2 font-bold">
                                    OTP
                                  </span>
                                ) : null}
                              </div>
                            </td>
                            <td
                              className={cn(
                                "py-3 pr-4 text-right font-bold whitespace-nowrap",
                                isCredit ? "text-success" : "text-primary",
                              )}
                            >
                              {isCredit ? "+" : "-"}
                              {formatDzd(tx.amount_dzd)}
                            </td>
                            <td className="py-3 text-right">
                              <button
                                type="button"
                                onClick={() => setReceiptModalTx(tx)}
                                className="px-2.5 py-1 rounded-md bg-brand-soft text-brand text-label-2 font-semibold hover:bg-brand-halo"
                              >
                                Inspect
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* TAB 4: PER-USER AUDIT TRAIL */}
          {tab === "audit" && (
            <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-3">
              {audit_logs.length === 0 ? (
                <p className="py-10 text-center text-body-2 text-secondary">
                  No compliance officer actions recorded for this account yet.
                </p>
              ) : (
                audit_logs.map((entry) => (
                  <div key={entry.log_id} className="rounded-lg border border-tertiary bg-subtle p-4 flex flex-col gap-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="px-2.5 py-0.5 rounded-full bg-brand-primary text-inverse text-label-2 font-bold">
                          {entry.action}
                        </span>
                        <span className="text-label-1 font-semibold text-primary">{entry.admin_id}</span>
                      </div>
                      <span className="text-label-2 text-secondary">{entry.created_at}</span>
                    </div>
                    <p className="text-body-3 text-primary">{entry.reason}</p>
                    <p className="text-label-2 font-mono text-secondary">
                      {JSON.stringify(entry.previous_state)} → {JSON.stringify(entry.new_state)}
                    </p>
                  </div>
                ))
              )}
            </div>
          )}
        </div>
      </div>

      {/* Officer Action Confirmation Modal */}
      {pendingAction && (
        <div
          className="fixed inset-0 z-50 bg-overlay flex items-center justify-center p-4"
          onClick={() => !actionBusy && setPendingAction(null)}
        >
          <div
            className="w-full max-w-modal rounded-xl bg-card border border-tertiary shadow-device p-6 flex flex-col gap-4"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="text-heading-3 font-bold text-primary">{ACTION_CONFIG[pendingAction].title}</h3>
            <p className="text-body-3 text-secondary">{ACTION_CONFIG[pendingAction].subtitle}</p>
            <div className="flex flex-col gap-1.5">
              <label htmlFor="officer-action-reason" className="text-label-1 font-semibold text-primary">
                Compliance Audit Reason
              </label>
              <textarea
                id="officer-action-reason"
                rows={3}
                value={actionReason}
                onChange={(e) => setActionReason(e.target.value)}
                className="w-full rounded-md border border-tertiary bg-primary p-3 text-body-3 text-primary focus:outline-none focus:border-brand"
              />
            </div>
            <div className="flex items-center justify-end gap-3 pt-2">
              <Button variant="ghost" size="sm" disabled={actionBusy} onClick={() => setPendingAction(null)}>
                Cancel
              </Button>
              <Button
                variant={ACTION_CONFIG[pendingAction].variant}
                size="sm"
                loading={actionBusy}
                onClick={confirmLifecycleAction}
              >
                Confirm {pendingAction}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Transaction Digital Receipt Modal */}
      {receiptModalTx && (
        <div
          className="fixed inset-0 z-50 bg-overlay flex items-center justify-center p-4"
          onClick={() => setReceiptModalTx(null)}
        >
          <div
            className="w-full max-w-modal rounded-xl bg-card border border-tertiary shadow-device p-6 flex flex-col gap-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-heading-3 font-bold text-primary">Transaction Receipt</h3>
              <span className="font-mono text-label-2 text-secondary">{receiptModalTx.tx_id}</span>
            </div>
            <pre className="rounded-lg border border-tertiary bg-subtle p-4 text-label-2 font-mono text-primary overflow-auto max-h-64 whitespace-pre-wrap">
              {JSON.stringify(receiptModalTx.receipt || receiptModalTx, null, 2)}
            </pre>
            <div className="flex justify-end">
              <Button size="sm" onClick={() => setReceiptModalTx(null)}>
                Close
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default AdminUserCockpit;
