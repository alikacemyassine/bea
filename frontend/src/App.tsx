import { useCallback, useEffect, useRef, useState } from "react";
import MobileShell from "./components/MobileShell";
import AdminPortal from "./admin/AdminPortal";
import {
  INITIAL_ACCOUNTS,
  INITIAL_BENEFICIARIES,
  INITIAL_KYC_DOCUMENTS,
  INITIAL_NOTIFICATIONS,
  formatMoney,
} from "./data/mockBank";
import {
  getSessionToken,
  getStoredPhone,
  onboardingApi,
  setSessionToken,
  setStoredPhone,
  walletApi,
} from "./lib/api";
import CardSecurityScreen from "./screens/CardSecurityScreen";
import ChangePasswordScreen from "./screens/ChangePasswordScreen";
import ExchangeScreen from "./screens/ExchangeScreen";
import FaceVerificationScreen from "./screens/FaceVerificationScreen";
import ForgotPasswordScreen from "./screens/ForgotPasswordScreen";
import HomeScreen from "./screens/HomeScreen";
import IdCardScanScreen from "./screens/IdCardScanScreen";
import KycDocumentsScreen from "./screens/KycDocumentsScreen";
import QrPayScreen from "./screens/QrPayScreen";
import SignInScreen from "./screens/SignInScreen";
import SignUpScreen from "./screens/SignUpScreen";
import SplashScreen from "./screens/SplashScreen";
import TransferConfirmScreen from "./screens/TransferConfirmScreen";
import TransferScreen from "./screens/TransferScreen";
import TransferSuccessScreen from "./screens/TransferSuccessScreen";
import VoiceInterviewScreen from "./screens/VoiceInterviewScreen";
import {
  AppRoute,
  BankAccount,
  Beneficiary,
  IdScanResult,
  InterviewQuestionItem,
  KycDocSlot,
  KycDossierResponse,
  NotificationItem,
  OnboardingAudioClips,
  PendingTransfer,
  SelfieCaptureResult,
  TransactionRecord,
} from "./types/bank";

const PUBLIC_ROUTES = new Set<AppRoute>([
  "splash",
  "signin",
  "signup",
  "forgot",
  "change-password",
]);

const ONBOARDING_ROUTES = new Set<AppRoute>([
  "id-scan",
  "face-verify",
  "kyc-docs",
  "voice-interview",
]);

const DEFAULT_INTERVIEW_QUESTIONS_FR: InterviewQuestionItem[] = [
  {
    id: "q1_identity",
    category: "IDENTITY",
    text: "Pourriez-vous confirmer votre date et lieu de naissance, ou la date et le lieu d'émission de votre carte d'identité ?",
  },
  {
    id: "q2_address",
    category: "ADDRESS",
    text: "Pouvez-vous nous donner le numéro de votre appartement et le nom de la rue de votre adresse de résidence ?",
  },
  {
    id: "q3_employment",
    category: "EMPLOYMENT",
    text: "Quel est votre employeur et votre fonction actuelle, et quelle est la raison principale de l'ouverture de ce compte chez BEA ?",
  },
];

