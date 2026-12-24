import { ref } from "vue";
import { toast } from "vue-sonner";
import { useProgress } from "@/composables/useProgress";
import { errorMessage, type Session } from "@/composables/useSession";
import type { InstalledPlugins } from "@/lib/plugins";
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
  DeployHook,
  DiscoveryResult,
  HookResult,
  SharedHook,
  ImportOutcome,
} from "@/lib/types";

/** Runs a request and reports a refusal in a toast; returns null when it was refused. */
async function attempt<T>(call: () => Promise<T>): Promise<T | null> {
  try {
    return await call();
  } catch (reason) {
    toast.error(errorMessage(reason));
    return null;
  }
}

/** What went wrong with the hooks that ran, or "" when they all worked. */
function hookProblem(hooks: HookResult[] | undefined) {
  const failed = hooks?.filter((hook) => hook.status === "failed") ?? [];
  return failed.length
    ? `${failed.length} of ${hooks?.length} hooks failed: ${failed[0].detail}`
    : "";
}

/** What went wrong in a batch of renewals, or "" when all of them worked. */
function renewalProblem(results: RenewResult[]) {
  const failed = results.filter((result) => result.status === "failed").length;
  return failed ? `${failed} of ${results.length} certificates could not be renewed.` : "";
}

/** The name in the form that asks for a new certificate. */
const requestedName = (body: unknown) => (body as { name?: string })?.name ?? "the certificate";

