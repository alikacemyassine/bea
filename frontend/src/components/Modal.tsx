/*
 * Component: Modal
 * Figma source: Exchange #2-1 currency sheet, Card & Biometric verification sheets
 * Generated: 2026-11-27
 */
import React, { useEffect, useId, useRef } from "react";
import { X } from "lucide-react";
import { cn } from "../lib/utils";

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  className?: string;
}

export function Modal({ open, onClose, title, children, className }: ModalProps) {
  const titleId = useId();
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCloseRef.current();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-overlay p-0 sm:p-4"
      onClick={() => onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onClick={(e) => e.stopPropagation()}
        className={cn(
          "w-full max-w-phone rounded-t-2xl sm:rounded-xl bg-primary p-6 shadow-device max-h-full overflow-y-auto",
          className
        )}
      >
        <div className="flex items-center justify-between gap-3 mb-4">
          <h2 id={titleId} className="text-heading-3 font-semibold text-primary">
            {title}
          </h2>
          <button
            type="button"
            onClick={() => onClose()}
            aria-label={`Close ${title}`}
            className="p-1.5 rounded-full text-secondary hover:bg-brand-soft hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            <X className="w-icon-s h-icon-s stroke-icon-m" aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export default Modal;
