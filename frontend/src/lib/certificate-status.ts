import type { Certificate } from "@/lib/types";

/** Certificates with this many days or fewer left are flagged as expiring soon. */
export const EXPIRING_SOON_DAYS = 30;

export type CertificateStatus = {
  key: "unavailable" | "expired" | "expiring" | "valid";
  label: string;
  variant: "danger" | "warning" | "success" | "secondary";
};

export function certificateStatus(certificate: Certificate): CertificateStatus {
  if (certificate.days_left === null) {
    return { key: "unavailable", label: "Unavailable", variant: "secondary" };
  }
  if (certificate.expired) return { key: "expired", label: "Expired", variant: "danger" };
  const label = `${certificate.days_left} days`;
  if (certificate.days_left <= EXPIRING_SOON_DAYS) {
    return { key: "expiring", label, variant: "warning" };
  }
  return { key: "valid", label, variant: "success" };
}

export function formattedDate(value: string | null) {
  return value ? new Date(value).toLocaleDateString() : "Unavailable";
}
