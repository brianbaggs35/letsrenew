import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  bodyOf,
  nextStep,
  certificate,
  chooseInDialog,
  field,
  installFetch,
  mountApp,
  providers,
  remoteConnection,
  response,
  uuid,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const trusted = {
  ...remoteConnection,
  host_key_type: "ssh-ed25519",
  host_key_fingerprint: "SHA256:abc",
};
const prompt = { status: "untrusted_host_key", key_type: "ssh-ed25519", fingerprint: "SHA256:abc" };
const remoteCertificate = {
  ...certificate,
  id: uuid(2),
  name: "far-away",
  domains: [],
  managed: false,
  location: "remote",
  remote_connection_id: 7,
  remote_connection_name: "Web 1",
  cert_path: "/etc/ssl/far.pem",
};
const lastError = () => vi.mocked(toast.error).mock.calls.at(-1)?.[0];

describe("Remote certificates", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("issues a remote certificate that is copied over SFTP", async () => {
    const { fetchMock } = installFetch({
      "/api/providers": providers,
      "/api/remote-connections": [trusted, { ...remoteConnection, id: 8, name: "Fresh" }],
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    expect(wrapper.text()).toContain("Copied here after every issue and renewal");
    await field(wrapper, "Certificate type").setValue("remote");
    expect(wrapper.text()).not.toContain("Use this certificate for Let's Renew's own HTTPS");
    const options = field(wrapper, "Remote connection").findAll("option");
    expect(options.map((option) => option.text())).toEqual([
      "Select connection",
      "Web 1",
      "Fresh (not tested yet)",
    ]);
    expect(options[2].attributes("disabled")).toBeDefined();
    await field(wrapper, "Remote connection").setValue("7");
    await field(wrapper, "Directory on the remote machine").setValue("/etc/ssl/remote.example");
    await nextStep(wrapper);
    await field(wrapper, "Certificate name").setValue("remote.example");
    await field(wrapper, "Domains").setValue("remote.example");
    await field(wrapper, "Account email").setValue("admin@example.com");
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await nextStep(wrapper);
    expect(bodyOf(fetchMock, "/api/certificates/issue")).toEqual({
      name: "remote.example",
      domains: ["remote.example"],
      email: "admin@example.com",
      provider_id: 1,
      location: "remote",
      deploy_path: null,
      serve_app: false,
      remote_connection_id: 7,
      remote_deploy_path: "/etc/ssl/remote.example",
    });
  });

  it("asks for a connection first when none exists", async () => {
    installFetch({ "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await field(wrapper, "Certificate type").setValue("remote");
    expect(wrapper.text()).toContain("Add a remote connection under Settings first.");
  });

  it("adds a remote certificate that is read over SFTP", async () => {
    const { fetchMock } = installFetch({ "/api/remote-connections": [trusted] });
    const wrapper = await mountApp("test-token", "/certificates/new");
    const importForm = wrapper.findAll("form")[1];
    await field(wrapper, "Label").setValue("Far away");
    await importForm.findAll("select")[0].setValue("remote");
    expect(wrapper.text()).not.toContain("Private key file path");
    expect(wrapper.text()).toContain("Private key path on the remote machine");
    expect(wrapper.text()).toContain("The certificate is read over SFTP");
    await field(wrapper, "Remote connection").setValue("7");
    await field(wrapper, "Certificate path on the remote machine").setValue("/etc/ssl/far.pem");
    await field(wrapper, "Private key path on the remote machine").setValue("/etc/ssl/far.key");
    await importForm.trigger("submit");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/certificates/import")).toEqual({
      name: "Far away",
      location: "remote",
      cert_path: "/etc/ssl/far.pem",
      key_path: "/etc/ssl/far.key",
      remote_connection_id: 7,
    });
  });

  it("shows where each certificate lives and re-reads a remote one", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate, remoteCertificate],
      "/api/remote-connections": [trusted],
      [`POST /api/certificates/${uuid(2)}/check`]: {},
    });
    const wrapper = await mountApp("test-token");
    const text = wrapper.text();
    expect(text).toContain("Local");
    expect(text).toContain("Remote");
    expect(text).toContain("Web 1");
    expect(text).toContain("/etc/ssl/far.pem");
    const check = wrapper.findAll("button").find((button) => button.text() === "Check");
    await check?.trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Certificate checked.");
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) => url === `/api/certificates/${uuid(2)}/check` && init?.method,
      ),
    ).toBe(true);
  });

  it("tests a connection, trusts a new host key after it is confirmed and can forget it", async () => {
    const { fetchMock, handlers } = installFetch({
      "/api/remote-connections": [remoteConnection],
      "POST /api/remote-connections/7/test": prompt,
    });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    expect(wrapper.text()).toContain("Not tested yet");
    const button = (text: string) =>
      wrapper.findAll("button").find((candidate) => candidate.text() === text);

    await button("Test connection")?.trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Trust the host key of Web 1?");
    expect(document.body.textContent).toContain("SHA256:abc");
    expect(bodyOf(fetchMock, "/api/remote-connections/7/test")).toEqual({
      trust_fingerprint: null,
    });

    handlers["POST /api/remote-connections/7/test"] = { status: "ok" };
    handlers["/api/remote-connections"] = [trusted];
    await chooseInDialog("Trust and connect");
    expect(bodyOf(fetchMock, "/api/remote-connections/7/test")).toEqual({
      trust_fingerprint: "SHA256:abc",
    });
    expect(toast.success).toHaveBeenCalledWith(
      "Connected: the login and SFTP both work, and the host key is trusted.",
    );
    expect(wrapper.text()).toContain("Host key trusted");

    handlers["POST /api/remote-connections/7/test"] = {
      status: "ok",
      file_access: "commands",
      message: "Connected, the login took 2.1 s. This machine has no working SFTP.",
    };
    await button("Test connection")?.trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith(
      "Connected, the login took 2.1 s. This machine has no working SFTP.",
    );

    handlers["DELETE /api/remote-connections/7/host-key"] = {};
    handlers["/api/remote-connections"] = [remoteConnection];
    await wrapper.get('button[aria-label="Forget the host key of Web 1"]').trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith(
      "Host key forgotten. Test the connection to trust it again.",
    );
    expect(wrapper.text()).toContain("Not tested yet");
  });

  it("reports a failed connection test", async () => {
    installFetch({
      "/api/remote-connections": [trusted],
      "POST /api/remote-connections/7/test": response(
        { detail: "SSH connection to Web 1 failed: Authentication failed." },
        502,
      ),
    });
    const wrapper = await mountApp("test-token", "/settings/remote-connections");
    await wrapper
      .findAll("button")
      .find((candidate) => candidate.text() === "Test connection")
      ?.trigger("click");
    await flushPromises();
    expect(lastError()).toBe("SSH connection to Web 1 failed: Authentication failed.");
    expect(document.body.textContent).not.toContain("Trust the host key");
  });
});
