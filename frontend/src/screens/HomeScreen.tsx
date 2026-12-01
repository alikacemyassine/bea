/*
 * Screen: HomeScreen
 * Figma source: Home.png
 * Generated: 2026-11-27
 */
import { useState } from "react";
import {
  ArrowLeftRight,
  Bell,
  BookUser,
  CheckCircle2,
  CreditCard,
  Eye,
  EyeOff,
  FileSpreadsheet,
  Home,
  Landmark,
  Lock,
  Mail,
  PiggyBank,
  ReceiptText,
  Search,
  Settings,
  ShieldCheck,
  Smartphone,
  Unlock,
  Wallet,
} from "lucide-react";
import ActionTile from "../components/ActionTile";
import BankCard from "../components/BankCard";
import BeaLogo from "../components/BeaLogo";
import Button from "../components/Button";
import Modal from "../components/Modal";
import { formatMoney } from "../data/mockBank";
import { cn } from "../lib/utils";
import { AppRoute, BankAccount, NotificationItem, TransactionRecord } from "../types/bank";

export interface HomeScreenProps {
  userName: string;
  digitalIdStatus: string;
  idConfirmed?: boolean;
  nextOnboardingStep?: AppRoute;
  idSummary?: {
    full_name?: string;
    nin?: string | null;
    date_of_birth?: string | null;
    mrz_valid?: boolean;
  } | null;
  accounts: BankAccount[];
  activeCardIdx: number;
  onSelectCardIdx: (idx: number) => void;
  onToggleFreezeCard: (accountId: string) => void;
  notifications: NotificationItem[];
  onMarkNotificationsRead: () => void;
  transactions: TransactionRecord[];
  onRefreshLedger?: () => void;
  onNavigate: (route: AppRoute) => void;
  onSignOut: () => void;
}

