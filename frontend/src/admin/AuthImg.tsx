import { useEffect, useState } from "react";
import { ImageOff, RotateCw, X, ZoomIn } from "lucide-react";
import { fetchAdminImageBlobUrl } from "../lib/api";
import { cn } from "../lib/utils";

export interface AuthImgProps {
  src: string | null | undefined;
  alt: string;
  className?: string;
  imgClassName?: string;
  zoomable?: boolean;
  placeholderLabel?: string;
}

export function AuthImg({
  src,
  alt,
  className,
  imgClassName,
  zoomable = false,
  placeholderLabel = "No scanned image",
}: AuthImgProps) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [zoomOpen, setZoomOpen] = useState(false);
  const [rotation, setRotation] = useState(0);

  useEffect(() => {
    if (!src) {
      setBlobUrl(null);
      setFailed(false);
      return;
    }
    let active = true;
    let createdUrl: string | null = null;
    setLoading(true);
    setFailed(false);

    fetchAdminImageBlobUrl(src)
      .then((url) => {
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        createdUrl = url;
        setBlobUrl(url);
      })
      .catch(() => {
        if (active) setFailed(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [src]);

  if (!src || failed) {
    return (
      <div
        className={cn(
          "flex flex-col items-center justify-center gap-2 rounded-lg border border-tertiary bg-subtle p-4 text-secondary",
          className,
        )}
      >
        <ImageOff className="w-icon-m h-icon-m text-tertiary" aria-hidden="true" />
        <span className="text-label-2 text-center">{placeholderLabel}</span>
      </div>
    );
  }

  return (
    <>
      <div className={cn("relative group overflow-hidden rounded-lg border border-tertiary bg-subtle", className)}>
        {loading && !blobUrl ? (
          <div className="w-full h-full min-h-24 flex items-center justify-center text-label-2 text-secondary">
            Loading secure image...
          </div>
        ) : (
          <img
            src={blobUrl ?? undefined}
            alt={alt}
            className={cn("w-full h-full object-contain", imgClassName)}
          />
        )}
        {zoomable && blobUrl && (
          <button
            type="button"
            onClick={() => {
              setRotation(0);
              setZoomOpen(true);
            }}
            aria-label={`Inspect ${alt}`}
            className="absolute bottom-2 right-2 inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-brand-secondary text-inverse text-label-2 font-semibold shadow-sm hover:bg-brand-primary transition-colors"
          >
            <ZoomIn className="w-icon-xs h-icon-xs" aria-hidden="true" />
            Zoom
          </button>
        )}
      </div>

      {zoomOpen && blobUrl && (
        <div
          className="fixed inset-0 z-50 bg-overlay flex flex-col items-center justify-center p-6"
          onClick={() => setZoomOpen(false)}
        >
          <div
            className="w-full max-w-admin bg-card rounded-xl border border-tertiary shadow-device flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-5 py-3 border-b border-tertiary bg-primary">
              <div className="flex items-center gap-2">
                <span className="text-body-2 font-bold text-primary">{alt}</span>
                <span className="px-2 py-0.5 rounded-full bg-brand-soft text-brand text-label-2 font-semibold">
                  Forensic Viewer
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setRotation((r) => (r + 90) % 360)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-tertiary bg-primary text-body-3 font-medium text-primary hover:bg-brand-soft"
                >
                  <RotateCw className="w-icon-xs h-icon-xs" aria-hidden="true" />
                  Rotate 90°
                </button>
                <button
                  type="button"
                  onClick={() => setZoomOpen(false)}
                  aria-label="Close forensic viewer"
                  className="p-2 rounded-full text-secondary hover:bg-brand-soft hover:text-primary"
                >
                  <X className="w-icon-s h-icon-s" aria-hidden="true" />
                </button>
              </div>
            </div>
            <div className="p-6 bg-subtle flex items-center justify-center overflow-auto max-h-screen">
              <img
                src={blobUrl}
                alt={alt}
                className="max-w-full max-h-full object-contain transition-transform"
                style={{ transform: `rotate(${rotation}deg)` }}
              />
            </div>
          </div>
        </div>
      )}
    </>
  );
}

export default AuthImg;
