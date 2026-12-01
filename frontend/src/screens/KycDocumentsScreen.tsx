/*
 * Screen: KycDocumentsScreen
 * Guided one-by-one BEA KYC document upload wizard wired to real POST /api/v1/onboarding/kyc-dossier/upload
 * Generated: 2026-11-27
 */
import React, { useRef, useState } from "react";
import { CheckCircle2, ChevronLeft, ChevronRight, FileText, Loader2, Sparkles, Upload } from "lucide-react";
import Button from "../components/Button";
import Input from "../components/Input";
import { onboardingApi } from "../lib/api";
import { cn } from "../lib/utils";
import { KycDocSlot, KycDossierResponse } from "../types/bank";

export interface KycDocumentsScreenProps {
  docs: KycDocSlot[];
  declaredAddress: string;
  onUpdateDoc: (index: number, patch: Partial<KycDocSlot>) => void;
  onChangeAddress: (address: string) => void;
  onComplete: (response: KycDossierResponse, lang: "fr" | "en") => void;
}

const SAMPLE_FILES: Record<string, { file: string; summary: string }> = {
  residence: {
    file: "01_certificat_residence_apc.pdf",
    summary: "Real BEA PDF Fixture · Alger Centre · 16 Rue Didouche Mourad",
  },
  birth_s12: {
    file: "02_extrait_naissance_s12.pdf",
    summary: "Real BEA PDF Fixture · Extrait de Naissance S12",
  },
  sonelgaz: {
    file: "03_facture_sonelgaz_domicile.pdf",
    summary: "Real BEA PDF Fixture · Facture Sonelgaz",
  },
  work_payslip: {
    file: "04_attestation_travail_fiche_paie.pdf",
    summary: "Real BEA PDF Fixture · El Djazair Tech Solutions",
  },
  kyc_form: {
    file: "05_formulaire_kyc_bea.pdf",
    summary: "Real BEA PDF Fixture · Formulaire KYC BEA Algérie",
  },
};

