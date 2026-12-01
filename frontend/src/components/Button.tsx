/*
 * Component: Button
 * Figma source: Sign in, Sign up, Transfer, Confirm, Change password PNG frames
 * Generated: 2026-11-27
 */
import React, { forwardRef } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import { cn } from "../lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 font-medium whitespace-nowrap transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 disabled:bg-disabled disabled:text-disabled disabled:cursor-not-allowed",
  {
    variants: {
      variant: {
        primary: "bg-brand-primary text-inverse hover:bg-brand-hover active:bg-brand-active",
        secondary: "bg-brand-soft text-brand hover:bg-brand-halo",
        ghost: "bg-transparent text-brand hover:bg-brand-soft",
        danger: "bg-coral text-inverse hover:opacity-90",
      },
      size: {
        sm: "h-10 px-4 rounded-md text-button-2",
        md: "h-11 px-5 rounded-md text-button-2",
        lg: "h-12 px-6 rounded-md text-button-1",
      },
    },
    defaultVariants: {
      variant: "primary",
      size: "lg",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  startIcon?: React.ReactNode;
  endIcon?: React.ReactNode;
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant, size, startIcon, endIcon, loading = false, disabled, type = "button", className, children, ...rest },
  ref
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(buttonVariants({ variant, size }), className)}
      {...rest}
    >
      {loading && <Loader2 className="w-icon-s h-icon-s shrink-0 animate-spin" aria-hidden="true" />}
      {!loading && startIcon && (
        <span className="shrink-0 flex items-center" aria-hidden="true">
          {startIcon}
        </span>
      )}
      <span>{children}</span>
      {!loading && endIcon && (
        <span className="shrink-0 flex items-center" aria-hidden="true">
          {endIcon}
        </span>
      )}
    </button>
  );
});

export default Button;
