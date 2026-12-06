import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  bodyOf,
  buttonWithText,
  field,
  nextStep,
  installFetch,
  mountApp,
  providers,
  remoteConnection,
  response,
  type Wrapper,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const trusted = {
  ...remoteConnection,
  host_key_fingerprint: "SHA256:abc",
  host_key_type: "ssh-ed25519",
};
const found = (name: string, key: string | null = `/certificates/live/${name}/privkey.pem`) => ({
  name,
  domains: [name, `www.${name}`],
  issued_at: "2026-09-02T00:00:00Z",
  expires_at: "2026-12-01T00:00:00Z",
  issuer: "Let's Encrypt",
  cert_path: `/certificates/live/${name}/fullchain.pem`,
  key_path: key,
  letsencrypt: true,
});
const scanResult = {
  path: "/certificates/live",
  certificates: [found("a.example"), found("b_c.example", null)],
  unchecked_directories: 0,
};

const dialog = () => document.body.querySelector<HTMLElement>('[role="dialog"]');
const inDialog = (text: string, selector = "button") =>
  [...(dialog()?.querySelectorAll<HTMLElement>(selector) ?? [])].find((item) =>
    item.textContent?.trim().startsWith(text),
  );
const lastToast = (kind: "success" | "error") => vi.mocked(toast[kind]).mock.calls.at(-1)?.[0];

async function openScanner(wrapper: Wrapper) {
  await buttonWithText(wrapper, "Scan a folder for certificates")?.trigger("click");
  await flushPromises();
}

async function setControl(label: string, value: string) {
  const match = [...(dialog()?.querySelectorAll("label") ?? [])].find((item) =>
    item.textContent?.trim().startsWith(label),
  );
  const control = dialog()?.querySelector<HTMLInputElement>(`[id="${match?.getAttribute("for")}"]`);
  if (!control) throw new Error(`No field ${label}`);
  control.value = value;
  control.dispatchEvent(
    new Event(control.tagName === "SELECT" ? "change" : "input", { bubbles: true }),
  );
  await flushPromises();
}

async function press(text: string) {
  inDialog(text)?.click();
  await flushPromises();
}