export function KycDocumentsScreen({
  docs,
  declaredAddress,
  onUpdateDoc,
  onChangeAddress,
  onComplete,
}: KycDocumentsScreenProps) {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [lang, setLang] = useState<"fr" | "en">("fr");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const docsRef = useRef(docs);
  docsRef.current = docs;
  const inFlightRef = useRef<Map<string, Promise<void>>>(new Map());
  const slotNonceRef = useRef<Map<string, number>>(new Map());
  const submittingRef = useRef(false);

  const currentDoc = docs[currentIndex];
  const uploadedCount = docs.filter((d) => d.status === "uploaded").length;
  const ocrReadyCount = docs.filter((d) => d.ocrStatus === "done").length;
  const ocrProcessingCount = docs.filter((d) => d.ocrStatus === "processing").length;
  const allUploaded = uploadedCount === docs.length;
  const canFinish = allUploaded && declaredAddress.trim().length >= 5 && !submitting;

  const kickOffDeepOcr = (slotIndex: number, slotId: string, opts: { file?: File; sampleKey?: string }) => {
    const nextNonce = (slotNonceRef.current.get(slotId) ?? 0) + 1;
    slotNonceRef.current.set(slotId, nextNonce);

    const job = (async () => {
      try {
        const res = await onboardingApi.processSingleKycDoc({
          slotId,
          file: opts.file,
          sampleKey: opts.sampleKey,
        });
        if (slotNonceRef.current.get(slotId) !== nextNonce) return;
        const flagSummary =
          res.document_flags.length > 0 ? res.document_flags.slice(0, 2).join(", ") : "checked";
        onUpdateDoc(slotIndex, {
          fileHash: res.file_hash,
          ocrStatus: "done",
          ocrSummary: `Deep OCR ready (${res.pages_count}p · ${res.ocr_chars} chars · ${flagSummary})`,
          previewSummary: `Deep OCR ✓ · ${res.pages_count}p · ${res.ocr_chars} chars (${flagSummary})`,
        });
      } catch (err) {
        if (slotNonceRef.current.get(slotId) !== nextNonce) return;
        onUpdateDoc(slotIndex, {
          fileHash: undefined,
          ocrStatus: "error",
          ocrSummary: err instanceof Error ? err.message : "Background OCR queued for final step",
        });
      } finally {
        if (slotNonceRef.current.get(slotId) === nextNonce) {
          inFlightRef.current.delete(slotId);
        }
      }
    })();

    inFlightRef.current.set(slotId, job);
  };

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const idx = currentIndex;
    const slotId = docs[idx].id;
    onUpdateDoc(idx, {
      status: "uploaded",
      file,
      sampleKey: undefined,
      fileName: file.name,
      fileHash: undefined,
      ocrStatus: "processing",
      previewSummary: `Selected (${Math.max(1, Math.round(file.size / 1024))} KB) — running Deep OCR now...`,
    });
    kickOffDeepOcr(idx, slotId, { file });
    e.target.value = "";
  };

  const attachSample = () => {
    const idx = currentIndex;
    const doc = docs[idx];
    const sample = SAMPLE_FILES[doc.id] ?? {
      file: `${doc.id}.pdf`,
      summary: "BEA Demo PDF attached",
    };
    onUpdateDoc(idx, {
      status: "uploaded",
      file: undefined,
      sampleKey: doc.id,
      fileName: sample.file,
      fileHash: undefined,
      ocrStatus: "processing",
      previewSummary: `${sample.summary} · running Deep OCR now...`,
    });
    kickOffDeepOcr(idx, doc.id, { sampleKey: doc.id });
    if (!declaredAddress.trim()) {
      onChangeAddress("16 Rue Didouche Mourad, Alger Centre");
    }
  };

  const handleSubmitDossier = async () => {
    if (!canFinish || submittingRef.current) return;
    submittingRef.current = true;
    setErrorMsg(null);
    setSubmitting(true);
    try {
      if (inFlightRef.current.size > 0) {
        await Promise.allSettled([...inFlightRef.current.values()]);
      }
      const latestDocs = docsRef.current;
      const cachedHashes = latestDocs
        .map((d) => d.fileHash)
        .filter((h): h is string => Boolean(h));
      const uncachedDocs = latestDocs.filter((d) => !d.fileHash);
      const files = uncachedDocs.map((d) => d.file).filter((f): f is File => Boolean(f));
      const sampleKeys = uncachedDocs
        .map((d) => d.sampleKey)
        .filter((k): k is string => Boolean(k));

      const res = await onboardingApi.uploadKycDossier({
        files,
        sampleKeys,
        cachedHashes,
        declaredAddress: declaredAddress.trim(),
        lang,
      });
      onComplete(res, lang);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to process KYC dossier");
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col bg-brand-primary">
      <div className="shrink-0 px-6 pb-4 pt-1 text-inverse flex flex-col gap-2">
        <div className="flex items-center justify-between text-label-1">
          <span className="text-muted">One-by-One KYC Dossier · Instant Deep OCR</span>
          <span className="font-semibold">
            {uploadedCount}/{docs.length} added · {ocrReadyCount} OCR ✓
          </span>
        </div>

        <div className="grid grid-cols-5 gap-1.5">
          {docs.map((doc, idx) => {
            const active = idx === currentIndex;
            const done = doc.status === "uploaded";
            const processing = doc.ocrStatus === "processing";
            return (
              <button
                key={doc.id}
                type="button"
                onClick={() => setCurrentIndex(idx)}
                aria-label={`Document ${idx + 1}: ${doc.title}`}
                className={cn(
                  "h-2 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inverse",
                  active ? "bg-primary" : processing ? "bg-amber" : done ? "bg-mint" : "bg-brand-track"
                )}
              />
            );
          })}
        </div>
      </div>

      <div className="flex-1 bg-primary rounded-t-2xl px-6 pt-5 pb-5 flex flex-col justify-between gap-4">
        <div className="flex flex-col gap-3.5">
          <div className="rounded-xl bg-card shadow-card border border-tertiary p-4 flex flex-col gap-3">
            <div className="flex items-start justify-between gap-3">
              <div>
                <span className="text-label-2 font-semibold text-brand uppercase">
                  {currentDoc.subtitle}
                </span>
                <h2 className="text-heading-3 font-bold text-primary mt-0.5">
                  {currentDoc.title}
                </h2>
              </div>
              <span
                className={cn(
                  "px-2.5 py-1 rounded-full text-label-2 font-semibold shrink-0 inline-flex items-center gap-1",
                  currentDoc.ocrStatus === "processing"
                    ? "bg-amber text-warning"
                    : currentDoc.ocrStatus === "done"
                      ? "bg-mint text-primary"
                      : currentDoc.status === "uploaded"
                        ? "bg-brand-soft text-brand"
                        : "bg-brand-soft text-brand"
                )}
              >
                {currentDoc.ocrStatus === "processing" && (
                  <Loader2 className="w-icon-xs h-icon-xs animate-spin" aria-hidden="true" />
                )}
                {currentDoc.ocrStatus === "processing"
                  ? "Deep OCR..."
                  : currentDoc.ocrStatus === "done"
                    ? "OCR Ready ✓"
                    : currentDoc.status === "uploaded"
                      ? "Added ✓"
                      : "Pending"}
              </span>
            </div>

            <p className="text-body-3 text-secondary leading-relaxed">
              {currentDoc.requiredHint}
            </p>

            <label className="rounded-lg border-2 border-dashed border-primary hover:border-brand bg-subtle p-4 flex flex-col items-center justify-center gap-1.5 text-center cursor-pointer transition-colors focus-within:ring-2 focus-within:ring-focus">
              <div className="size-10 rounded-full bg-brand-soft flex items-center justify-center text-brand">
                <Upload className="w-icon-s h-icon-s" aria-hidden="true" />
              </div>
              <span className="text-body-2 font-semibold text-primary">
                {currentDoc.status === "uploaded" ? "Replace Document" : "Tap to Upload Photo or PDF"}
              </span>
              <span className="text-label-2 text-tertiary">Sent to real OCR &amp; ChromaDB RAG</span>
              <input
                type="file"
                accept="image/*,application/pdf,.pdf"
                onChange={handleFileInput}
                className="sr-only"
              />
            </label>

            <Button
              variant="secondary"
              size="sm"
              startIcon={<Sparkles className="w-icon-xs h-icon-xs" />}
              onClick={attachSample}
              className="w-full"
            >
              Use Sample BEA PDF
            </Button>

            {currentDoc.status === "uploaded" && (
              <div className="p-2.5 rounded-md bg-brand-soft border border-mint flex items-center gap-2">
                <FileText className="w-icon-s h-icon-s text-brand shrink-0" aria-hidden="true" />
                <div className="min-w-0">
                  <p className="text-label-1 font-bold text-primary truncate">
                    {currentDoc.fileName}
                  </p>
                  <p className="text-label-2 text-secondary truncate">
                    {currentDoc.previewSummary}
                  </p>
                </div>
              </div>
            )}

            <div className="flex items-center justify-between gap-3 pt-1">
              <Button
                variant="ghost"
                size="sm"
                disabled={currentIndex === 0}
                startIcon={<ChevronLeft className="w-icon-xs h-icon-xs" />}
                onClick={() => setCurrentIndex((i) => Math.max(0, i - 1))}
              >
                Previous
              </Button>

              {currentIndex < docs.length - 1 ? (
                <Button
                  size="sm"
                  disabled={currentDoc.status !== "uploaded"}
                  endIcon={<ChevronRight className="w-icon-xs h-icon-xs" />}
                  onClick={() => setCurrentIndex((i) => Math.min(docs.length - 1, i + 1))}
                >
                  Next Document
                </Button>
              ) : (
                <span className="inline-flex items-center gap-1 text-label-1 font-semibold text-brand">
                  <CheckCircle2 className="w-icon-xs h-icon-xs text-success" aria-hidden="true" />
                  Final Slot
                </span>
              )}
            </div>
          </div>

          <Input
            label="Declared Residence Address"
            placeholder="e.g. 16 Rue Didouche Mourad, 16000 Alger Centre"
            value={declaredAddress}
            onChange={(e) => onChangeAddress(e.target.value)}
            helperText={
              allUploaded && declaredAddress.trim().length < 5
                ? "Required: enter the residence address printed on your uploaded documents."
                : undefined
            }
          />

          <div className="flex items-center justify-between gap-2 text-label-1">
            <span className="font-semibold text-tertiary">Interview Audio Language</span>
            <div className="flex gap-1 p-0.5 rounded-full bg-brand-soft">
              {(["fr", "en"] as const).map((code) => (
                <button
                  key={code}
                  type="button"
                  onClick={() => setLang(code)}
                  className={cn(
                    "px-3 py-1 rounded-full text-label-2 font-bold uppercase",
                    lang === code ? "bg-brand-primary text-inverse" : "text-secondary"
                  )}
                >
                  {code}
                </button>
              ))}
            </div>
          </div>

          {errorMsg && (
            <p role="alert" className="text-label-1 font-medium text-coral text-center">
              {errorMsg}
            </p>
          )}
        </div>

        <Button disabled={!canFinish} loading={submitting} onClick={() => void handleSubmitDossier()} className="w-full">
          {submitting
            ? ocrProcessingCount > 0
              ? `Finishing ${ocrProcessingCount} OCR + Kokoro TTS...`
              : "Generating Interview & Kokoro Audio..."
            : allUploaded
              ? ocrProcessingCount > 0
                ? `Start Voice Verification (${ocrReadyCount}/${docs.length} OCR ✓)`
                : `Start AI Voice Verification (${ocrReadyCount}/${docs.length} OCR ✓)`
              : `Add All Documents (${uploadedCount}/${docs.length})`}
        </Button>
      </div>
    </div>
  );
}

export default KycDocumentsScreen;
