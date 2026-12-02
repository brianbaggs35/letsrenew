import type { Certificate } from "@/lib/types";

/** Certificates with this many days or fewer left are flagged as expiring soon. */
export const EXPIRING_SOON_DAYS = 30;

export type CertificateStatus = {
  key: "unavailable" | "expired" | "expiring" | "valid";
  label: string;
  tone: "danger" | "warning" | "success" | "neutral";
};

export function certificateStatus(certificate: Certificate): CertificateStatus {
  if (certificate.days_left === null) {
    return { key: "unavailable", label: "Unavailable", tone: "neutral" };
  }
  if (certificate.expired) return { key: "expired", label: "Expired", tone: "danger" };
  const label = `${certificate.days_left} days`;
  if (certificate.days_left <= EXPIRING_SOON_DAYS) {
    return { key: "expiring", label, tone: "warning" };
  }
  return { key: "valid", label, tone: "success" };
}

export function formattedDate(value: string | null) {
  return value ? new Date(value).toLocaleDateString() : "Unavailable";
}
