/*
 * Component: Input
 * Figma source: Sign in, Sign up, Forgot password, Change password, Transfer, Exchange PNG frames
 * Generated: 2026-11-27
 */
import React, { forwardRef, useId, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { cn } from "../lib/utils";

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: React.ReactNode;
  helperText?: React.ReactNode;
  error?: boolean;
  errorMessage?: React.ReactNode;
  startAdornment?: React.ReactNode;
  endAdornment?: React.ReactNode;
  containerClassName?: string;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  {
    id,
    type = "text",
    label,
    helperText,
    error = false,
    errorMessage,
    startAdornment,
    endAdornment,
    className,
    containerClassName,
    disabled,
    ...rest
  },
  ref
) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const helperId = `${inputId}-helper`;
  const errorId = `${inputId}-error`;
  const [showPassword, setShowPassword] = useState(false);

  const isPassword = type === "password";
  const resolvedType = isPassword && showPassword ? "text" : type;
  const describedBy = [
    helperText && !error ? helperId : null,
    error && errorMessage ? errorId : null,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={cn("flex flex-col gap-1.5 w-full", containerClassName)}>
      {label && (
        <label htmlFor={inputId} className="text-label-1 font-medium text-tertiary">
          {label}
        </label>
      )}

      <div
        className={cn(
          "flex items-center gap-2 h-11 px-3.5 rounded-md bg-primary border transition-colors duration-150",
          error
            ? "border-error focus-within:ring-2 focus-within:ring-error"
            : "border-primary focus-within:border-brand focus-within:ring-2 focus-within:ring-halo",
          disabled && "bg-subtle opacity-60 cursor-not-allowed"
        )}
      >
        {startAdornment && (
          <span className="shrink-0 text-body-2 font-medium text-secondary select-none">
            {startAdornment}
          </span>
        )}

        <input
          ref={ref}
          id={inputId}
          type={resolvedType}
          disabled={disabled}
          aria-invalid={error || undefined}
          aria-describedby={describedBy || undefined}
          className={cn(
            "w-full min-w-0 bg-transparent text-body-2 font-medium text-primary placeholder:text-placeholder placeholder:font-normal focus:outline-none disabled:cursor-not-allowed",
            className
          )}
          {...rest}
        />

        {isPassword && (
          <button
            type="button"
            onClick={() => setShowPassword((prev) => !prev)}
            aria-label={showPassword ? "Hide password" : "Show password"}
            className="shrink-0 p-1 rounded-xs text-tertiary hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            {showPassword ? (
              <EyeOff className="w-icon-s h-icon-s stroke-icon-s" aria-hidden="true" />
            ) : (
              <Eye className="w-icon-s h-icon-s stroke-icon-s" aria-hidden="true" />
            )}
          </button>
        )}

        {endAdornment && <div className="shrink-0 flex items-center">{endAdornment}</div>}
      </div>

      {error && errorMessage && (
        <p id={errorId} role="alert" className="text-label-1 font-medium text-coral">
          {errorMessage}
        </p>
      )}
      {helperText && !error && (
        <p id={helperId} className="text-label-1 font-medium text-brand">
          {helperText}
        </p>
      )}
    </div>
  );
});

export default Input;