export function HomeScreen({
  userName,
  digitalIdStatus,
  idConfirmed = false,
  nextOnboardingStep = "id-scan",
  idSummary,
  accounts,
  activeCardIdx,
  onSelectCardIdx,
  onToggleFreezeCard,
  notifications,
  onMarkNotificationsRead,
  transactions,
  onRefreshLedger,
  onNavigate,
  onSignOut,
}: HomeScreenProps) {
  const digitalIdActive = digitalIdStatus === "ACTIVE";
  const [hideBalance, setHideBalance] = useState(false);
  const [cardModalOpen, setCardModalOpen] = useState(false);
  const [notifModalOpen, setNotifModalOpen] = useState(false);
  const [historyModalOpen, setHistoryModalOpen] = useState(false);
  const [settingsModalOpen, setSettingsModalOpen] = useState(false);
  const [verifiedIdModalOpen, setVerifiedIdModalOpen] = useState(false);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const activeAccount = accounts[activeCardIdx] ?? accounts[0];
  const unreadCount = notifications.filter((n) => n.unread).length;

  const showQuickNotice = (msg: string) => {
    setToastMsg(msg);
    window.setTimeout(() => setToastMsg(null), 2600);
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-brand-primary">
      {/* Top Cobalt User Bar matching Home.png */}
      <div className="shrink-0 flex items-center justify-between px-6 pt-3 pb-4 text-inverse">
        <div className="flex items-center gap-3.5 min-w-0">
          <BeaLogo variant="light" className="h-10" />
          <div className="min-w-0">
            <h1 className="text-heading-3 font-medium truncate">Hi, {userName}</h1>
            <button
              type="button"
              onClick={() => {
                if (digitalIdActive) setVerifiedIdModalOpen(true);
                else onNavigate(idConfirmed ? nextOnboardingStep : "id-scan");
              }}
              className="text-label-2 text-muted hover:text-inverse underline-offset-2 hover:underline"
            >
              {digitalIdActive
                ? "BEA Algérie · Digital ID Verified ✓"
                : idConfirmed
                  ? "ID Confirmed · Resume KYC →"
                  : digitalIdStatus === "MANUAL_REVIEW"
                    ? "Manual Review Pending · Retry KYC →"
                    : "Complete BEA Digital ID KYC →"}
            </button>
          </div>
        </div>

        <button
          type="button"
          onClick={() => {
            onMarkNotificationsRead();
            setNotifModalOpen(true);
          }}
          aria-label={`Notifications (${unreadCount} unread)`}
          className="relative p-2 rounded-full hover:bg-brand-track focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inverse"
        >
          <Bell className="w-icon-m h-icon-m fill-current" aria-hidden="true" />
          {unreadCount > 0 && (
            <span className="absolute top-1 right-1 size-4 rounded-full bg-coral text-inverse text-label-2 font-bold flex items-center justify-center leading-none">
              {unreadCount}
            </span>
          )}
        </button>
      </div>

      {/* Main White Curved Sheet matching Home.png */}
      <div className="flex-1 min-h-0 overflow-y-auto no-scrollbar bg-primary rounded-t-2xl px-6 pt-4 pb-4 flex flex-col gap-4">
        {toastMsg && (
          <div
            role="status"
            className="px-3.5 py-2.5 rounded-sm bg-brand-soft text-brand text-label-1 font-medium text-center"
          >
            {toastMsg}
          </div>
        )}

        <BankCard
          account={activeAccount}
          hideBalance={hideBalance}
          onCardClick={() => setCardModalOpen(true)}
          onExchangeClick={() => onNavigate("exchange")}
        />

        {/* Card pager dots */}
        <div className="flex items-center justify-center gap-2 -mt-2">
          {accounts.map((acc, idx) => (
            <button
              key={acc.id}
              type="button"
              onClick={() => onSelectCardIdx(idx)}
              aria-label={`Select card ${acc.label}`}
              className={cn(
                "h-1.5 rounded-full transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
                idx === activeCardIdx ? "w-5 bg-brand-primary" : "w-1.5 bg-muted"
              )}
            />
          ))}
        </div>

        {/* 3x3 Quick Action Grid matching Home.png */}
        <div className="grid grid-cols-3 gap-3.5">
          <ActionTile
            accent="brand"
            icon={<Wallet className="w-icon-l h-icon-l" />}
            titleLabel="Account and Card"
            onClick={() => onNavigate("card-security")}
          />
          <ActionTile
            accent="coral"
            icon={<ArrowLeftRight className="w-icon-l h-icon-l" />}
            titleLabel="Transfer"
            onClick={() => onNavigate("transfer")}
          />
          <ActionTile
            accent={digitalIdActive ? "mint" : "sky"}
            icon={digitalIdActive ? <ShieldCheck className="w-icon-l h-icon-l" /> : <Landmark className="w-icon-l h-icon-l" />}
            titleLabel={digitalIdActive ? "Digital ID ✓" : idConfirmed ? "Resume KYC" : "Verify Identity"}
            onClick={() => {
              if (digitalIdActive) setVerifiedIdModalOpen(true);
              else onNavigate(idConfirmed ? nextOnboardingStep : "id-scan");
            }}
          />
          <ActionTile
            accent="amber"
            icon={<Smartphone className="w-icon-l h-icon-l" />}
            titleLabel="Mobile prepaid"
            onClick={() => showQuickNotice("Select QR Pay or Transfer to send instant telecom top-ups.")}
          />
          <ActionTile
            accent="mint"
            icon={<ReceiptText className="w-icon-l h-icon-l" />}
            titleLabel="QR Pay"
            onClick={() => onNavigate("qr-pay")}
          />
          <ActionTile
            accent="brand"
            icon={<PiggyBank className="w-icon-l h-icon-l" />}
            titleLabel="Exchange"
            onClick={() => onNavigate("exchange")}
          />
          <ActionTile
            accent="amber"
            icon={<CreditCard className="w-icon-l h-icon-l" />}
            titleLabel="Credit card"
            onClick={() => onSelectCardIdx((activeCardIdx + 1) % accounts.length)}
          />
          <ActionTile
            accent="brand"
            icon={<FileSpreadsheet className="w-icon-l h-icon-l" />}
            titleLabel="Transaction report"
            onClick={() => setHistoryModalOpen(true)}
          />
          <ActionTile
            accent="coral"
            icon={<BookUser className="w-icon-l h-icon-l" />}
            titleLabel="Beneficiary"
            onClick={() => onNavigate("transfer")}
          />
        </div>
      </div>

      {/* Bottom Tab Bar matching Home.png */}
      <nav
        aria-label="Primary app navigation"
        className="shrink-0 bg-primary border-t border-tertiary px-6 py-2.5 flex items-center justify-between shadow-sheet"
      >
        <button
          type="button"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-brand-primary text-inverse text-label-1 font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
        >
          <Home className="w-icon-s h-icon-s" aria-hidden="true" />
          <span>Home</span>
        </button>

        <button
          type="button"
          onClick={() => onNavigate("exchange")}
          aria-label="Search or Currency Exchange"
          className="p-2.5 rounded-full text-secondary hover:bg-brand-soft hover:text-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
        >
          <Search className="w-icon-m h-icon-m" aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={() => {
            onMarkNotificationsRead();
            setNotifModalOpen(true);
          }}
          aria-label="Messages and Alerts"
          className="p-2.5 rounded-full text-secondary hover:bg-brand-soft hover:text-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
        >
          <Mail className="w-icon-m h-icon-m" aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={() => setSettingsModalOpen(true)}
          aria-label="Account and Security Settings"
          className="p-2.5 rounded-full text-secondary hover:bg-brand-soft hover:text-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
        >
          <Settings className="w-icon-m h-icon-m" aria-hidden="true" />
        </button>
      </nav>

      {/* Account & Card Controls Sheet */}
      <Modal open={cardModalOpen} onClose={() => setCardModalOpen(false)} title="Account & Card Controls">
        <div className="flex flex-col gap-4">
          <div className="p-4 rounded-md bg-brand-soft flex items-center justify-between">
            <div>
              <p className="text-label-1 text-secondary">{activeAccount.tier}</p>
              <p className="text-body-1 font-semibold text-primary">{activeAccount.maskedNumber}</p>
            </div>
            <span className="text-heading-3 font-bold text-brand">
              {hideBalance ? "••••••" : formatMoney(activeAccount.balance, activeAccount.currency)}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Button
              variant="secondary"
              size="md"
              startIcon={hideBalance ? <Eye className="w-icon-s h-icon-s" /> : <EyeOff className="w-icon-s h-icon-s" />}
              onClick={() => setHideBalance((v) => !v)}
            >
              {hideBalance ? "Show Balance" : "Hide Balance"}
            </Button>

            <Button
              variant={activeAccount.frozen ? "primary" : "danger"}
              size="md"
              startIcon={activeAccount.frozen ? <Unlock className="w-icon-s h-icon-s" /> : <Lock className="w-icon-s h-icon-s" />}
              onClick={() => onToggleFreezeCard(activeAccount.id)}
            >
              {activeAccount.frozen ? "Unfreeze Card" : "Freeze Card"}
            </Button>
          </div>
        </div>
      </Modal>

      {/* Transaction History Modal */}
      <Modal open={historyModalOpen} onClose={() => setHistoryModalOpen(false)} title="Transaction Report">
        <div className="flex flex-col gap-3">
          {onRefreshLedger && (
            <div className="flex justify-end">
              <Button variant="ghost" size="sm" onClick={onRefreshLedger}>
                Sync from BEA Ledger
              </Button>
            </div>
          )}
          {transactions.length === 0 ? (
            <p className="text-body-2 text-secondary text-center py-6">
              No transactions recorded yet on this account.
            </p>
          ) : (
            transactions.map((tx) => (
              <div
                key={tx.id}
                className="flex items-center justify-between gap-3 p-3 rounded-md border border-secondary"
              >
                <div className="min-w-0">
                  <p className="text-body-2 font-semibold text-primary truncate">{tx.title}</p>
                  <p className="text-label-1 text-secondary truncate">
                    {tx.subtitle} · {tx.timestamp} · {tx.verifiedBy}
                  </p>
                  {tx.txHash && (
                    <p className="text-label-2 text-tertiary font-mono truncate">
                      SHA-256: {tx.txHash.slice(0, 14)}…
                    </p>
                  )}
                </div>
                <span
                  className={cn(
                    "text-body-2 font-bold shrink-0",
                    tx.kind === "credit" ? "text-success" : "text-coral"
                  )}
                >
                  {tx.kind === "credit" ? "+" : "-"}
                  {formatMoney(tx.amount)}
                </span>
              </div>
            ))
          )}
        </div>
      </Modal>

      {/* Notifications Drawer */}
      <Modal open={notifModalOpen} onClose={() => setNotifModalOpen(false)} title="Notifications">
        <div className="flex flex-col gap-3">
          {notifications.map((n) => (
            <div key={n.id} className="p-3.5 rounded-md bg-subtle border border-secondary flex flex-col gap-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-body-2 font-semibold text-primary">{n.title}</span>
                <span className="text-label-2 text-tertiary">{n.time}</span>
              </div>
              <p className="text-label-1 text-secondary">{n.body}</p>
            </div>
          ))}
        </div>
      </Modal>

      {/* Security & Settings Modal */}
      <Modal open={settingsModalOpen} onClose={() => setSettingsModalOpen(false)} title="Security Settings">
        <div className="flex flex-col gap-4">
          <div className="p-3.5 rounded-md bg-brand-soft flex items-center gap-3">
            <ShieldCheck className="w-icon-m h-icon-m text-brand shrink-0" aria-hidden="true" />
            <div>
              <p className="text-body-2 font-semibold text-primary">BEA Zero-Trust Digital ID</p>
              <p className="text-label-1 text-secondary">Double Auth (2FA), Face ID &amp; OTP active</p>
            </div>
          </div>

          <Button
            variant="secondary"
            size="md"
            onClick={() => {
              setSettingsModalOpen(false);
              onNavigate("card-security");
            }}
          >
            Card Controls &amp; Device Lock
          </Button>
          <Button
            variant="secondary"
            size="md"
            onClick={() => {
              setSettingsModalOpen(false);
              onNavigate("change-password");
            }}
          >
            Change Password
          </Button>
          <Button
            variant="danger"
            size="md"
            onClick={() => {
              setSettingsModalOpen(false);
              onSignOut();
            }}
          >
            Sign Out
          </Button>
        </div>
      </Modal>

      {/* Verified Digital ID Modal (prevents duplicate card confirmation) */}
      <Modal
        open={verifiedIdModalOpen}
        onClose={() => setVerifiedIdModalOpen(false)}
        title="BEA Digital Identity Verified"
      >
        <div className="flex flex-col gap-3.5">
          <div className="p-3.5 rounded-md bg-brand-soft border border-mint flex items-center gap-3">
            <CheckCircle2 className="w-icon-m h-icon-m text-success shrink-0" aria-hidden="true" />
            <div>
              <p className="text-body-2 font-bold text-primary">National ID &amp; Biometrics Confirmed</p>
              <p className="text-label-1 text-secondary">
                Already verified during onboarding · duplicate scan locked.
              </p>
            </div>
          </div>

          <div className="p-3.5 rounded-md border border-secondary flex flex-col gap-1.5 text-label-1 text-primary">
            <div className="flex justify-between gap-2">
              <span className="text-secondary">Holder</span>
              <b>{idSummary?.full_name || userName}</b>
            </div>
            {idSummary?.nin && (
              <div className="flex justify-between gap-2">
                <span className="text-secondary">NIN</span>
                <b>{idSummary.nin}</b>
              </div>
            )}
            {idSummary?.date_of_birth && (
              <div className="flex justify-between gap-2">
                <span className="text-secondary">Date of Birth</span>
                <b>{idSummary.date_of_birth}</b>
              </div>
            )}
            <div className="flex justify-between gap-2">
              <span className="text-secondary">Biometric Vault</span>
              <b className="text-brand">AES-256-GCM Active</b>
            </div>
          </div>

          <Button size="md" onClick={() => setVerifiedIdModalOpen(false)}>
            Done
          </Button>
        </div>
      </Modal>
    </div>
  );
}

export default HomeScreen;
