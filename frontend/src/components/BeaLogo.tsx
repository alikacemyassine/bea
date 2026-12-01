import beaLogoBrand from "../assets/bea-logo.png";
import beaLogoLight from "../assets/bea-logo-light.png";
import { cn } from "../lib/utils";

export interface BeaLogoProps {
  variant?: "brand" | "light";
  alt?: string;
  className?: string;
}

export function BeaLogo({ variant = "brand", alt = "BEA Algérie", className }: BeaLogoProps) {
  return (
    <img
      src={variant === "light" ? beaLogoLight : beaLogoBrand}
      alt={alt}
      aria-hidden={alt === "" ? true : undefined}
      className={cn("w-auto object-contain shrink-0 select-none", className)}
    />
  );
}

export default BeaLogo;
