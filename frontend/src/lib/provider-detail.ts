import type { CatalogItem, Certificate, Provider } from "@/lib/types";

export const DELETE_PROVIDER_WARNING =
  "The saved credentials are deleted. A provider that a certificate is still renewed with can't be deleted.";

/** The facts about a provider itself, for its page. */
export function providerSummary(
  provider: Provider,
  entry: CatalogItem | undefined,
  certificates: Certificate[],
) {
  return [
    { label: "DNS service", value: entry?.name ?? "Another Certbot DNS plugin" },
    { label: "Python package", value: provider.package },
    { label: "Certbot authenticator", value: `dns-${provider.plugin}` },
    { label: "Certificates using it", value: String(certificates.length) },
  ];
}

const HIDDEN = "Saved, hidden";
const NOT_SET = "Not set";

/** What is saved for a provider. Secrets only say whether they are saved. */
export function providerKeys(provider: Provider, entry: CatalogItem | undefined) {
  const saved = new Set(provider.configured_fields);
  const credentials = entry
    ? entry.fields.map((field) => {
        const hidden = saved.has(field.key) ? HIDDEN : NOT_SET;
        return {
          label: field.label,
          value: field.secret ? hidden : (provider.values[field.key] ?? NOT_SET),
        };
      })
    : provider.configured_fields.map((key) => ({ label: key, value: HIDDEN }));
  const options = Object.entries(provider.options).map(([key, value]) => ({
    label: `Option: ${key}`,
    value: String(value),
  }));
  return [...credentials, ...options];
}
