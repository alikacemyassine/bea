import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  FileCheck2,
  History,
  LayoutDashboard,
  Lock,
  LogOut,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Users,
} from "lucide-react";
import BeaLogo from "../components/BeaLogo";
import Button from "../components/Button";
import {
  adminApi,
  AdminAuditEntry,
  AdminStatsResponse,
  AdminUserSummary,
  getAdminToken,
} from "../lib/api";
import { cn } from "../lib/utils";
import AdminLoginScreen from "./AdminLoginScreen";
import AdminUserCockpit from "./AdminUserCockpit";

export interface AdminPortalProps {
  onExitToMobile: () => void;
}

type AdminSection = "overview" | "users" | "queue" | "audit";

function badgeClassForUser(user: AdminUserSummary): string {
  if (user.is_locked) return "bg-coral text-inverse";
  if (user.digital_id_status === "ACTIVE") return "bg-mint text-primary";
  if (user.digital_id_status === "MANUAL_REVIEW") return "bg-amber text-primary";
  if (user.digital_id_status === "REJECTED") return "bg-coral text-inverse";
  return "bg-brand-soft text-brand";
}

function formatDzd(val: number): string {
  return `${Number(val || 0).toLocaleString("en-US", { maximumFractionDigits: 0 })} DZD`;
}