function formatLedgerTime(iso: string): string {
  if (!iso) return "Recent";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso.slice(0, 16);
  return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function buildInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "BE";
  return parts
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

export function App() {
  const [adminMode, setAdminMode] = useState<boolean>(
    () => typeof window !== "undefined" && window.location.pathname.startsWith("/admin"),
  );
  const [route, setRoute] = useState<AppRoute>("splash");
  const [userId, setUserId] = useState("bea_demo_karim");
  const [userName, setUserName] = useState("Karim Benali");
  const [userPhone, setUserPhone] = useState(() => getStoredPhone() || "0550000000");
  const [resetCode, setResetCode] = useState("8422");
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [digitalIdStatus, setDigitalIdStatus] = useState("PENDING_ID");
  const [idConfirmed, setIdConfirmed] = useState(false);
  const [nextOnboardingStep, setNextOnboardingStep] = useState<AppRoute>("id-scan");
  const [idSummary, setIdSummary] = useState<{
    full_name?: string;
    nin?: string | null;
    date_of_birth?: string | null;
    mrz_valid?: boolean;
  } | null>(null);
  const [usedDemoSelfie, setUsedDemoSelfie] = useState(true);

  const [idScanResult, setIdScanResult] = useState<IdScanResult | null>(null);
  const [selfieResult, setSelfieResult] = useState<SelfieCaptureResult | null>(null);
  const [kycDocs, setKycDocs] = useState<KycDocSlot[]>(INITIAL_KYC_DOCUMENTS);
  const [declaredAddress, setDeclaredAddress] = useState("");
  const [interviewLang, setInterviewLang] = useState<"fr" | "en">("fr");
  const [interviewQuestions, setInterviewQuestions] = useState<InterviewQuestionItem[]>(
    DEFAULT_INTERVIEW_QUESTIONS_FR
  );
  const [interviewClips, setInterviewClips] = useState<OnboardingAudioClips | null>(null);

  const [accounts, setAccounts] = useState<BankAccount[]>(INITIAL_ACCOUNTS);
  const [activeCardIdx, setActiveCardIdx] = useState(0);
  const [beneficiaries, setBeneficiaries] = useState<Beneficiary[]>(INITIAL_BENEFICIARIES);
  const [notifications, setNotifications] = useState<NotificationItem[]>(INITIAL_NOTIFICATIONS);
  const [transactions, setTransactions] = useState<TransactionRecord[]>([]);
  const [pendingTransfer, setPendingTransfer] = useState<PendingTransfer | null>(null);

  const isAuthRef = useRef(isAuthenticated);
  isAuthRef.current = isAuthenticated;

  const activeAccount = accounts[activeCardIdx] ?? accounts[0];

  const syncWalletFromBackend = useCallback(async () => {
    if (!getSessionToken()) return false;
    try {
      const [bal, txRes, dirRes, onboardingRes] = await Promise.all([
        walletApi.getBalance(),
        walletApi.listTransactions(30),
        walletApi.getDirectory(),
        onboardingApi.getStatus().catch(() => null),
      ]);

      setUserId(bal.user_id);
      setUserName(bal.full_name || "BEA Client");
      setDigitalIdStatus(bal.digital_id_status);
      setIsAuthenticated(true);
      if (bal.user_id === "bea_demo_karim") {
        setUsedDemoSelfie(true);
      }

      if (onboardingRes) {
        setIdConfirmed(Boolean(onboardingRes.id_confirmed));
        const nextCandidate = onboardingRes.next_step as AppRoute | undefined;
        if (nextCandidate) setNextOnboardingStep(nextCandidate);
        setIdSummary(onboardingRes.id_summary ?? null);
        if (onboardingRes.questions && onboardingRes.questions.length > 0) {
          setInterviewQuestions(onboardingRes.questions);
        }
      } else {
        setIdConfirmed(bal.digital_id_status === "ACTIVE");
        setNextOnboardingStep(bal.digital_id_status === "ACTIVE" ? "home" : "id-scan");
      }

      setAccounts((prev) => {
        const base = prev[0] ?? INITIAL_ACCOUNTS[0];
        return [
          {
            ...base,
            holderName: bal.full_name || base.holderName,
            balance: bal.balance_dzd,
            dailyLimitDzd: bal.daily_limit_dzd,
            frozen: bal.card_frozen,
          },
        ];
      });
      setActiveCardIdx(0);

      const mappedTxs: TransactionRecord[] = txRes.transactions.map((item) => {
        const receipt = item.receipt || {};
        const txTypeUpper = (item.tx_type || "").toUpperCase();
        const isFx = txTypeUpper === "FX_EXCHANGE";
        const isQr = txTypeUpper === "QR_PAYMENT" || txTypeUpper === "QR_PAY";
        const fromCur = typeof receipt.from_currency === "string" ? receipt.from_currency : "";
        const toCur = typeof receipt.to_currency === "string" ? receipt.to_currency : "DZD";
        const fromAmt = typeof receipt.from_amount === "number" ? receipt.from_amount : null;
        const toAmt = typeof receipt.to_amount === "number" ? receipt.to_amount : null;
        const recipientLabel =
          typeof receipt.recipient_name === "string" ? receipt.recipient_name : item.recipient_id;
        const senderLabel =
          typeof receipt.sender_name === "string" ? receipt.sender_name : item.sender_id;

        let title = `Transfer to ${recipientLabel}`;
        if (isFx) {
          title = `FX ${fromCur || "CUR"} -> ${toCur}`;
        } else if (item.direction === "CREDIT") {
          title = `From ${senderLabel}`;
        } else if (isQr) {
          title = `QR Pay · ${recipientLabel}`;
        }

        const fxSubtitle =
          isFx && fromAmt !== null && toAmt !== null
            ? `${formatMoney(fromAmt, fromCur)} to ${formatMoney(toAmt, toCur)}`
            : null;
        const subtitle =
          fxSubtitle ||
          (typeof receipt.note === "string" && receipt.note) ||
          (typeof receipt.subtitle === "string" && receipt.subtitle) ||
          item.tx_type.replace(/_/g, " ");

        const kind: TransactionRecord["kind"] =
          isFx && toCur === "DZD"
            ? "credit"
            : isFx
              ? "exchange"
              : item.direction === "CREDIT"
                ? "credit"
                : "debit";

        return {
          id: item.tx_id,
          title,
          subtitle,
          amount: item.amount_dzd,
          kind,
          timestamp: formatLedgerTime(item.created_at),
          verifiedBy: item.auth_method || "PIN",
          txHash: typeof receipt.tx_hash === "string" ? receipt.tx_hash : undefined,
          challengeId:
            typeof receipt.challenge_id === "string" ? receipt.challenge_id : undefined,
        };
      });
      setTransactions(mappedTxs);

      if (dirRes.recipients.length > 0) {
        const presets = new Map(INITIAL_BENEFICIARIES.map((b) => [b.userId, b]));
        const accents: Array<Beneficiary["accent"]> = ["mint", "coral", "sky", "amber"];
        const merged: Beneficiary[] = dirRes.recipients.map((rec, idx) => {
          const existing = presets.get(rec.user_id);
          if (existing) {
            return {
              ...existing,
              name: rec.full_name || existing.name,
              phone: rec.phone || existing.phone,
            };
          }
          const suffix = (rec.phone || "0000").slice(-4).padStart(4, "0");
          return {
            id: `ben_${rec.user_id}`,
            userId: rec.user_id,
            name: rec.full_name,
            initials: buildInitials(rec.full_name),
            phone: rec.phone,
            cardNumber: `628000123456${suffix}`,
            bankName: "BEA Algérie",
            accent: accents[idx % accents.length],
          };
        });
        setBeneficiaries(merged);
      }

      if (txRes.notifications.length > 0) {
        const syncedNotes: NotificationItem[] = txRes.notifications.slice(0, 8).map((n) => ({
          id: `srv_${n.tx_id}`,
          title: "BEA Ledger Entry",
          body: n.message,
          time: formatLedgerTime(n.timestamp),
          unread: false,
        }));
        setNotifications((prev) => {
          const localUnread = prev.filter((item) => item.unread && !item.id.startsWith("srv_"));
          return [...localUnread, ...syncedNotes];
        });
      }

      return true;
    } catch {
      setSessionToken(null);
      setIsAuthenticated(false);
      return false;
    }
  }, []);

  useEffect(() => {
    let active = true;
    const restoreSession = async () => {
      if (typeof window !== "undefined" && window.location.pathname.startsWith("/admin")) return;
      if (!getSessionToken()) return;
      const ok = await syncWalletFromBackend();
      if (!ok || !active) return;
      try {
        const status = await onboardingApi.getStatus();
        if (active && status.questions && status.questions.length > 0) {
          setInterviewQuestions(status.questions);
        }
      } catch {
        // optional metadata restore
      }
    };
    void restoreSession();
    return () => {
      active = false;
    };
  }, [syncWalletFromBackend]);

  const handleSplashFinish = useCallback(() => {
    setRoute((curr) => {
      if (curr !== "splash") return curr;
      return isAuthRef.current ? "home" : "signin";
    });
  }, []);

  const navigateTo = useCallback(
    (nextRoute: AppRoute) => {
      if (!PUBLIC_ROUTES.has(nextRoute) && !getSessionToken()) {
        setRoute("signin");
        return;
      }
      if (ONBOARDING_ROUTES.has(nextRoute) && digitalIdStatus === "ACTIVE") {
        setRoute("home");
        return;
      }
      if (nextRoute === "id-scan" && idConfirmed && nextOnboardingStep !== "id-scan" && nextOnboardingStep !== "home") {
        setRoute(nextOnboardingStep);
        return;
      }
      setRoute(nextRoute);
    },
    [digitalIdStatus, idConfirmed, nextOnboardingStep]
  );

  const handleSignOut = () => {
    setSessionToken(null);
    setStoredPhone("");
    setIsAuthenticated(false);
    setDigitalIdStatus("PENDING_ID");
    setIdConfirmed(false);
    setNextOnboardingStep("id-scan");
    setIdSummary(null);
    setPendingTransfer(null);
    setIdScanResult(null);
    setSelfieResult(null);
    setTransactions([]);
    setRoute("signin");
  };

  const handleToggleFreeze = async (accountId: string) => {
    const target = accounts.find((a) => a.id === accountId) ?? accounts[0];
    const nextFrozen = !target.frozen;
    try {
      const res = await walletApi.updateCardControls({ card_frozen: nextFrozen });
      setAccounts((prev) =>
        prev.map((acc) => (acc.id === accountId ? { ...acc, frozen: res.card_frozen } : acc))
      );
      setNotifications((prev) => [
        {
          id: `n_freeze_${Date.now()}`,
          title: res.card_frozen ? "Card Frozen" : "Card Unfrozen",
          body: res.notification,
          time: "Just now",
          unread: true,
        },
        ...prev,
      ]);
    } catch {
      setAccounts((prev) =>
        prev.map((acc) => (acc.id === accountId ? { ...acc, frozen: nextFrozen } : acc))
      );
    }
  };

  const handleUpdateCardControls = (accountId: string, patch: Partial<BankAccount>) => {
    setAccounts((prev) =>
      prev.map((acc) => (acc.id === accountId ? { ...acc, ...patch } : acc))
    );
  };

  const handleConfirmTransferSuccess = (payload: {
    txId: string;
    newBalanceDzd: number;
    method: string;
    txHash?: string;
    challengeId?: string;
  }) => {
    if (!pendingTransfer) return;

    setAccounts((prev) =>
      prev.map((acc, idx) =>
        acc.id === pendingTransfer.fromAccountId || idx === 0
          ? { ...acc, balance: payload.newBalanceDzd }
          : acc
      )
    );

    if (
      pendingTransfer.saveBeneficiary &&
      !beneficiaries.some(
        (b) => b.name.toLowerCase() === pendingTransfer.toName.toLowerCase()
      )
    ) {
      setBeneficiaries((prev) => [
        ...prev,
        {
          id: `ben_${Date.now()}`,
          userId: pendingTransfer.recipientId,
          name: pendingTransfer.toName,
          initials: buildInitials(pendingTransfer.toName),
          phone: pendingTransfer.recipientPhone || "",
          cardNumber: pendingTransfer.cardNumber,
          bankName: pendingTransfer.beneficiaryBank ?? "BEA Algérie",
          accent: "amber",
        },
      ]);
    }

    setTransactions((prev) => [
      {
        id: payload.txId,
        title: `Transfer to ${pendingTransfer.toName}`,
        subtitle: pendingTransfer.content,
        amount: pendingTransfer.amount,
        kind: "debit",
        timestamp: "Just now",
        verifiedBy: payload.method,
        txHash: payload.txHash,
        challengeId: payload.challengeId,
      },
      ...prev,
    ]);

    setNotifications((prev) => [
      {
        id: `n_tx_${Date.now()}`,
        title: `Transfer Verified (${payload.method})`,
        body: `Sent ${formatMoney(pendingTransfer.amount)} to ${pendingTransfer.toName}.`,
        time: "Just now",
        unread: true,
      },
      ...prev,
    ]);

    void syncWalletFromBackend();
    setRoute("transfer-success");
  };

  const handleQrPaidSuccess = (
    merchant: string,
    amount: number,
    newBalance: number,
    txId: string
  ) => {
    setAccounts((prev) =>
      prev.map((acc, idx) =>
        acc.id === activeAccount.id || idx === 0 ? { ...acc, balance: newBalance } : acc
      )
    );
    setTransactions((prev) => [
      {
        id: txId,
        title: `QR Pay · ${merchant}`,
        subtitle: "BEA QR Pay",
        amount,
        kind: "debit",
        timestamp: "Just now",
        verifiedBy: "Face ID",
      },
      ...prev,
    ]);
    setNotifications((prev) => [
      {
        id: `n_qr_${Date.now()}`,
        title: "QR Payment Completed",
        body: `Paid ${formatMoney(amount)} to ${merchant} (Face ID).`,
        time: "Just now",
        unread: true,
      },
      ...prev,
    ]);
    void syncWalletFromBackend();
  };

  const handleCompleteExchange = (
    fromCode: string,
    toCode: string,
    fromAmt: number,
    toAmt: number,
    newBalanceDzd: number,
    txId: string
  ) => {
    setAccounts((prev) =>
      prev.map((acc, idx) => (idx === 0 ? { ...acc, balance: newBalanceDzd } : acc))
    );
    setTransactions((prev) => [
      {
        id: txId,
        title: `FX ${fromCode} -> ${toCode}`,
        subtitle: `${formatMoney(fromAmt, fromCode)} to ${formatMoney(toAmt, toCode)}`,
        amount: fromCode === "DZD" ? fromAmt : toCode === "DZD" ? toAmt : fromAmt,
        kind: "exchange",
        timestamp: "Just now",
        verifiedBy: "SESSION",
      },
      ...prev,
    ]);
    setNotifications((prev) => [
      {
        id: `n_fx_${Date.now()}`,
        title: `FX Exchange (${fromCode} -> ${toCode})`,
        body: `Converted ${formatMoney(fromAmt, fromCode)} to ${formatMoney(toAmt, toCode)}.`,
        time: "Just now",
        unread: true,
      },
      ...prev,
    ]);
    void syncWalletFromBackend();
  };

  const shellConfig: Record<
    AppRoute,
    {
      variant: "blue-full" | "blue-header" | "dark-header" | "white-header" | "white-clean";
      title?: string;
      backTo?: AppRoute;
    }
  > = {
    splash: { variant: "blue-full" },
    signin: { variant: "blue-header", title: "Sign in", backTo: "splash" },
    signup: { variant: "blue-header", title: "Sign up", backTo: "signin" },
    forgot: { variant: "white-header", title: "Forgot password", backTo: "signin" },
    "change-password": { variant: "white-header", title: "Change password", backTo: "forgot" },
    "id-scan": { variant: "dark-header", title: "Verify your ID", backTo: "home" },
    "face-verify": {
      variant: "dark-header",
      title: "Face Verification",
      backTo: idConfirmed ? "home" : "id-scan",
    },
    "kyc-docs": { variant: "blue-header", title: "KYC Documents", backTo: "face-verify" },
    "voice-interview": { variant: "blue-header", title: "Voice Interview", backTo: "kyc-docs" },
    home: { variant: "blue-header" },
    transfer: { variant: "white-header", title: "Transfer", backTo: "home" },
    "transfer-confirm": { variant: "white-header", title: "Confirm", backTo: "transfer" },
    "transfer-success": { variant: "white-header", title: "Confirm", backTo: "home" },
    exchange: { variant: "white-header", title: "Exchange", backTo: "home" },
    "qr-pay": { variant: "white-header", title: "QR Pay & Receive", backTo: "home" },
    "card-security": { variant: "white-header", title: "Card & Device Security", backTo: "home" },
  };

  useEffect(() => {
    if (typeof window === "undefined") return;
    const onPopState = () => {
      setAdminMode(window.location.pathname.startsWith("/admin"));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const openAdminPortal = () => {
    if (typeof window !== "undefined") {
      window.history.pushState({}, "", "/admin");
    }
    setAdminMode(true);
  };

  const exitAdminPortal = () => {
    if (typeof window !== "undefined") {
      window.history.pushState({}, "", "/");
    }
    setAdminMode(false);
  };

  const cfg = shellConfig[route];
  void idScanResult;
  void selfieResult;

  if (adminMode) {
    return <AdminPortal onExitToMobile={exitAdminPortal} />;
  }

  return (
    <MobileShell
      currentRoute={route}
      onNavigate={navigateTo}
      variant={cfg.variant}
      title={cfg.title}
      onBack={cfg.backTo ? () => navigateTo(cfg.backTo!) : undefined}
    >
      {route === "splash" && <SplashScreen onFinish={handleSplashFinish} />}

      {route === "signin" && (
        <SignInScreen
          defaultPhone={userPhone}
          onSuccess={({ userId: uid, fullName, phone, digitalIdStatus: status, authMethod }) => {
            setUserId(uid);
            setUserName(fullName);
            setUserPhone(phone);
            setDigitalIdStatus(status);
            setIsAuthenticated(true);
            setUsedDemoSelfie(uid === "bea_demo_karim");
            setIdScanResult(null);
            setSelfieResult(null);
            if (authMethod) {
              setNotifications((prev) => [
                {
                  id: `n_2fa_${Date.now()}`,
                  title: "2FA Sign-In Verified",
                  body: `Authenticated session via ${authMethod.toUpperCase()}.`,
                  time: "Just now",
                  unread: true,
                },
                ...prev,
              ]);
            }
            void syncWalletFromBackend();
            setRoute("home");
          }}
          onGoSignUp={() => setRoute("signup")}
          onGoForgot={() => setRoute("forgot")}
          onOpenAdmin={openAdminPortal}
        />
      )}

      {route === "signup" && (
        <SignUpScreen
          onSuccess={({ userId: uid, fullName, phone }) => {
            setUserId(uid);
            setUserName(fullName);
            setUserPhone(phone);
            setDigitalIdStatus("PENDING_ID");
            setIdConfirmed(false);
            setNextOnboardingStep("id-scan");
            setIdSummary(null);
            setIsAuthenticated(true);
            setUsedDemoSelfie(false);
            setIdScanResult(null);
            setSelfieResult(null);
            setKycDocs(INITIAL_KYC_DOCUMENTS);
            setDeclaredAddress("");
            setInterviewQuestions(DEFAULT_INTERVIEW_QUESTIONS_FR);
            setInterviewClips(null);
            setAccounts((prev) => prev.map((acc) => ({ ...acc, holderName: fullName })));
            void syncWalletFromBackend();
            setRoute("id-scan");
          }}
          onGoSignIn={() => setRoute("signin")}
        />
      )}

      {route === "id-scan" && (
        <IdCardScanScreen
          holderName={userName}
          onComplete={(res) => {
            setIdScanResult(res);
            if (res.fullName) setUserName(res.fullName);
            setIdConfirmed(true);
            setNextOnboardingStep("face-verify");
            setIdSummary({
              full_name: res.fullName,
              nin: res.nin,
              date_of_birth: res.dob,
              mrz_valid: res.mrzValid,
            });
            setRoute("face-verify");
          }}
        />
      )}

      {route === "face-verify" && (
        <FaceVerificationScreen
          onComplete={(res, sampleUsed) => {
            setSelfieResult(res);
            setUsedDemoSelfie(sampleUsed);
            setNextOnboardingStep("kyc-docs");
            setRoute("kyc-docs");
          }}
        />
      )}

      {route === "kyc-docs" && (
        <KycDocumentsScreen
          docs={kycDocs}
          declaredAddress={declaredAddress}
          onUpdateDoc={(index, patch) =>
            setKycDocs((prev) =>
              prev.map((d, i) => (i === index ? { ...d, ...patch } : d))
            )
          }
          onChangeAddress={setDeclaredAddress}
          onComplete={(response: KycDossierResponse, lang) => {
            setInterviewLang(lang);
            if (response.minimum_identity_questions?.length) {
              setInterviewQuestions(response.minimum_identity_questions);
            }
            setInterviewClips(response.audio_clips ?? null);
            setNextOnboardingStep("voice-interview");
            setRoute("voice-interview");
          }}
        />
      )}

      {route === "voice-interview" && (
        <VoiceInterviewScreen
          userName={userName}
          lang={interviewLang}
          questions={interviewQuestions}
          audioClips={interviewClips}
          onFinishOnboarding={(status) => {
            setDigitalIdStatus(status);
            if (status === "ACTIVE") {
              setNextOnboardingStep("home");
            }
            setNotifications((prev) => [
              {
                id: `n_kyc_${Date.now()}`,
                title:
                  status === "ACTIVE"
                    ? "BEA Digital ID Activated"
                    : "BEA KYC Verification Submitted",
                body: `CNIBE, Face Match (Front), 5 KYC Docs & Voice Interview finished (${status}).`,
                time: "Just now",
                unread: true,
              },
              ...prev,
            ]);
            void syncWalletFromBackend();
            setRoute("home");
          }}
        />
      )}

      {route === "forgot" && (
        <ForgotPasswordScreen
          onVerified={({ phone, code }) => {
            setUserPhone(phone);
            setResetCode(code);
            setRoute("change-password");
          }}
        />
      )}

      {route === "change-password" && (
        <ChangePasswordScreen
          phone={userPhone}
          verificationCode={resetCode}
          onDone={() => setRoute("signin")}
        />
      )}

      {route === "home" && (
        <HomeScreen
          userName={userName}
          digitalIdStatus={digitalIdStatus}
          idConfirmed={idConfirmed}
          nextOnboardingStep={nextOnboardingStep}
          idSummary={idSummary}
          accounts={accounts}
          activeCardIdx={activeCardIdx}
          onSelectCardIdx={setActiveCardIdx}
          onToggleFreezeCard={handleToggleFreeze}
          notifications={notifications}
          onMarkNotificationsRead={() =>
            setNotifications((prev) => prev.map((n) => ({ ...n, unread: false })))
          }
          transactions={transactions}
          onRefreshLedger={() => void syncWalletFromBackend()}
          onNavigate={navigateTo}
          onSignOut={handleSignOut}
        />
      )}

      {route === "transfer" && (
        <TransferScreen
          accounts={accounts}
          beneficiaries={beneficiaries}
          onSubmitDraft={(draft) => {
            setPendingTransfer(draft);
            setRoute("transfer-confirm");
          }}
        />
      )}

      {route === "transfer-confirm" &&
        (pendingTransfer ? (
          <TransferConfirmScreen
            draft={pendingTransfer}
            useDemoSelfieFallback={usedDemoSelfie || userId === "bea_demo_karim"}
            onConfirmSuccess={handleConfirmTransferSuccess}
          />
        ) : (
          <TransferScreen
            accounts={accounts}
            beneficiaries={beneficiaries}
            onSubmitDraft={(draft) => {
              setPendingTransfer(draft);
              setRoute("transfer-confirm");
            }}
          />
        ))}

      {route === "transfer-success" &&
        (pendingTransfer ? (
          <TransferSuccessScreen
            draft={pendingTransfer}
            onConfirm={() => {
              setPendingTransfer(null);
              void syncWalletFromBackend();
              setRoute("home");
            }}
          />
        ) : (
          <HomeScreen
            userName={userName}
            digitalIdStatus={digitalIdStatus}
            idConfirmed={idConfirmed}
            nextOnboardingStep={nextOnboardingStep}
            idSummary={idSummary}
            accounts={accounts}
            activeCardIdx={activeCardIdx}
            onSelectCardIdx={setActiveCardIdx}
            onToggleFreezeCard={handleToggleFreeze}
            notifications={notifications}
            onMarkNotificationsRead={() =>
              setNotifications((prev) => prev.map((n) => ({ ...n, unread: false })))
            }
            transactions={transactions}
            onRefreshLedger={() => void syncWalletFromBackend()}
            onNavigate={navigateTo}
            onSignOut={handleSignOut}
          />
        ))}

      {route === "exchange" && (
        <ExchangeScreen onCompleteExchange={handleCompleteExchange} />
      )}

      {route === "qr-pay" && (
        <QrPayScreen
          userName={userName}
          account={activeAccount}
          useDemoSelfieFallback={usedDemoSelfie || userId === "bea_demo_karim"}
          onPaidSuccess={handleQrPaidSuccess}
        />
      )}

      {route === "card-security" && (
        <CardSecurityScreen
          account={activeAccount}
          digitalIdActive={digitalIdStatus === "ACTIVE"}
          onUpdateControls={handleUpdateCardControls}
          onDeactivateDevice={() => {
            setDigitalIdStatus("LOCKED");
            setAccounts((prev) => prev.map((a) => ({ ...a, frozen: true })));
            handleSignOut();
          }}
        />
      )}
    </MobileShell>
  );
}

export default App;
