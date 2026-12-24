import type { Tone } from "@/components/shared/StatusBadge.vue";
import type { LogEntry, LogLevel } from "@/lib/types";

export const LOG_PAGE_SIZE = 50;

export const levelTone: Record<LogLevel, Tone> = {
  info: "neutral",
  warning: "warning",
  error: "danger",
};

export const levelLabel: Record<LogLevel, string> = {
  info: "Info",
  warning: "Warning",
  error: "Error",
};

/** The address of one page of logs; `before` is the id of the last entry already shown. */
export function logsUrl(
  filter: { certificate: string; level: string },
  before?: number,
  limit = LOG_PAGE_SIZE,
) {
  const query = new URLSearchParams({ limit: String(limit) });
  if (filter.certificate) query.set("certificate", filter.certificate);
  if (filter.level) query.set("level", filter.level);
  if (before !== undefined) query.set("before", String(before));
  return `/api/logs?${query}`;
}

export function isLogLevel(value: unknown): value is LogLevel {
  return value === "info" || value === "warning" || value === "error";
}

/** One event as plain text, ready to be pasted elsewhere: what happened, then what was printed. */
export function logText(entry: LogEntry) {
  const heading = `${entry.created_at} ${entry.level.toUpperCase()} ${entry.certificate}: ${entry.message}`;
  return entry.detail ? `${heading}\n\n${entry.detail}` : heading;
}