export function AdminPortal({ onExitToMobile }: AdminPortalProps) {
  const [hasToken, setHasToken] = useState<boolean>(() => Boolean(getAdminToken()));
  const [section, setSection] = useState<AdminSection>("overview");
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);

  const [stats, setStats] = useState<AdminStatsResponse | null>(null);
  const [users, setUsers] = useState<AdminUserSummary[]>([]);
  const [audits, setAudits] = useState<AdminAuditEntry[]>([]);
  const [searchQ, setSearchQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadDashboardData = async () => {
    if (!getAdminToken()) {
      setHasToken(false);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const [sRes, uRes, aRes] = await Promise.all([
        adminApi.stats(),
        adminApi.users({ limit: 250 }),
        adminApi.auditLogs(undefined, 100),
      ]);
      setStats(sRes);
      setUsers(uRes.items || []);
      setAudits(aRes.items || []);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load compliance dashboard";
      if (!getAdminToken()) {
        setHasToken(false);
      } else {
        setErrorMsg(msg);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (hasToken) {
      void loadDashboardData();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasToken]);

  const filteredUsers = useMemo(() => {
    const q = searchQ.trim().toLowerCase();
    return users.filter((u) => {
      if (section === "queue" && u.digital_id_status !== "MANUAL_REVIEW" && !u.is_locked && !u.card_frozen) {
        return false;
      }
      if (statusFilter !== "ALL") {
        if (statusFilter === "LOCKED" && !u.is_locked) return false;
        if (statusFilter === "FROZEN" && !u.card_frozen) return false;
        if (!["LOCKED", "FROZEN"].includes(statusFilter) && u.digital_id_status !== statusFilter) return false;
      }
      if (!q) return true;
      return (
        u.full_name.toLowerCase().includes(q) ||
        u.phone.toLowerCase().includes(q) ||
        u.user_id.toLowerCase().includes(q) ||
        (u.nin || "").toLowerCase().includes(q)
      );
    });
  }, [users, searchQ, statusFilter, section]);

  const attentionUsers = useMemo(
    () =>
      users
        .filter((u) => u.digital_id_status === "MANUAL_REVIEW" || u.is_locked || u.card_frozen || u.digital_id_status === "REJECTED")
        .slice(0, 6),
    [users],
  );

  if (!hasToken) {
    return (
      <AdminLoginScreen
        onSuccess={() => setHasToken(true)}
        onExitToMobile={onExitToMobile}
      />
    );
  }

  return (
    <div className="min-h-screen bg-subtle text-primary flex flex-col lg:flex-row">
      {/* Enterprise Navigation Sidebar */}
      <aside className="w-full lg:w-60 shrink-0 bg-brand-secondary text-inverse flex flex-col justify-between p-5 gap-6">
        <div className="flex flex-col gap-6">
          <div className="flex items-center gap-3 pb-4 border-b border-brand">
            <BeaLogo variant="light" className="h-10" />
            <div>
              <p className="text-body-2 font-bold text-inverse leading-tight">BEA Compliance</p>
              <p className="text-label-2 text-muted">KYC &amp; Risk Portal</p>
            </div>
          </div>

          <nav aria-label="Compliance Navigation" className="flex flex-col gap-1.5">
            {[
              { id: "overview" as const, label: "Overview", icon: LayoutDashboard },
              { id: "users" as const, label: "All Users & KYC", icon: Users },
              { id: "queue" as const, label: "Review & Alerts", icon: ShieldAlert },
              { id: "audit" as const, label: "Audit Trail", icon: History },
            ].map((item) => {
              const Icon = item.icon;
              const active = !selectedUserId && section === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setSelectedUserId(null);
                    setSection(item.id);
                    if (item.id !== "queue") setStatusFilter("ALL");
                  }}
                  className={cn(
                    "w-full flex items-center justify-between px-3.5 py-2.5 rounded-lg text-body-3 font-semibold transition-colors text-left",
                    active
                      ? "bg-brand-primary text-inverse border-l-4 border-focus"
                      : "text-muted hover:bg-brand-track hover:text-inverse",
                  )}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="w-icon-s h-icon-s shrink-0" aria-hidden="true" />
                    {item.label}
                  </span>
                  {item.id === "queue" && stats && stats.manual_review_count + stats.locked_count > 0 && (
                    <span className="px-2 py-0.5 rounded-full bg-coral text-inverse text-label-2 font-bold">
                      {stats.manual_review_count + stats.locked_count}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="flex flex-col gap-2 pt-4 border-t border-brand">
          {stats && (
            <div className="px-3 py-2 rounded-lg bg-brand-track text-label-2">
              <p className="text-muted">Signed in as</p>
              <p className="font-bold text-inverse truncate">{stats.admin_id}</p>
            </div>
          )}
          <button
            type="button"
            onClick={onExitToMobile}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-label-1 font-medium text-muted hover:bg-brand-track hover:text-inverse"
          >
            <ArrowLeft className="w-icon-xs h-icon-xs" aria-hidden="true" />
            Customer Mobile App
          </button>
          <button
            type="button"
            onClick={() => {
              adminApi.logout();
              setHasToken(false);
            }}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-label-1 font-medium text-coral hover:bg-brand-track"
          >
            <LogOut className="w-icon-xs h-icon-xs" aria-hidden="true" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content Workspace */}
      <main className="flex-1 min-w-0 p-6 lg:p-8">
        <div className="max-w-admin mx-auto flex flex-col gap-6">
          {/* Sticky Top Bar */}
          {!selectedUserId && (
            <header className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h1 className="text-heading-1 font-bold text-primary">
                  {section === "overview"
                    ? "Compliance & Digital ID Overview"
                    : section === "users"
                      ? "Customer Directory & KYC Dossiers"
                      : section === "queue"
                        ? "Manual Review & Risk Alerts"
                        : "Immutable Officer Audit Trail"}
                </h1>
                <p className="text-body-3 text-secondary mt-0.5">
                  Real-time CNIBE OCR storage, facial expression telemetry, biometric verification, and account controls
                </p>
              </div>
              <Button
                size="sm"
                variant="secondary"
                loading={loading}
                startIcon={<RefreshCw className="w-icon-xs h-icon-xs" />}
                onClick={() => void loadDashboardData()}
              >
                Refresh Live Data
              </Button>
            </header>
          )}

          {errorMsg && (
            <div role="alert" className="rounded-xl bg-coral text-inverse px-4 py-3 text-body-3 font-medium flex items-center gap-2">
              <AlertTriangle className="w-icon-s h-icon-s shrink-0" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Deep Single-User Compliance Cockpit */}
          {selectedUserId ? (
            <AdminUserCockpit
              userId={selectedUserId}
              onBack={() => setSelectedUserId(null)}
              onUserUpdated={() => void loadDashboardData()}
            />
          ) : section === "overview" ? (
            <div className="flex flex-col gap-6">
              {/* Primary KPI Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
                <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-2">
                  <div className="flex items-center justify-between text-secondary">
                    <span className="text-label-1 font-semibold">Total Customers</span>
                    <Users className="w-icon-s h-icon-s text-sky" aria-hidden="true" />
                  </div>
                  <p className="text-display-1 font-bold text-primary">{stats?.total_users ?? users.length}</p>
                  <p className="text-label-2 text-success font-semibold">
                    {stats?.active_count ?? 0} Active Digital IDs
                  </p>
                </div>

                <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-2">
                  <div className="flex items-center justify-between text-secondary">
                    <span className="text-label-1 font-semibold">Pending / Review</span>
                    <ShieldAlert className="w-icon-s h-icon-s text-warning" aria-hidden="true" />
                  </div>
                  <p className="text-display-1 font-bold text-primary">
                    {(stats?.manual_review_count ?? 0) + (stats?.pending_count ?? 0)}
                  </p>
                  <p className="text-label-2 text-warning font-semibold">
                    {stats?.manual_review_count ?? 0} Manual Review · {stats?.rejected_count ?? 0} Rejected
                  </p>
                </div>

                <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-2">
                  <div className="flex items-center justify-between text-secondary">
                    <span className="text-label-1 font-semibold">Security Controls</span>
                    <Lock className="w-icon-s h-icon-s text-coral" aria-hidden="true" />
                  </div>
                  <p className="text-display-1 font-bold text-primary">
                    {(stats?.locked_count ?? 0) + (stats?.frozen_count ?? 0)}
                  </p>
                  <p className="text-label-2 text-coral font-semibold">
                    {stats?.locked_count ?? 0} Stopped/Locked · {stats?.frozen_count ?? 0} Frozen Cards
                  </p>
                </div>

                <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-2">
                  <div className="flex items-center justify-between text-secondary">
                    <span className="text-label-1 font-semibold">24h Debit Volume</span>
                    <Activity className="w-icon-s h-icon-s text-sky" aria-hidden="true" />
                  </div>
                  <p className="text-heading-2 font-bold text-brand mt-1">
                    {formatDzd(stats?.tx_volume_24h_dzd ?? 0)}
                  </p>
                  <p className="text-label-2 text-secondary font-medium">
                    {stats?.tx_count_24h ?? 0} biometrically authorized transfers
                  </p>
                </div>
              </div>

              {/* Secondary Telemetry Strip */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="rounded-xl bg-card border border-tertiary shadow-card p-4 flex items-center gap-3.5">
                  <div className="size-10 rounded-lg bg-brand-soft flex items-center justify-center text-sky shrink-0">
                    <FileCheck2 className="w-icon-m h-icon-m" aria-hidden="true" />
                  </div>
                  <div>
                    <p className="text-label-2 text-secondary">Stored OCR &amp; ID Documents</p>
                    <p className="text-heading-3 font-bold text-primary">{stats?.documents_count ?? 0} Documents</p>
                  </div>
                </div>
                <div className="rounded-xl bg-card border border-tertiary shadow-card p-4 flex items-center gap-3.5">
                  <div className="size-10 rounded-lg bg-mint flex items-center justify-center text-inverse shrink-0">
                    <ShieldCheck className="w-icon-m h-icon-m" aria-hidden="true" />
                  </div>
                  <div>
                    <p className="text-label-2 text-secondary">Avg. Onboarding AI Confidence</p>
                    <p className="text-heading-3 font-bold text-primary">{stats?.avg_confidence_score ?? 0}%</p>
                  </div>
                </div>
                <div className="rounded-xl bg-card border border-tertiary shadow-card p-4 flex items-center gap-3.5">
                  <div className="size-10 rounded-lg bg-brand-soft flex items-center justify-center text-sky shrink-0">
                    <CreditCard className="w-icon-m h-icon-m" aria-hidden="true" />
                  </div>
                  <div>
                    <p className="text-label-2 text-secondary">Total Custody Liquidity</p>
                    <p className="text-heading-3 font-bold text-primary">{formatDzd(stats?.total_balance_dzd ?? 0)}</p>
                  </div>
                </div>
              </div>

              {/* Split View: Cases Requiring Attention + Quick Customer Access */}
              <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
                <div className="xl:col-span-6 rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-4">
                  <div className="flex items-center justify-between">
                    <h2 className="text-body-1 font-bold text-primary">Risk &amp; Review Attention Queue</h2>
                    <button
                      type="button"
                      onClick={() => setSection("queue")}
                      className="text-label-1 font-semibold text-brand hover:underline"
                    >
                      View all
                    </button>
                  </div>
                  {attentionUsers.length === 0 ? (
                    <div className="py-8 text-center flex flex-col items-center gap-2 text-secondary">
                      <CheckCircle2 className="w-icon-m h-icon-m text-success" aria-hidden="true" />
                      <p className="text-body-3 font-medium text-primary">All accounts are clean — no flagged reviews pending.</p>
                    </div>
                  ) : (
                    <div className="divide-y divide-tertiary">
                      {attentionUsers.map((u) => (
                        <div key={u.user_id} className="py-3 flex items-center justify-between gap-3">
                          <div className="min-w-0">
                            <p className="text-body-3 font-bold text-primary truncate">{u.full_name}</p>
                            <p className="text-label-2 text-secondary truncate">
                              {u.phone} · {u.nin || "NIN pending"} · {u.documents_count} docs
                            </p>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <span className={cn("px-2.5 py-0.5 rounded-full text-label-2 font-bold", badgeClassForUser(u))}>
                              {u.is_locked ? "LOCKED" : u.digital_id_status}
                            </span>
                            <Button size="sm" variant="secondary" onClick={() => setSelectedUserId(u.user_id)}>
                              Inspect
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="xl:col-span-6 rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-4">
                  <div className="flex items-center justify-between">
                    <h2 className="text-body-1 font-bold text-primary">Recent Customer Dossiers</h2>
                    <button
                      type="button"
                      onClick={() => setSection("users")}
                      className="text-label-1 font-semibold text-brand hover:underline"
                    >
                      Open Directory
                    </button>
                  </div>
                  <div className="divide-y divide-tertiary">
                    {users.slice(0, 6).map((u) => (
                      <div key={u.user_id} className="py-3 flex items-center justify-between gap-3">
                        <div className="min-w-0">
                          <p className="text-body-3 font-bold text-primary truncate">{u.full_name}</p>
                          <p className="text-label-2 text-secondary truncate">
                            Balance: {formatDzd(u.balance_dzd)} · Confidence:{" "}
                            {u.confidence_score !== null ? `${u.confidence_score}%` : "—"} · Stress:{" "}
                            {u.stress_level || "n/a"}
                          </p>
                        </div>
                        <Button size="sm" variant="ghost" onClick={() => setSelectedUserId(u.user_id)}>
                          Inspect →
                        </Button>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          ) : section === "audit" ? (
            <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-4">
              {audits.length === 0 ? (
                <p className="py-12 text-center text-body-2 text-secondary">
                  No compliance officer audit events logged yet.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse">
                    <thead>
                      <tr className="border-b border-tertiary text-label-2 font-bold uppercase text-secondary">
                        <th className="py-2.5 pr-4">Timestamp</th>
                        <th className="py-2.5 pr-4">Officer</th>
                        <th className="py-2.5 pr-4">Customer</th>
                        <th className="py-2.5 pr-4">Action</th>
                        <th className="py-2.5 pr-4">Reason</th>
                        <th className="py-2.5 text-right">Dossier</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-tertiary text-label-1">
                      {audits.map((a) => (
                        <tr key={a.log_id} className="hover:bg-subtle">
                          <td className="py-3 pr-4 text-secondary whitespace-nowrap">
                            {a.created_at.slice(0, 19).replace("T", " ")}
                          </td>
                          <td className="py-3 pr-4 font-semibold text-primary">{a.admin_id}</td>
                          <td className="py-3 pr-4">
                            <p className="font-semibold text-primary">{a.full_name || a.target_user_id}</p>
                            <p className="text-label-2 text-secondary">{a.phone || a.target_user_id}</p>
                          </td>
                          <td className="py-3 pr-4">
                            <span className="px-2.5 py-0.5 rounded-full bg-brand-soft text-brand text-label-2 font-bold">
                              {a.action}
                            </span>
                          </td>
                          <td className="py-3 pr-4 text-primary">{a.reason}</td>
                          <td className="py-3 text-right">
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setSelectedUserId(a.target_user_id)}
                            >
                              Inspect
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ) : (
            /* USERS DIRECTORY & MANUAL REVIEW QUEUE */
            <div className="rounded-xl bg-card border border-tertiary shadow-card p-5 flex flex-col gap-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="relative flex-1 min-w-24">
                  <Search className="w-icon-s h-icon-s text-tertiary absolute left-3 top-3" aria-hidden="true" />
                  <input
                    type="search"
                    value={searchQ}
                    onChange={(e) => setSearchQ(e.target.value)}
                    placeholder="Search customer by name, phone, NIN, or user ID..."
                    className="w-full h-11 pl-10 pr-4 rounded-lg border border-tertiary bg-primary text-body-3 text-primary placeholder:text-placeholder focus:outline-none focus:border-brand"
                  />
                </div>
                {section === "users" && (
                  <div className="flex flex-wrap gap-1.5">
                    {["ALL", "ACTIVE", "MANUAL_REVIEW", "PENDING", "LOCKED", "FROZEN", "REJECTED"].map((chip) => (
                      <button
                        key={chip}
                        type="button"
                        onClick={() => setStatusFilter(chip)}
                        className={cn(
                          "px-3 py-1.5 rounded-full text-label-2 font-bold transition-colors",
                          statusFilter === chip
                            ? "bg-brand-primary text-inverse"
                            : "bg-subtle text-secondary hover:bg-brand-soft hover:text-brand",
                        )}
                      >
                        {chip}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-tertiary text-label-2 font-bold uppercase text-secondary">
                      <th className="py-3 pr-4">Customer</th>
                      <th className="py-3 pr-4">NIN</th>
                      <th className="py-3 pr-4">Status</th>
                      <th className="py-3 pr-4">AI &amp; Stress</th>
                      <th className="py-3 pr-4">Docs / Tx</th>
                      <th className="py-3 pr-4 text-right">Balance</th>
                      <th className="py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-tertiary text-label-1">
                    {filteredUsers.length === 0 ? (
                      <tr>
                        <td colSpan={7} className="py-10 text-center text-secondary">
                          No customers match the current search or filter.
                        </td>
                      </tr>
                    ) : (
                      filteredUsers.map((u) => (
                        <tr key={u.user_id} className="hover:bg-subtle">
                          <td className="py-3.5 pr-4">
                            <p className="font-bold text-primary">{u.full_name}</p>
                            <p className="text-label-2 text-secondary">
                              {u.phone} · {u.user_id}
                            </p>
                          </td>
                          <td className="py-3.5 pr-4 font-mono text-label-2 text-primary">
                            {u.nin || "—"}
                          </td>
                          <td className="py-3.5 pr-4">
                            <div className="flex flex-wrap gap-1.5">
                              <span className={cn("px-2.5 py-0.5 rounded-full text-label-2 font-bold", badgeClassForUser(u))}>
                                {u.is_locked ? "LOCKED" : u.digital_id_status}
                              </span>
                              {u.card_frozen && (
                                <span className="px-2 py-0.5 rounded-full bg-amber text-primary text-label-2 font-bold">
                                  FROZEN
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="py-3.5 pr-4">
                            <p className="font-semibold text-primary">
                              {u.confidence_score !== null ? `${u.confidence_score}%` : "—"}{" "}
                              {u.face_match_status ? `· ${u.face_match_status}` : ""}
                            </p>
                            <p className="text-label-2 text-secondary">
                              Stress: {u.stress_level || "unavailable"}
                            </p>
                          </td>
                          <td className="py-3.5 pr-4 text-secondary">
                            {u.documents_count} docs · {u.tx_count} tx
                          </td>
                          <td className="py-3.5 pr-4 text-right font-bold text-primary whitespace-nowrap">
                            {formatDzd(u.balance_dzd)}
                          </td>
                          <td className="py-3.5 text-right">
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setSelectedUserId(u.user_id)}
                            >
                              Inspect Dossier
                            </Button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

export default AdminPortal;
