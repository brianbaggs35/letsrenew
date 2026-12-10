import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  bodyOf,
  buttonWithText,
  catalog,
  chooseInDialog,
  field,
  go,
  installFetch,
  mountApp,
  providers,
  remoteConnection,
  response,
  settings,
  type Wrapper,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const lastError = () => vi.mocked(toast.error).mock.calls.at(-1)?.[0];
const submit = async (wrapper: Wrapper) => {
  await wrapper.get("form").trigger("submit");
  await flushPromises();
};

describe("Settings", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("adds Profile settings and changes the admin password", async () => {
    const { fetchMock, handlers } = installFetch({
      "/api/profile": { username: "admin", passkeys: [] },
    });
    handlers["PUT /api/profile/password"] = { token: "rotated-token" };
    const wrapper = await mountApp("test-token", "/settings/profile");
    expect(wrapper.text()).toContain("Change password");
    expect(wrapper.text()).toContain("Passkeys");

    await field(wrapper, "Current password").setValue("current-password");
    await field(wrapper, "New password").setValue("a-new-password-with-12-chars");
    await field(wrapper, "Confirm new password").setValue("a-new-password-with-12-chars");
    await submit(wrapper);

    expect(bodyOf(fetchMock, "/api/profile/password")).toEqual({
      current_password: "current-password",
      new_password: "a-new-password-with-12-chars",
    });
    expect(sessionStorage.getItem("letsrenew-token")).toBe("rotated-token");
    expect(toast.success).toHaveBeenCalledWith(
      "Password changed. Your other sessions have been signed out.",
    );
  });

  it("adds a passkey using the browser WebAuthn API", async () => {
    const originalCredentials = navigator.credentials;
    const byte = new Uint8Array([1, 2, 3]).buffer;
    const fakeCredential = {
      id: "passkey-id",
      rawId: byte,
      type: "public-key",
      authenticatorAttachment: "platform",
      response: {
        clientDataJSON: byte,
        attestationObject: byte,
        getTransports: () => ["internal"],
      },
    };
    const { fetchMock, handlers } = installFetch({
      "/api/profile": { username: "admin", passkeys: [] },
      "POST /api/profile/passkeys/registration/options": {
        challenge: "AQ",
        rp: { id: "localhost", name: "Let's Renew" },
        user: { id: "AQ", name: "admin", displayName: "LetsRenew admin" },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }],
        timeout: 60000,
        attestation: "none",
        authenticatorSelection: {
          residentKey: "required",
          userVerification: "required",
        },
      },
      "POST /api/profile/passkeys/registration/verify": { id: "AQ", name: "Laptop" },
    });
    Object.defineProperty(navigator, "credentials", {
      configurable: true,
      value: {
        create: vi.fn().mockResolvedValue(fakeCredential),
        get: vi.fn(),
      },
    });
    vi.stubGlobal("PublicKeyCredential", class {});
    try {
      const wrapper = await mountApp("test-token", "/settings/profile");
      await field(wrapper, "Passkey name").setValue("Laptop");
      await wrapper.findAll("form")[2].trigger("submit");
      await flushPromises();

      expect(fetchMock).toHaveBeenCalledWith(
        "/api/profile/passkeys/registration/verify",
        expect.objectContaining({ method: "POST" }),
      );
      expect(bodyOf(fetchMock, "/api/profile/passkeys/registration/verify")).toMatchObject({
        name: "Laptop",
        credential: {
          id: "passkey-id",
          type: "public-key",
          response: { attestationObject: "AQID", transports: ["internal"] },
        },
      });
      expect(toast.success).toHaveBeenCalledWith("Passkey added.");
      expect(handlers["/api/profile"]).toEqual({ username: "admin", passkeys: [] });
    } finally {
      Object.defineProperty(navigator, "credentials", {
        configurable: true,
        value: originalCredentials,
      });
      vi.unstubAllGlobals();
    }
  });

  it("opens on Let's Encrypt and moves between sections with the tabs", async () => {
    installFetch();
    const wrapper = await mountApp("test-token", "/settings");
    expect(wrapper.router.currentRoute.value.path).toBe("/settings/letsencrypt");
    expect(wrapper.text()).toContain("Let's Encrypt account");

    const tab = (name: string) =>
      wrapper.findAll('[role="tab"]').find((candidate) => candidate.text() === name);
    expect(tab("Let's Encrypt")?.attributes("data-state")).toBe("active");
    await tab("DNS providers")?.trigger("mousedown", { button: 0 });
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/settings/dns-providers");
    await tab("Remote connections")?.trigger("mousedown", { button: 0 });
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/settings/remote-connections");
  });

  it("saves the Let's Encrypt settings", async () => {
    const { fetchMock, handlers } = installFetch({
      "/api/settings": { ...settings, acme_email: "me@example.com", renew_before_days: 21 },
    });
    const wrapper = await mountApp("test-token", "/settings/letsencrypt");
    expect((field(wrapper, "Account email").element as HTMLInputElement).value).toBe(
      "me@example.com",
    );
    expect((field(wrapper, "Renew this many").element as HTMLInputElement).value).toBe("21");

    await field(wrapper, "Account email").setValue("new@example.com");
    await field(wrapper, "Renew this many").setValue("14");
    await wrapper.get('[role="switch"]').trigger("click");
    handlers["PUT /api/settings"] = { acme_email: "new@example.com" };
    await submit(wrapper);
    expect(toast.success).toHaveBeenCalledWith("Settings saved.");
    expect(bodyOf(fetchMock, "/api/settings")).toEqual({
      ...settings,
      acme_email: "new@example.com",
      acme_staging: true,
      renew_before_days: 14,
    });

    handlers["PUT /api/settings"] = response({ detail: "Invalid settings" }, 422);
    await submit(wrapper);
    expect(lastError()).toBe("Invalid settings");
  });

  it("guides the DNS provider form with the provider's own fields", async () => {
    const { fetchMock } = installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/settings/dns-providers");
    expect((field(wrapper, "Configuration name").element as HTMLInputElement).value).toBe("IONOS");
    expect(field(wrapper, "API key secret").attributes("type")).toBe("password");
    expect(field(wrapper, "API key prefix").attributes("type")).toBe("password");
    // A setting such as an endpoint is a plain box; every key and token is hidden.
    expect(field(wrapper, "API endpoint").attributes("type")).toBeUndefined();
    expect(field(wrapper, "API endpoint").attributes("required")).toBeUndefined();

    await field(wrapper, "API key prefix").setValue("prefix");
    await field(wrapper, "API key secret").setValue("secret");
    await field(wrapper, "Plugin options JSON").setValue('{"propagation-seconds":"60"}');
    await submit(wrapper);
    expect(toast.success).toHaveBeenCalledWith(
      "DNS provider saved. Credentials are encrypted in the database.",
    );
    expect(bodyOf(fetchMock, "/api/providers")).toEqual({
      name: "IONOS",
      plugin: "ionos",
      package: "certbot-dns-ionos",
      credentials: { dns_ionos_prefix: "prefix", dns_ionos_secret: "secret" },
      options: { "propagation-seconds": "60" },
    });
    expect((field(wrapper, "API key secret").element as HTMLInputElement).value).toBe("");

    await field(wrapper, "Plugin options JSON").setValue("not valid JSON");
    await submit(wrapper);
    expect(wrapper.text()).toContain("Enter valid JSON");
    await field(wrapper, "Plugin options JSON").setValue("{}");

    await field(wrapper, "Provider").setValue("cloudflare");
    expect((field(wrapper, "Configuration name").element as HTMLInputElement).value).toBe(
      "Cloudflare",
    );
    expect(wrapper.text()).not.toContain("API key secret");
    await field(wrapper, "API token").setValue("token");
    await submit(wrapper);
    expect(bodyOf(fetchMock, "/api/providers").credentials).toEqual({
      dns_cloudflare_api_token: "token",
    });

    await field(wrapper, "Provider").setValue("google");
    expect(field(wrapper, "Service account JSON").attributes("type")).toBe("password");
    await field(wrapper, "Service account JSON").setValue('{"project_id":"test-project"}');
    await submit(wrapper);
    expect(bodyOf(fetchMock, "/api/providers").credentials).toEqual({
      service_account_json: '{"project_id":"test-project"}',
    });
  });

  it("selects the first provider once the catalog arrives", async () => {
    const { handlers } = installFetch();
    handlers["/api/providers/catalog"] = [];
    const wrapper = await mountApp("test-token", "/settings/dns-providers");
    expect(wrapper.text()).toContain("Plugin identifier");
    handlers["/api/providers/catalog"] = catalog;
    await go(wrapper, "/certificates");
    await wrapper.router.push("/settings/dns-providers");
    expect(wrapper.text()).toContain("Add a DNS provider");
  });

  it("supports another Certbot plugin with raw JSON credentials", async () => {
    const { fetchMock } = installFetch();
    const wrapper = await mountApp("test-token", "/settings/dns-providers");
    await field(wrapper, "Provider").setValue("");
    expect((field(wrapper, "Configuration name").element as HTMLInputElement).value).toBe("");

    await field(wrapper, "Configuration name").setValue("Custom");
    await field(wrapper, "Plugin identifier").setValue("custom");
    await field(wrapper, "Python package").setValue("certbot-dns-custom");
    await field(wrapper, "Credentials JSON").setValue("{invalid");
    await submit(wrapper);
    expect(wrapper.text()).toContain("Enter valid JSON");

    await field(wrapper, "Credentials JSON").setValue('{"dns_custom_key":"value"}');
    await field(wrapper, "Plugin options JSON").setValue("nope");
    await submit(wrapper);
    expect(wrapper.text()).toContain("Enter valid JSON");
    expect(fetchMock.mock.calls.some((call) => call[1]?.method === "POST")).toBe(false);

    await field(wrapper, "Plugin options JSON").setValue("{}");
    await submit(wrapper);
    expect(bodyOf(fetchMock, "/api/providers")).toEqual({
      name: "Custom",
      plugin: "custom",
      package: "certbot-dns-custom",
      credentials: { dns_custom_key: "value" },
      options: {},
    });
  });

  it("lists DNS providers and asks before deleting one", async () => {
    const { handlers } = installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/settings/dns-providers");
    expect(wrapper.text()).toContain("Credentials encrypted");
    expect(wrapper.text()).toContain("No credentials");

    const remove = () => wrapper.findAll('button[aria-label="Delete provider"]')[0];
    handlers["POST /api/providers"] = () => Promise.reject("provider failed");
    await submit(wrapper);
    expect(lastError()).toBe("provider failed");

    handlers["DELETE /api/providers/1"] = () => Promise.reject("delete failed");
    await remove().trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Delete IONOS?");
    await chooseInDialog("Delete provider");
    expect(lastError()).toBe("delete failed");
    handlers["DELETE /api/providers/1"] = response({ detail: "delete error" }, 409);
    await remove().trigger("click");
    await flushPromises();
    await chooseInDialog("Delete provider");
    expect(lastError()).toBe("delete error");
    handlers["DELETE /api/providers/1"] = {};
    await remove().trigger("click");
    await flushPromises();
    await chooseInDialog("Delete provider");
    expect(toast.success).toHaveBeenCalledWith("Provider removed.");
  });

  it("turns a DNS provider on and off", async () => {
    const { fetchMock, handlers } = installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/settings/dns-providers");
    handlers["PUT /api/providers/1/enabled"] = {};
    await wrapper.get('button[aria-label="Enable IONOS"]').trigger("click");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/providers/1/enabled")).toEqual({ enabled: false });
    expect(toast.success).toHaveBeenCalledWith("DNS provider disabled.");

    handlers["PUT /api/providers/1/enabled"] = () => Promise.reject("toggle failed");
    await wrapper.get('button[aria-label="Enable IONOS"]').trigger("click");
    await flushPromises();
    expect(lastError()).toBe("toggle failed");
  });

  it("shows an empty state for providers", async () => {
    installFetch();
    const wrapper = await mountApp("test-token", "/settings/dns-providers");
    expect(wrapper.text()).toContain("No DNS providers configured.");
  });

  it("adds a remote connection that signs in with a key", async () => {
    const { fetchMock } = installFetch({
      "/api/ssh-keys": {
        directory: "/ssh-keys",
        files: ["/ssh-keys/id", "/ssh-keys/other"],
        encrypted: ["/ssh-keys/other"],
      },
    });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    expect(wrapper.text()).toContain("No remote connections yet.");

    await field(wrapper, "Name").setValue("Web 1");
    await field(wrapper, "Host").setValue("web1.example.com");
    await field(wrapper, "SSH port").setValue("2222");
    await field(wrapper, "Username").setValue("deploy");
    await field(wrapper, "Private key").setValue("-----BEGIN KEY-----");
    await field(wrapper, "Key file").setValue("/ssh-keys/id");
    await field(wrapper, "Key passphrase").setValue("phrase");
    await submit(wrapper);
    expect(toast.success).toHaveBeenCalledWith(
      "Remote connection saved. Its secrets are encrypted in the database.",
    );
    expect(bodyOf(fetchMock, "/api/remote-connections")).toEqual({
      name: "Web 1",
      host: "web1.example.com",
      port: 2222,
      username: "deploy",
      auth_method: "key",
      password: "",
      private_key: "-----BEGIN KEY-----",
      passphrase: "phrase",
      key_path: "/ssh-keys/id",
    });
    expect((field(wrapper, "Name").element as HTMLInputElement).value).toBe("");
  });

  it("says whether the chosen key file needs a passphrase", async () => {
    installFetch({
      "/api/ssh-keys": {
        directory: "/ssh-keys",
        files: ["/ssh-keys/id", "/ssh-keys/other"],
        encrypted: ["/ssh-keys/other"],
      },
    });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    expect(wrapper.text()).not.toContain("passphrase. Enter it here");
    expect(wrapper.text()).not.toContain("has no passphrase");

    await field(wrapper, "Key file").setValue("/ssh-keys/other");
    expect(wrapper.text()).toContain("This key file is protected by a passphrase. Enter it here.");

    await field(wrapper, "Key file").setValue("/ssh-keys/id");
    expect(wrapper.text()).toContain("This key file has no passphrase, so leave this empty.");
  });

  it("offers the key files in the mounted folder and explains an empty one", async () => {
    let files: string[] = [];
    const { fetchMock } = installFetch({
      "/api/ssh-keys": () => response({ directory: "/ssh-keys", files, encrypted: [] }),
    });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    expect(wrapper.text()).toContain("No private keys found in /ssh-keys");
    expect(wrapper.text()).toContain("SSH_KEYS_HOST_PATH");
    expect(
      field(wrapper, "Key file")
        .findAll("option")
        .map((option) => option.text()),
    ).toEqual(["No key file"]);

    files = ["/ssh-keys/id_ed25519", "/ssh-keys/team/deploy"];
    await buttonWithText(wrapper, "Look again")?.trigger("click");
    await flushPromises();

    expect(fetchMock.mock.calls.filter(([url]) => url === "/api/ssh-keys")).toHaveLength(2);
    expect(wrapper.text()).toContain("Private keys found in /ssh-keys");
    expect(
      field(wrapper, "Key file")
        .findAll("option")
        .map((option) => option.text()),
    ).toEqual(["No key file", "/ssh-keys/id_ed25519", "/ssh-keys/team/deploy"]);
  });

  it("still lets a key be pasted when the key files cannot be listed", async () => {
    installFetch({ "/api/ssh-keys": new Error("not available") });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");

    expect(wrapper.text()).toContain("No private keys found");
    expect(wrapper.text()).toContain("Private key");
  });

  it("keeps a key file saved earlier selectable even if it is no longer listed", async () => {
    installFetch({ "/api/remote-connections": [remoteConnection] });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    await wrapper.get('button[aria-label="Edit Web 1"]').trigger("click");

    expect((field(wrapper, "Key file").element as HTMLSelectElement).value).toBe(
      "/keys/id_ed25519",
    );
  });

  it("adds a remote connection that signs in with a password", async () => {
    const { fetchMock } = installFetch();
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    await field(wrapper, "Sign in with").setValue("password");
    expect(wrapper.text()).not.toContain("Private key");
    await field(wrapper, "Name").setValue("Legacy");
    await field(wrapper, "Host").setValue("10.0.0.5");
    await field(wrapper, "Username").setValue("root");
    await field(wrapper, "Password").setValue("pw");
    await submit(wrapper);
    expect(bodyOf(fetchMock, "/api/remote-connections")).toMatchObject({
      auth_method: "password",
      password: "pw",
      port: 22,
      key_path: null,
    });
  });

  it("edits a remote connection without showing or losing its secrets", async () => {
    const { fetchMock, handlers } = installFetch({ "/api/remote-connections": [remoteConnection] });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    expect(wrapper.text()).toContain("deploy@web1.example.com:2222");
    expect(wrapper.text()).toContain("SSH key");

    await wrapper.get('button[aria-label="Edit Web 1"]').trigger("click");
    expect(wrapper.text()).toContain("Edit Web 1");
    expect((field(wrapper, "Host").element as HTMLInputElement).value).toBe("web1.example.com");
    expect((field(wrapper, "Private key").element as HTMLTextAreaElement).value).toBe("");
    expect(wrapper.text()).toContain("Saved. Leave empty to keep it.");

    await field(wrapper, "SSH port").setValue("22");
    handlers["PUT /api/remote-connections/7"] = {};
    await submit(wrapper);
    expect(bodyOf(fetchMock, "/api/remote-connections/7")).toMatchObject({
      port: 22,
      private_key: "",
      key_path: "/keys/id_ed25519",
    });
    expect(wrapper.text()).toContain("Add a remote connection");

    await wrapper.get('button[aria-label="Edit Web 1"]').trigger("click");
    await field(wrapper, "Sign in with").setValue("password");
    expect(wrapper.text()).not.toContain("Saved. Leave empty to keep it.");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "Cancel")
      ?.trigger("click");
    expect(wrapper.text()).toContain("Add a remote connection");
  });

  it("notes a saved password and reports save and delete failures", async () => {
    const { handlers } = installFetch({
      "/api/remote-connections": [
        { ...remoteConnection, auth_method: "password", has_password: true, key_path: null },
      ],
    });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    expect(wrapper.text()).toContain("Password");
    await wrapper.get('button[aria-label="Edit Web 1"]').trigger("click");
    expect(wrapper.text()).toContain("Saved. Leave empty to keep it.");
    expect(field(wrapper, "Password").attributes("required")).toBeUndefined();

    handlers["PUT /api/remote-connections/7"] = response({ detail: "Name taken" }, 409);
    await submit(wrapper);
    expect(lastError()).toBe("Name taken");
    expect(wrapper.text()).toContain("Edit Web 1");

    handlers["DELETE /api/remote-connections/7"] = response({ detail: "gone" }, 404);
    await wrapper.get('button[aria-label="Delete Web 1"]').trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Delete Web 1?");
    await chooseInDialog("Delete connection");
    expect(lastError()).toBe("gone");
    handlers["DELETE /api/remote-connections/7"] = {};
    await wrapper.get('button[aria-label="Delete Web 1"]').trigger("click");
    await flushPromises();
    await chooseInDialog("Delete connection");
    expect(toast.success).toHaveBeenCalledWith("Remote connection removed.");
  });
});
