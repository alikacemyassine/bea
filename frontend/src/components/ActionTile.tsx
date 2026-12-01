/*
 * Component: ActionTile
 * Figma source: Home.png 3x3 banking service grid
 * Generated: 2026-11-27
 */
import React, { forwardRef } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../lib/utils";

const tileIconVariants = cva("w-icon-l h-icon-l flex items-center justify-center shrink-0", {
  variants: {
    accent: {
      brand: "text-brand",
      coral: "text-coral",
      sky: "text-sky",
      amber: "text-warning",
      mint: "text-success",
    },
  },
  defaultVariants: {
    accent: "brand",
  },
});

export interface ActionTileProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof tileIconVariants> {
  icon: React.ReactNode;
  titleLabel: string;
}

export const ActionTile = forwardRef<HTMLButtonElement, ActionTileProps>(function ActionTile(
  { icon, titleLabel, accent, className, ...rest },
  ref
) {
  return (
    <button
      ref={ref}
      type="button"
      className={cn(
        "flex flex-col items-center justify-center gap-2 p-3 min-h-24 rounded-md bg-card shadow-tile text-center transition-transform duration-150 hover:shadow-card active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2",
        className
      )}
      {...rest}
    >
      <span className={cn(tileIconVariants({ accent }))} aria-hidden="true">
        {icon}
      </span>
      <span className="text-label-1 font-medium text-secondary leading-tight">{titleLabel}</span>
    </button>
  );
});

export default ActionTile;
