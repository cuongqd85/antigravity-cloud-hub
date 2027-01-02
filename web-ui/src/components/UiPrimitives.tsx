import React, { useState } from "react";
import { Check, Copy, X } from "lucide-react";
import type { ToastItem } from "../types";
import { tokenColorVar } from "../lib/api";

export const StatusPill: React.FC<{
  tone: "neutral" | "ready" | "busy" | "cooldown" | "warn" | "planning";
  children: React.ReactNode;
}> = ({ tone, children }) => {
  const styles: Record<string, React.CSSProperties> = {
    neutral: {
      backgroundColor: "var(--bg-elevated)",
      color: "var(--text-secondary)",
      border: "1px solid var(--border-subtle)",
    },
    ready: {
      backgroundColor: "var(--ready-soft)",
      color: "var(--ready)",
      border: "1px solid rgba(34, 197, 94, 0.3)",
    },
    busy: {
      backgroundColor: "var(--busy-soft)",
      color: "var(--busy)",
      border: "1px solid rgba(59, 130, 246, 0.35)",
    },
    cooldown: {
      backgroundColor: "var(--cooldown-soft)",
      color: "var(--cooldown)",
      border: "1px solid rgba(239, 68, 68, 0.35)",
    },
    warn: {
      backgroundColor: "var(--warn-soft)",
      color: "var(--warn)",
      border: "1px solid rgba(245, 158, 11, 0.35)",
    },
    planning: {
      backgroundColor: "var(--planning-soft)",
      color: "var(--planning)",
      border: "1px solid rgba(139, 92, 246, 0.35)",
    },
  };
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap tabular-nums"
      style={styles[tone] || styles.neutral}
    >
      {children}
    </span>
  );
};

export const KpiCard: React.FC<{
  label: string;
  value: string | number;
  accentColor?: string;
  sublabel?: string;
}> = ({ label, value, accentColor, sublabel }) => (
  <div className="cmd-surface rounded-xl px-4 py-3">
    <div
      className="text-2xl font-bold tracking-tight tabular-nums"
      style={accentColor ? { color: accentColor } : undefined}
    >
      {value}
    </div>
    <div className="mt-0.5 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
      {label}
    </div>
    {sublabel ? (
      <div className="mt-0.5 text-[11px]" style={{ color: "var(--text-muted)" }}>
        {sublabel}
      </div>
    ) : null}
  </div>
);

export const TokenMeterBar: React.FC<{
  pct: number;
  note?: string | null;
}> = ({ pct, note }) => {
  const safe = Math.max(0, Math.min(100, Math.round(pct)));
  const remain = 100 - safe;
  const color = tokenColorVar(safe);

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="tabular-nums" style={{ color: "var(--text-secondary)" }}>
          Đã dùng <strong style={{ color }}>{safe}%</strong> · Còn lại {remain}%
          {note ? (
            <span style={{ color: "var(--text-muted)" }}> · {note}</span>
          ) : null}
        </span>
      </div>
      <div
        className="h-1.5 w-full overflow-hidden rounded-full"
        style={{ backgroundColor: "var(--bg-elevated)" }}
      >
        <div
          className="h-full rounded-full transition-all duration-200"
          style={{ width: `${safe}%`, backgroundColor: color }}
        />
      </div>
    </div>
  );
};

export const CopyButton: React.FC<{
  text: string;
  label?: string;
}> = ({ text, label = "Sao chép" }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <button type="button" onClick={handleCopy} className="cmd-btn">
      {copied ? <Check className="h-3.5 w-3.5" style={{ color: "var(--ready)" }} /> : <Copy className="h-3.5 w-3.5" />}
      <span>{copied ? "Đã chép" : label}</span>
    </button>
  );
};

export const ToastStack: React.FC<{
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
}> = ({ toasts, onDismiss }) => {
  if (!toasts.length) return null;
  return (
    <div className="fixed right-4 bottom-4 z-50 flex max-w-sm flex-col gap-2">
      {toasts.map((t) => {
        const border =
          t.tone === "error"
            ? "var(--cooldown)"
            : t.tone === "success"
            ? "var(--ready)"
            : "var(--accent)";
        return (
          <div
            key={t.id}
            className="cmd-surface flex items-start justify-between gap-3 rounded-xl px-3.5 py-2.5 text-xs shadow-lg"
            style={{ borderLeft: `3px solid ${border}` }}
          >
            <span className="leading-relaxed">{t.text}</span>
            <button
              type="button"
              onClick={() => onDismiss(t.id)}
              className="opacity-60 hover:opacity-100"
              aria-label="Đóng thông báo"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
};
