import type { Certificate, RemoteConnection } from "@/lib/types";

/** The label of the certificate file: whose it is, and where. */
function certificateFileLabel(item: Certificate) {
  if (item.pending_issue) return "Existing certificate file";
  return item.location === "remote" && !item.managed
    ? "Certificate file (on the remote machine)"
    : "Certificate file";
}

export function certificateLocation(
  item: Certificate | undefined,
  connections: RemoteConnection[] = [],
) {
  if (!item) return [];
  const remote = item.location === "remote";
  const source = connections.find((connection) => connection.id === item.source_connection_id);
  return [
    { label: "Type", value: remote ? "Remote: on another machine" : "Local: on this machine" },
    { label: "Connection", value: remote ? item.remote_connection_name : null },
    ...(source ? [{ label: "Existing files are on", value: source.name }] : []),
    { label: certificateFileLabel(item), value: item.cert_path },
    { label: "Private key file", value: item.key_path },
    {
      label: remote ? "Copied to (on the remote machine)" : "Copied to",
      value: remote ? item.remote_deploy_path : item.deploy_path,
    },
  ];
}

export function certificateRenewal(
  item: Certificate | undefined,
  automationEnabled: boolean,
  provider: string | null,
  renewBeforeDays: number,
) {
  if (!item) return [];
  if (!item.managed)
    return [{ label: "Renewal", value: "Monitored only: Let's Renew does not renew it" }];
  if (!automationEnabled)
    return [{ label: "Renewal", value: "Automatic renewal is not scheduled" }];
  return [
    {
      label: "Renewal",
      value: item.pending_issue
        ? "Renewed automatically; the existing certificate is in use until then"
        : "Renewed automatically",
    },
    { label: "DNS provider", value: provider },
    { label: "Renews when", value: `${renewBeforeDays} days or fewer are left` },
  ];
}
