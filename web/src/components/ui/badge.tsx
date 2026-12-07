import { LoaderCircle } from "lucide-react";
import React from "react";
import { cn } from "../../lib/cn";

export type Tone = "muted" | "accent" | "ok" | "warn" | "info";

const tones: Record<Tone, string> = {
  muted: "bg-white",
  accent: "bg-main",
  ok: "bg-ok",
  warn: "bg-warn",
  info: "bg-info",
};

export const Badge: React.FC<{ tone?: Tone; className?: string; children: React.ReactNode }> = ({
  tone = "muted",
  className,
  children,
}) => (
  <span
    className={cn(
      "inline-flex max-w-full items-center gap-1 overflow-hidden rounded-full border-2 border-ink px-2 text-xs leading-5 font-bold text-ellipsis whitespace-nowrap text-ink [&_svg]:size-3 [&_svg]:shrink-0",
      tones[tone],
      className,
    )}
  >
    {children}
  </span>
);

export const Chip: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <span className="inline-flex items-center gap-1 rounded-full border-2 border-ink bg-main-soft px-2.5 text-xs leading-5 font-semibold [&_svg]:size-3 [&_svg]:shrink-0">
    {children}
  </span>
);

export const Spinner: React.FC<{ className?: string }> = ({ className }) => (
  <LoaderCircle className={cn("size-3.5 flex-none animate-spin motion-reduce:animate-none", className)} aria-label="运行中" />
);
