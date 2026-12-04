import { certificateStatus, type CertificateStatus } from "@/lib/certificate-status";
import type { Certificate, CertificateLocation } from "@/lib/types";

export type CertificateFilter = {
  search: string;
  location: "all" | CertificateLocation;
  status: "all" | CertificateStatus["key"];
  renewal: "all" | "auto" | "monitor";
};

export type CertificateSort = "expires" | "issued" | "name";

export const noFilter = (): CertificateFilter => ({
  search: "",
  location: "all",
  status: "all",
  renewal: "all",
});

export const isFiltering = (filter: CertificateFilter) =>
  JSON.stringify(filter) !== JSON.stringify(noFilter());

export const isAutoRenewing = (certificate: Certificate) =>
  certificate.automation_enabled ?? certificate.managed;

function matchesSearch(certificate: Certificate, search: string) {
  const needle = search.trim().toLowerCase();
  if (!needle) return true;
  return [
    certificate.name,
    certificate.issuer,
    certificate.cert_path,
    certificate.remote_connection_name,
    ...certificate.domains,
  ].some((value) => value?.toLowerCase().includes(needle));
}

export function filterCertificates(certificates: Certificate[], filter: CertificateFilter) {
  return certificates.filter(
    (certificate) =>
      matchesSearch(certificate, filter.search) &&
      (filter.location === "all" || certificate.location === filter.location) &&
      (filter.status === "all" || certificateStatus(certificate).key === filter.status) &&
      (filter.renewal === "all" || isAutoRenewing(certificate) === (filter.renewal === "auto")),
  );
}

const time = (value: string | null) => (value ? new Date(value).getTime() : null);

/** Sorts a copy: soonest expiry first, newest first for issue date, A to Z for names. */
export function sortCertificates(certificates: Certificate[], sort: CertificateSort) {
  const byDate = (a: string | null, b: string | null, direction: 1 | -1) => {
    const first = time(a);
    const second = time(b);
    // Certificates whose dates can't be read go last, whichever way the list is sorted.
    if (first === null || second === null) return Number(first === null) - Number(second === null);
    return (first - second) * direction;
  };
  return [...certificates].sort((a, b) => {
    if (sort === "name") return a.name.localeCompare(b.name);
    return sort === "issued"
      ? byDate(a.issued_at, b.issued_at, -1)
      : byDate(a.expires_at, b.expires_at, 1);
  });
}
