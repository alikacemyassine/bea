/*
 * Component: Checkbox
 * Figma source: Sign up #1/#2, Transfer #1/#2 PNG frames
 * Generated: 2026-11-27
 */
import React, { forwardRef, useId } from "react";
import { Check } from "lucide-react";
import { cn } from "../lib/utils";

export interface CheckboxProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  label?: React.ReactNode;
}

export const Checkbox = forwardRef<HTMLInputElement, CheckboxProps>(function Checkbox(
  { id, label, checked, disabled, className, ...rest },
  ref
) {
  const autoId = useId();
  const inputId = id ?? autoId;

  return (
    <label
      htmlFor={inputId}
      className={cn(
        "group inline-flex items-start gap-3 cursor-pointer select-none",
        disabled && "opacity-50 cursor-not-allowed",
        className
      )}
    >
      <input
        ref={ref}
        id={inputId}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        className="peer sr-only"
        {...rest}
      />

      <span
        aria-hidden="true"
        className={cn(
          "mt-0.5 size-6 shrink-0 rounded-xs border-2 border-primary bg-primary flex items-center justify-center transition-colors duration-150",
          "peer-checked:border-brand peer-checked:bg-primary text-brand",
          "peer-focus-visible:ring-2 peer-focus-visible:ring-focus peer-focus-visible:ring-offset-2",
          "group-hover:border-brand"
        )}
      >
        {checked && <Check className="w-icon-xs h-icon-xs stroke-icon-m" aria-hidden="true" />}
      </span>

      {label && <span className="text-body-3 text-primary leading-relaxed">{label}</span>}
    </label>
  );
});

export default Checkbox;
