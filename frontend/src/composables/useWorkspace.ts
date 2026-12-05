import { ref } from "vue";
import { toast } from "vue-sonner";
import { errorMessage, type Session } from "@/composables/useSession";
import type {
  Certificate,
  CatalogItem,
  HostKeyPrompt,
  Provider,
  RemoteConnection,
  RenewalAutomation,
  RenewResult,
  Settings,
  BrowseResult,
  CertificateInspection,
} from "@/lib/types";

/** The certificates, DNS providers and provider catalog, and the actions that change them. */
export function useWorkspace(session: Session) {
  const certificates = ref<Certificate[]>([]);
  const automations = ref<RenewalAutomation[]>([]);
  const providers = ref<Provider[]>([]);
  const catalog = ref<CatalogItem[]>([]);
  const settings = ref<Settings>({ acme_email: "", acme_staging: false, renew_before_days: 30 });
  const remoteConnections = ref<RemoteConnection[]>([]);
  const loading = ref(false);

  async function load() {
    if (!session.authenticated.value) return;
    loading.value = true;
    try {
      [
        certificates.value,
        automations.value,
        providers.value,
        catalog.value,
        settings.value,
        remoteConnections.value,
      ] = await Promise.all([
        session.api<Certificate[]>("/api/certificates"),
        session.api<RenewalAutomation[]>("/api/automations"),
        session.api<Provider[]>("/api/providers"),
        session.api<CatalogItem[]>("/api/providers/catalog"),
        session.api<Settings>("/api/settings"),
        session.api<RemoteConnection[]>("/api/remote-connections"),
      ]);
    } catch (reason) {
      toast.error(errorMessage(reason));
    } finally {
      loading.value = false;
    }
  }

  /** Runs an API call, reports the outcome in a toast and reloads. Returns whether it worked. */
  async function perform(call: () => Promise<unknown>, success: string) {
    try {
      await call();
      toast.success(success);
      await load();
      return true;
    } catch (reason) {
      toast.error(errorMessage(reason));
      return false;
    }
  }

  const send = (url: string, method: string, body?: unknown) =>
    session.api(url, { method, body: body === undefined ? undefined : JSON.stringify(body) });
  const browseFiles = (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose: "certificate" | "deployment" = "certificate",
  ) =>
    session.api<BrowseResult>(
      `/api/files/browse?path=${encodeURIComponent(path)}&directories_only=${directoriesOnly}` +
        `&purpose=${purpose}` +
        (remoteConnectionId ? `&remote_connection_id=${remoteConnectionId}` : ""),
    );

  return {
    session,
    certificates,
    automations,
    providers,
    catalog,
    settings,
    remoteConnections,
    loading,
    load,
    browseFiles,
    renew: (id: number) =>
      perform(
        () => send(`/api/certificates/${id}/renew`, "POST"),
        "Renewal completed and files deployed.",
      ),
    remove: (id: number) =>
      perform(
        () => send(`/api/certificates/${id}`, "DELETE"),
        "Certificate removed from tracking.",
      ),
    removeProvider: (id: number) =>
      perform(() => send(`/api/providers/${id}`, "DELETE"), "Provider removed."),
    changeDestination: (id: number, body: unknown) =>
      perform(
        () => send(`/api/certificates/${id}/destination`, "PUT", body),
        "Copy destination saved and the certificate copied there.",
      ),
    setupAutomation: (certificateId: number) =>
      perform(
        () => send(`/api/certificates/${certificateId}/automation`, "POST"),
        "Renewal automation enabled.",
      ),
    updateAutomation: (id: number, enabled: boolean) =>
      perform(
        () => send(`/api/automations/${id}`, "PUT", { enabled }),
        enabled ? "Renewal automation resumed." : "Renewal automation paused.",
      ),
    removeAutomation: (id: number) =>
      perform(
        () => send(`/api/automations/${id}`, "DELETE"),
        "Renewal automation removed. The certificate is still tracked.",
      ),
    /**
     * Renews several managed certificates with one DNS provider. Each one succeeds or fails on its
     * own, so the answer lists every outcome. Returns null when the request itself was refused.
     */
    renewMany: async (certificateIds: number[], providerId: number) => {
      try {
        const { results } = (await send("/api/certificates/renew-many", "POST", {
          certificate_ids: certificateIds,
          provider_id: providerId,
        })) as { results: RenewResult[] };
        const failed = results.filter((result) => result.status === "failed").length;
        if (failed)
          toast.error(`${failed} of ${results.length} certificates could not be renewed.`);
        else toast.success(`${results.length} certificates renewed and deployed.`);
        await load();
        return results;
      } catch (reason) {
        toast.error(errorMessage(reason));
        return null;
      }
    },
    setProviderEnabled: (id: number, enabled: boolean) =>
      perform(
        () => send(`/api/providers/${id}/enabled`, "PUT", { enabled }),
        enabled ? "DNS provider enabled." : "DNS provider disabled.",
      ),
    issue: (body: unknown) =>
      perform(
        () => send("/api/certificates/issue", "POST", body),
        "Certificate issued and deployed.",
      ),
    createAutomation: (body: unknown) =>
      perform(
        () => send("/api/automations", "POST", body),
        "Renewal automation created and certificate issued.",
      ),
    importCertificate: (body: unknown) =>
      perform(
        () => send("/api/certificates/import", "POST", body),
        "Certificate added for expiration monitoring.",
      ),
    inspectCertificate: async (body: unknown) => {
      try {
        return await session.api<CertificateInspection>("/api/certificates/inspect", {
          method: "POST",
          body: JSON.stringify(body),
        });
      } catch (reason) {
        toast.error(errorMessage(reason));
        return null;
      }
    },
    saveSettings: (body: Settings) =>
      perform(() => send("/api/settings", "PUT", body), "Settings saved."),
    saveRemoteConnection: (id: number | null, body: unknown) =>
      perform(
        () =>
          id === null
            ? send("/api/remote-connections", "POST", body)
            : send(`/api/remote-connections/${id}`, "PUT", body),
        "Remote connection saved. Its secrets are encrypted in the database.",
      ),
    /**
     * Logs in to the machine. A host seen for the first time returns its key's fingerprint to be
     * confirmed; call again with that fingerprint to trust it. Returns the prompt, true or false.
     */
    testRemoteConnection: async (id: number, trustFingerprint?: string) => {
      try {
        const result = await session.api<{ status: "ok" } | HostKeyPrompt>(
          `/api/remote-connections/${id}/test`,
          { method: "POST", body: JSON.stringify({ trust_fingerprint: trustFingerprint ?? null }) },
        );
        if (result.status !== "ok") return result;
        toast.success("Connected: the login and SFTP both work, and the host key is trusted.");
        await load();
        return true;
      } catch (reason) {
        toast.error(errorMessage(reason));
        return false;
      }
    },
    forgetHostKey: (id: number) =>
      perform(
        () => send(`/api/remote-connections/${id}/host-key`, "DELETE"),
        "Host key forgotten. Test the connection to trust it again.",
      ),
    checkCertificate: (id: number) =>
      perform(() => send(`/api/certificates/${id}/check`, "POST"), "Certificate checked."),
    removeRemoteConnection: (id: number) =>
      perform(() => send(`/api/remote-connections/${id}`, "DELETE"), "Remote connection removed."),
    saveProvider: (body: unknown) =>
      perform(
        () => send("/api/providers", "POST", body),
        "DNS provider saved. Credentials are encrypted in the database.",
      ),
  };
}

export type Workspace = ReturnType<typeof useWorkspace>;