/** The certificates, DNS providers and provider catalog, and the actions that change them. */
export function useWorkspace(session: Session) {
  const certificates = ref<Certificate[]>([]);
  const automations = ref<RenewalAutomation[]>([]);
  const providers = ref<Provider[]>([]);
  const catalog = ref<CatalogItem[]>([]);
  const settings = ref<Settings>({
    acme_email: "",
    acme_staging: false,
    renew_before_days: 14,
    remote_certificate_directory: "/etc/letsencrypt/live",
    allow_remote_commands: false,
    hook_timeout_seconds: 30,
  });
  const remoteConnections = ref<RemoteConnection[]>([]);
  const loading = ref(false);
  const progress = useProgress(session);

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

  const send = (url: string, method: string, body?: unknown, headers?: Record<string, string>) =>
    session.api(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  const browseFiles = (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose: "certificate" | "deployment" = "certificate",
  ) =>
    session.api<BrowseResult>(
      `/api/files/browse?path=${encodeURIComponent(path)}&directories_only=${directoriesOnly}` +
        `&purpose=${purpose}` +
        // Every browse window shows the common name of the certificates and of the folders that
        // hold one, so that files and folders named with ids can be told apart.
        "&describe=true" +
        (remoteConnectionId ? `&remote_connection_id=${remoteConnectionId}` : ""),
    );

  /**
   * Closes the server's SSH connection to a machine once browsing it is over. Nothing is
   * reported if that fails: the server closes an idle connection by itself anyway.
   */
  function releaseConnection(id: number) {
    void session
      .api(`/api/remote-connections/${id}/session`, { method: "DELETE", keepalive: true })
      .catch(() => undefined);
  }

  return {
    session,
    releaseConnection,
    certificates,
    automations,
    providers,
    catalog,
    settings,
    remoteConnections,
    loading,
    load,
    browseFiles,
    progress: progress.operation,
    dismissProgress: progress.dismiss,
    resetProgress: progress.reset,
    renew: (id: string) => {
      const certificate = certificates.value.find((item) => item.id === id);
      const verb = certificate?.pending_issue ? "Issuing" : "Renewing";
      return perform(async () => {
        const answer = await progress.track(
          `${verb} ${certificate?.name ?? "the certificate"}`,
          (headers) =>
            send(`/api/certificates/${id}/renew`, "POST", undefined, headers) as Promise<{
              hooks?: HookResult[];
            } | null>,
          { problemIn: (result) => hookProblem(result?.hooks) },
        );
        const problem = hookProblem(answer?.hooks);
        if (problem) toast.error(problem);
      }, "Renewal completed and files deployed.");
    },
    remove: (id: string) =>
      perform(
        () => send(`/api/certificates/${id}`, "DELETE"),
        "Certificate removed from tracking.",
      ),
    removeProvider: (id: number) =>
      perform(() => send(`/api/providers/${id}`, "DELETE"), "Provider removed."),
    changeDestination: (id: string, body: unknown) =>
      perform(
        () => send(`/api/certificates/${id}/destination`, "PUT", body),
        certificates.value.find((item) => item.id === id)?.pending_issue
          ? "Copy destination saved. The certificate is copied there once it is issued."
          : "Copy destination saved and the certificate copied there.",
      ),
    /** Sets up automatic renewal of a tracked certificate without issuing a new one now. */
    setupRenewalOnly: (certificateId: string, body: unknown) =>
      perform(
        () => send(`/api/certificates/${certificateId}/renewal-only`, "POST", body),
        "Automatic renewal is set up. The existing certificate stays in use until it is due.",
      ),
    setupAutomation: (certificateId: string) =>
      perform(
        () => send(`/api/certificates/${certificateId}/automation`, "POST"),
        "Renewal automation enabled.",
      ),
    updateAutomation: (id: string, enabled: boolean) =>
      perform(
        () => send(`/api/automations/${id}`, "PUT", { enabled }),
        enabled ? "Renewal automation resumed." : "Renewal automation paused.",
      ),
    removeAutomation: (id: string) =>
      perform(
        () => send(`/api/automations/${id}`, "DELETE"),
        "Renewal automation removed. The certificate is still tracked.",
      ),
    /**
     * Renews several managed certificates with one DNS provider. Each one succeeds or fails on its
     * own, so the answer lists every outcome. Returns null when the request itself was refused.
     */
    renewMany: async (certificateIds: string[], providerId: number) => {
      const count = certificateIds.length;
      try {
        const { results } = await progress.track(
          count === 1 ? "Renewing 1 certificate" : `Renewing ${count} certificates`,
          (headers) =>
            send(
              "/api/certificates/renew-many",
              "POST",
              { certificate_ids: certificateIds, provider_id: providerId },
              headers,
            ) as Promise<{ results: RenewResult[] }>,
          { total: count, problemIn: (answer) => renewalProblem(answer.results) },
        );
        const problem = renewalProblem(results);
        if (problem) toast.error(problem);
        else toast.success(`${results.length} certificates renewed and deployed.`);
        await load();
        return results;
      } catch (reason) {
        toast.error(errorMessage(reason));
        return null;
      }
    },
    updateProvider: (id: number, body: unknown) =>
      perform(
        () => send(`/api/providers/${id}`, "PUT", body),
        "DNS provider updated. Credentials are encrypted in the database.",
      ),
    setProviderEnabled: (id: number, enabled: boolean) =>
      perform(
        () => send(`/api/providers/${id}/enabled`, "PUT", { enabled }),
        enabled ? "DNS provider enabled." : "DNS provider disabled.",
      ),
    issue: (body: unknown) =>
      perform(
        () =>
          progress.track(`Issuing ${requestedName(body)}`, (headers) =>
            send("/api/certificates/issue", "POST", body, headers),
          ),
        "Certificate issued and deployed.",
      ),
    createAutomation: (body: unknown) =>
      perform(
        () =>
          progress.track(`Issuing ${requestedName(body)}`, (headers) =>
            send("/api/automations", "POST", body, headers),
          ),
        "Renewal automation created and certificate issued.",
      ),
    importCertificate: (body: unknown) =>
      perform(
        () => send("/api/certificates/import", "POST", body),
        "Certificate added for expiration monitoring.",
      ),
    inspectCertificate: (body: unknown) =>
      attempt(() =>
        session.api<CertificateInspection>("/api/certificates/inspect", {
          method: "POST",
          body: JSON.stringify(body),
        }),
      ),
    /** Lists the certificates found in a directory, on this machine or a remote one. */
    discoverCertificates: (body: unknown) =>
      attempt(() => send("/api/certificates/discover", "POST", body) as Promise<DiscoveryResult>),
    /** Starts tracking several certificates; each one succeeds or fails on its own. */
    importMany: async (certificates: unknown[]) => {
      const answer = await attempt(
        () =>
          send("/api/certificates/import-many", "POST", { certificates }) as Promise<{
            results: ImportOutcome[];
          }>,
      );
      if (!answer) return null;
      const failed = answer.results.filter((result) => result.status === "failed");
      if (failed.length) {
        toast.error(
          `${failed.length} of ${answer.results.length} could not be added: ${failed[0].detail}`,
        );
      } else toast.success(`${answer.results.length} certificates are now tracked.`);
      await load();
      return answer.results;
    },
    /** Rejects with the API's message, so the page that shows the hooks can say why it can't. */
    listHooks: (certificateId: string) =>
      session.api<DeployHook[]>(`/api/certificates/${certificateId}/hooks`),
    /** Every hook with the certificates that use it. Rejects with the API's message. */
    listAllHooks: () => session.api<SharedHook[]>("/api/hooks"),
    /** Creates a hook for a certificate, or changes a hook when an id is given. */
    saveHook: async (certificateId: string, hookId: number | null, body: unknown) => {
      const saved = await attempt(() =>
        hookId === null
          ? send(`/api/certificates/${certificateId}/hooks`, "POST", body)
          : send(`/api/hooks/${hookId}`, "PUT", body),
      );
      if (saved) toast.success("Hook saved.");
      return saved !== null;
    },
    /** Creates a hook that no certificate uses yet. Returns it, or null when it was refused. */
    createHook: async (body: unknown) => {
      const created = (await attempt(() => send("/api/hooks", "POST", body))) as SharedHook | null;
      if (created) toast.success("Hook saved.");
      return created;
    },
    /** Chooses which certificates use a hook. Returns whether it was saved. */
    setHookCertificates: async (hookId: number, certificateIds: string[]) => {
      const saved = await attempt(() =>
        send(`/api/hooks/${hookId}/certificates`, "PUT", { certificate_ids: certificateIds }),
      );
      if (saved) toast.success("The certificates that use the hook are saved.");
      return saved !== null;
    },
    /** Makes a certificate use an existing hook. Returns whether it worked. */
    useHook: async (certificateId: string, hookId: number) => {
      const used = await attempt(() =>
        send(`/api/certificates/${certificateId}/hooks/${hookId}`, "PUT"),
      );
      return used !== null;
    },
    /** Stops a certificate using a hook, which stays for the others. */
    stopUsingHook: async (certificateId: string, hookId: number) => {
      const removed = await attempt(() =>
        send(`/api/certificates/${certificateId}/hooks/${hookId}`, "DELETE"),
      );
      if (removed) toast.success("The certificate no longer uses the hook.");
      return removed !== null;
    },
    /** Deletes a hook, which stops it running for every certificate that used it. */
    removeHook: async (hookId: number) => {
      const removed = await attempt(() => send(`/api/hooks/${hookId}`, "DELETE"));
      if (removed) toast.success("Hook deleted.");
      return removed !== null;
    },
    /** Runs one hook for a certificate now and shows how it went. Null when it was refused. */
    runHook: async (certificateId: string, hookId: number) => {
      const result = (await attempt(() =>
        send(`/api/certificates/${certificateId}/hooks/${hookId}/run`, "POST"),
      )) as HookResult | null;
      if (result?.status === "ok") toast.success(result.detail);
      else if (result) toast.error(result.detail);
      return result;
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
        const result = await session.api<
          { status: "ok"; message?: string; file_access?: "sftp" | "commands" } | HostKeyPrompt
        >(`/api/remote-connections/${id}/test`, {
          method: "POST",
          body: JSON.stringify({ trust_fingerprint: trustFingerprint ?? null }),
        });
        if (result.status !== "ok") return result;
        toast.success(
          result.message ?? "Connected: the login and SFTP both work, and the host key is trusted.",
        );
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
    checkCertificate: (id: string) =>
      perform(() => send(`/api/certificates/${id}/check`, "POST"), "Certificate checked."),
    removeRemoteConnection: (id: number) =>
      perform(() => send(`/api/remote-connections/${id}`, "DELETE"), "Remote connection removed."),
    /** The installed DNS plugins, or null when the server couldn't say. */
    listPlugins: async () => {
      const answer = await attempt(() =>
        session.api<{ installed: InstalledPlugins }>("/api/providers/plugins"),
      );
      return answer?.installed ?? null;
    },
    /** Installs a DNS plugin's package and returns whether it worked. */
    installPlugin: async (packageName: string) => {
      const answer = await attempt(() =>
        send("/api/providers/plugins", "POST", { package: packageName }),
      );
      if (answer !== null) toast.success(`${packageName} is installed.`);
      return answer !== null;
    },
    saveProvider: (body: unknown) =>
      perform(
        () => send("/api/providers", "POST", body),
        "DNS provider saved. Credentials are encrypted in the database.",
      ),
  };
}

export type Workspace = ReturnType<typeof useWorkspace>;
