import { FormEvent, useState } from "react";
import { ArrowLeft, KeyRound, Lock, ShieldCheck } from "lucide-react";
import BeaLogo from "../components/BeaLogo";
import Button from "../components/Button";
import Input from "../components/Input";
import { adminApi } from "../lib/api";

export interface AdminLoginScreenProps {
  onSuccess: (session: { admin_id: string; username: string; role: string }) => void;
  onExitToMobile: () => void;
}

export function AdminLoginScreen({ onSuccess, onExitToMobile }: AdminLoginScreenProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setErrorMsg("Enter your compliance officer username and password.");
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await adminApi.login(username.trim(), password);
      onSuccess({ admin_id: res.admin_id, username: res.username, role: res.role });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-subtle flex flex-col items-center justify-center p-6">
      <div className="w-full max-w-modal rounded-2xl bg-card border border-tertiary shadow-device overflow-hidden">
        <div className="bg-brand-secondary text-inverse px-8 py-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <BeaLogo variant="light" className="h-11" />
            <div>
              <p className="text-label-2 font-bold uppercase tracking-wider text-muted">
                Banque Extérieure d&apos;Algérie
              </p>
              <h1 className="text-heading-3 font-bold text-inverse mt-0.5">
                Compliance &amp; KYC Risk Desk
              </h1>
            </div>
          </div>
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-brand-track text-inverse text-label-2 font-bold shrink-0">
            <ShieldCheck className="w-icon-xs h-icon-xs" aria-hidden="true" />
            RBAC
          </span>
        </div>

        <form onSubmit={handleSubmit} className="p-8 flex flex-col gap-5 bg-card">
          <div className="rounded-lg bg-brand-soft border border-tertiary px-4 py-3 flex items-start gap-3">
            <Lock className="w-icon-s h-icon-s text-brand shrink-0 mt-0.5" aria-hidden="true" />
            <p className="text-label-1 text-primary">
              Sign in with a Compliance Officer credential to inspect CNIBE OCR records, KYC documents,
              facial expression interview telemetry, and manage customer account controls.
            </p>
          </div>

          <Input
            label="Officer Username"
            placeholder="admin"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
          />

          <Input
            label="Officer Password"
            type="password"
            placeholder="••••••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
          />

          {errorMsg && (
            <p role="alert" className="px-3.5 py-2.5 rounded-md bg-coral text-inverse text-label-1 font-medium text-center">
              {errorMsg}
            </p>
          )}

          <div className="flex flex-col gap-2.5 pt-1">
            <Button type="submit" loading={busy} size="lg" className="w-full">
              Sign In to Compliance Portal
            </Button>

            <Button
              type="button"
              variant="secondary"
              size="md"
              startIcon={<KeyRound className="w-icon-xs h-icon-xs" />}
              onClick={() => {
                setUsername("admin");
                setPassword("bea-admin-2026");
              }}
              className="w-full"
            >
              Fill Officer Demo Credentials
            </Button>

            <button
              type="button"
              onClick={onExitToMobile}
              className="mt-2 inline-flex items-center justify-center gap-1.5 text-label-1 font-semibold text-secondary hover:text-brand"
            >
              <ArrowLeft className="w-icon-xs h-icon-xs" aria-hidden="true" />
              Back to Customer Mobile App
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default AdminLoginScreen;