describe("Scanning for existing certificates", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  function install(extra: Record<string, unknown> = {}) {
    return installFetch({
      "/api/providers": providers,
      "/api/remote-connections": [trusted, { ...remoteConnection, id: 8, name: "New" }],
      "POST /api/certificates/discover": scanResult,
      ...extra,
    });
  }

  it("scans this machine and tracks every certificate found", async () => {
    const { fetchMock } = install({
      "POST /api/certificates/import-many": {
        results: [
          { name: "a.example", status: "imported", detail: "" },
          { name: "b_c.example", status: "imported", detail: "" },
        ],
      },
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScanner(wrapper);
    expect(dialog()?.textContent).toContain("Find existing certificates");

    await press("Scan");
    expect(bodyOf(fetchMock, "/api/certificates/discover")).toEqual({
      path: "",
      location: "local",
      remote_connection_id: null,
    });
    expect(dialog()?.textContent).toContain("Scanned /certificates/live");
    expect(dialog()?.textContent).toContain("2 found");
    expect(dialog()?.textContent).toContain("Key found");
    expect(dialog()?.textContent).toContain("No key");
    expect(inDialog("Track 2 selected")).toBeTruthy();

    await press("Track 2 selected");
    expect(bodyOf(fetchMock, "/api/certificates/import-many")).toEqual({
      certificates: [
        {
          name: "a.example",
          cert_path: "/certificates/live/a.example/fullchain.pem",
          key_path: "/certificates/live/a.example/privkey.pem",
          location: "local",
          remote_connection_id: null,
        },
        {
          name: "b_c.example",
          cert_path: "/certificates/live/b_c.example/fullchain.pem",
          key_path: null,
          location: "local",
          remote_connection_id: null,
        },
      ],
    });
    expect(lastToast("success")).toBe("2 certificates are now tracked.");
    expect(dialog()).toBeNull();
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
  });

  it("tracks only the certificates that are ticked", async () => {
    const { fetchMock } = install({
      "POST /api/certificates/import-many": {
        results: [{ name: "b_c.example", status: "failed", detail: "Not readable" }],
      },
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScanner(wrapper);
    await press("Scan");

    inDialog("", 'button[aria-label="Track a.example"]')?.click();
    await flushPromises();
    expect(inDialog("Track 1 selected")).toBeTruthy();
    await press("Track 1 selected");
    expect(bodyOf(fetchMock, "/api/certificates/import-many").certificates).toHaveLength(1);
    expect(lastToast("error")).toBe("1 of 1 could not be added: Not readable");
    expect(dialog()).not.toBeNull();

    inDialog("", 'button[role="checkbox"][id]')?.click();
    await flushPromises();
    expect(inDialog("Track 2 selected")).toBeTruthy();
    inDialog("", 'button[role="checkbox"][id]')?.click();
    await flushPromises();
    expect(inDialog("Track 0 selected")?.hasAttribute("disabled")).toBe(true);
  });

  it("starts the adoption of one certificate with a safe name", async () => {
    install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScanner(wrapper);
    await press("Scan");
    const adopt = [...(dialog()?.querySelectorAll("button") ?? [])].filter(
      (button) => button.textContent?.trim() === "Set up renewal",
    );
    adopt[1].click();
    await flushPromises();
    expect(dialog()).toBeNull();
    expect(wrapper.text()).toContain("Your existing certificate and renewal setup stay untouched.");
    await nextStep(wrapper);
    expect(field(wrapper, "Certificate name").element).toHaveProperty("value", "b-c.example");
  });

  it("reads a remote machine, after a connection is chosen", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScanner(wrapper);
    await setControl("Where the certificates are", "remote");
    expect(inDialog("Scan")?.hasAttribute("disabled")).toBe(true);
    await setControl("Remote connection", "7");
    await setControl("Folder", " /etc/letsencrypt ");
    await press("Scan");
    expect(bodyOf(fetchMock, "/api/certificates/discover")).toEqual({
      path: "/etc/letsencrypt",
      location: "remote",
      remote_connection_id: 7,
    });

    await press("Track 2 selected");
    expect(bodyOf(fetchMock, "/api/certificates/import-many").certificates[0]).toMatchObject({
      key_path: "/certificates/live/a.example/privkey.pem",
      location: "remote",
      remote_connection_id: 7,
    });
  });

  it("explains an empty folder and a refused scan, and drops results when the place changes", async () => {
    const { handlers } = install({
      "POST /api/certificates/discover": { path: "/x", certificates: [], unchecked_directories: 0 },
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScanner(wrapper);
    await press("Scan");
    expect(dialog()?.textContent).toContain("No certificates found there.");
    expect(inDialog("Track")).toBeUndefined();

    handlers["POST /api/certificates/discover"] = response({ detail: "Not readable" }, 422);
    await press("Scan");
    expect(lastToast("error")).toBe("Not readable");
    expect(dialog()?.textContent).not.toContain("No certificates found there.");

    handlers["POST /api/certificates/discover"] = scanResult;
    await press("Scan");
    expect(dialog()?.textContent).toContain("2 found");
    await setControl("Folder", "/somewhere/else");
    expect(dialog()?.textContent).not.toContain("2 found");
  });

  it("lists Let's Encrypt certificates first and the others only on request", async () => {
    const other = { ...found("other.example"), letsencrypt: false, issuer: "Some Other CA" };
    const { fetchMock } = install({
      "POST /api/certificates/discover": {
        ...scanResult,
        certificates: [...scanResult.certificates, other],
      },
      "POST /api/certificates/import-many": {
        results: [
          { name: "a.example", status: "imported", detail: "" },
          { name: "b_c.example", status: "imported", detail: "" },
        ],
      },
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScanner(wrapper);
    await press("Scan");
    expect(dialog()?.textContent).toContain("2 found");
    expect(dialog()?.textContent).not.toContain("other.example");
    expect(dialog()?.textContent).toContain("Also show 1 certificate from other authorities");

    inDialog("", 'button[role="switch"]')?.click();
    await flushPromises();
    expect(dialog()?.textContent).toContain("3 found");
    expect(dialog()?.textContent).toContain("other.example");
    expect(dialog()?.textContent).toContain("Not Let's Encrypt");
    expect(inDialog("Track 2 selected")).toBeTruthy();

    inDialog("", 'button[aria-label="Track other.example"]')?.click();
    await flushPromises();
    expect(inDialog("Track 3 selected")).toBeTruthy();
    inDialog("", 'button[role="checkbox"][id]')?.click();
    await flushPromises();
    expect(inDialog("Track 0 selected")).toBeTruthy();
    inDialog("", 'button[role="checkbox"][id]')?.click();
    await flushPromises();
    expect(inDialog("Track 3 selected")).toBeTruthy();

    inDialog("", 'button[role="switch"]')?.click();
    await flushPromises();
    await press("Track 2 selected");
    const body = bodyOf(fetchMock, "/api/certificates/import-many");
    expect(body.certificates.map((item: { name: string }) => item.name)).toEqual([
      "a.example",
      "b_c.example",
    ]);
  });

  it("says when only other authorities' certificates were found", async () => {
    const other = { ...found("other.example"), letsencrypt: false };
    install({
      "POST /api/certificates/discover": { ...scanResult, certificates: [other] },
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScanner(wrapper);
    await press("Scan");
    expect(dialog()?.textContent).toContain("No Let's Encrypt certificates found there.");
    expect(inDialog("Track")).toBeUndefined();

    inDialog("", 'button[role="switch"]')?.click();
    await flushPromises();
    expect(dialog()?.textContent).toContain("other.example");
  });

  it("warns when the scan could not look in every folder", async () => {
    install({ "POST /api/certificates/discover": { ...scanResult, unchecked_directories: 3 } });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScanner(wrapper);
    await press("Scan");
    expect(dialog()?.textContent).toContain("stopped before it checked 3 folders");

    install({ "POST /api/certificates/discover": { ...scanResult, unchecked_directories: 1 } });
    await press("Scan");
    expect(dialog()?.textContent).toContain("stopped before it checked 1 folder,");
  });

  it("opens the file picker at the default place instead of the root", async () => {
    const { fetchMock, handlers } = install();
    handlers["GET /api/files/browse"] = {
      path: "/etc/letsencrypt/live",
      parent: "/etc/letsencrypt",
      entries: [],
    };
    const wrapper = await mountApp("test-token", "/certificates/new");
    await setRemote(wrapper);
    await wrapper
      .findAll("form")[1]
      .findAll("button")
      .find((button) => button.text() === "Browse")
      ?.trigger("click");
    await flushPromises();
    const call = fetchMock.mock.calls.find(([url]) => String(url).startsWith("/api/files/browse"));
    expect(String(call?.[0])).toContain("path=&");
    expect(String(call?.[0])).toContain("remote_connection_id=7");
  });
});

async function setRemote(wrapper: Wrapper) {
  const importForm = wrapper.findAll("form")[1];
  await importForm.findAll("select")[0].setValue("remote");
  await flushPromises();
  await wrapper.findAll("form")[1].get('select[aria-label="Remote connection"]').setValue("7");
  await flushPromises();
}
