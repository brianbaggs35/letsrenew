import type { Certificate } from "@/lib/types";

export function certificateLocation(item: Certificate | undefined) {
  if (!item) return [];
  const remote = item.location === "remote";
  return [
    { label: "Type", value: remote ? "Remote: on another machine" : "Local: on this machine" },
    { label: "Connection", value: remote ? item.remote_connection_name : null },
    {
      label:
        remote && !item.managed ? "Certificate file (on the remote machine)" : "Certificate file",
      value: item.cert_path,
    },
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
    { label: "Renewal", value: "Renewed automatically" },
    { label: "DNS provider", value: provider },
    { label: "Renews when", value: `${renewBeforeDays} days or fewer are left` },
  ];
}
