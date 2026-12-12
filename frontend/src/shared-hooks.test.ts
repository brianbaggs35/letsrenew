import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { navigation } from "./navigation";
import type { DeployHook, SharedHook } from "./lib/types";
import {
  bodyOf,
  buttonWithText,
  certificate,
  chooseInDialog,
  dialog,
  dialogButton,
  fillDialogField,
  installFetch,
  mountApp,
  pressDialogButton,
  remoteConnection,
  response,
  type Wrapper,
  uuid,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const trusted = { ...remoteConnection, host_key_fingerprint: "SHA256:abc" };
const other = { ...certificate, id: uuid(2), name: "other.example", domains: ["other.example"] };
const watched = { ...certificate, id: uuid(3), name: "watch.example", managed: false };
const stage: SharedHook = {
  id: 7,
  name: "Stage on the host",
  kind: "copy",
  remote_connection_id: null,
  remote_connection_name: null,
  directory: "/deploy/shared",
  link_target_directory: null,
  command: null,
  all_files: true,
  enabled: true,
  created_at: "2026-12-01T00:00:00Z",
  certificates: [
    { id: certificate.id, name: "example.com" },
    { id: other.id, name: "other.example" },
  ],
};
const reload: SharedHook = {
  ...stage,
  id: 8,
  name: "Reload nginx",
  kind: "command",
  remote_connection_id: 7,
  remote_connection_name: "Web 1",
  directory: null,
  command: "systemctl reload nginx",
  all_files: false,
  enabled: false,
  certificates: [],
};
const lastToast = (kind: "success" | "error") => vi.mocked(toast[kind]).mock.calls.at(-1)?.[0];
const call = (
  fetchMock: ReturnType<typeof installFetch>["fetchMock"],
  method: string,
  url: string,
) => fetchMock.mock.calls.find(([path, init]) => String(path) === url && init?.method === method);

function install(extra: Record<string, unknown> = {}) {
  return installFetch({
    "/api/certificates": [certificate, other, watched],
    "/api/remote-connections": [trusted],
    "/api/hooks": [stage, reload],
    ...extra,
  });
}

describe("the Hooks page", () => {
  let wrapper: Wrapper;
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("has a menu link directly below Automations", () => {
    const labels = navigation.map((item) => item.label);
    expect(labels[labels.indexOf("Automations") + 1]).toBe("Hooks");
    expect(navigation.find((item) => item.label === "Hooks")?.to).toBe("/hooks");
  });

  it("lists every hook with what it does and the certificates that use it", async () => {
    install();
    wrapper = await mountApp("test-token", "/hooks");
    expect(wrapper.get('[data-slot="sidebar-content"] [aria-current="page"]').text()).toBe("Hooks");
    expect(wrapper.text()).toContain("Stage on the host");
    expect(wrapper.text()).toContain(
      "Copies all four Certbot files to /deploy/shared on this machine",
    );
    expect(wrapper.text()).toContain("Used by");
    expect(wrapper.text()).toContain("example.com");
    expect(wrapper.text()).toContain("other.example");
    expect(wrapper.text()).toContain("Reload nginx");
    expect(wrapper.text()).toContain("Paused");
    expect(wrapper.text()).toContain("No certificate yet. Choose some");
  });

  it("shows an empty state, and says when the hooks cannot be loaded", async () => {
    const { handlers } = install({ "/api/hooks": [] });
    wrapper = await mountApp("test-token", "/hooks");
    expect(wrapper.text()).toContain("No hooks yet.");

    document.body.innerHTML = "";
    handlers["/api/hooks"] = response({ detail: "Database is down" }, 500);
    wrapper = await mountApp("test-token", "/hooks");
    expect(wrapper.text()).toContain("The hooks could not be loaded: Database is down");
    handlers["/api/hooks"] = [stage];
    await buttonWithText(wrapper, "Try again")?.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Stage on the host");
  });

  it("creates a hook, then asks which certificates use it", async () => {
    const created: SharedHook = { ...stage, id: 9, name: "Fresh", certificates: [] };
    const { fetchMock, handlers } = install({
      "POST /api/hooks": created,
      "PUT /api/hooks/9/certificates": {
        ...created,
        certificates: [{ id: other.id, name: "other.example" }],
      },
    });
    wrapper = await mountApp("test-token", "/hooks");
    await buttonWithText(wrapper, "New hook")?.trigger("click");
    await flushPromises();
    await fillDialogField("Name", "Fresh");
    await fillDialogField("Directory that receives the files", "/deploy/fresh");
    handlers["/api/hooks"] = [stage, reload, created];
    await pressDialogButton("Save hook");

    expect(bodyOf(fetchMock, "/api/hooks")).toMatchObject({ name: "Fresh", kind: "copy" });
    expect(lastToast("success")).toBe("Hook saved.");
    // Only managed certificates can use a hook.
    expect(dialog()?.textContent).toContain("Certificates that use Fresh");
    expect(dialog()?.textContent).toContain("other.example");
    expect(dialog()?.textContent).not.toContain("watch.example");
    dialog()?.querySelector<HTMLElement>('button[aria-label="Use on other.example"]')?.click();
    await flushPromises();
    await pressDialogButton("Save");

    expect(bodyOf(fetchMock, "/api/hooks/9/certificates")).toEqual({ certificate_ids: [other.id] });
    expect(lastToast("success")).toBe("The certificates that use the hook are saved.");
    expect(dialog()).toBeNull();
  });

  it("changes which certificates use a hook, starting from the ones that do", async () => {
    const { fetchMock } = install({ "PUT /api/hooks/7/certificates": stage });
    wrapper = await mountApp("test-token", "/hooks");
    await wrapper
      .get('button[aria-label="Choose the certificates that use Stage on the host"]')
      .trigger("click");
    await flushPromises();
    const used = (name: string) =>
      dialog()?.querySelector(`button[aria-label="Use on ${name}"]`)?.getAttribute("aria-checked");
    expect(used("example.com")).toBe("true");
    expect(used("other.example")).toBe("true");
    dialog()?.querySelector<HTMLElement>('button[aria-label="Use on example.com"]')?.click();
    await flushPromises();
    await pressDialogButton("Save");
    expect(bodyOf(fetchMock, "/api/hooks/7/certificates")).toEqual({
      certificate_ids: [other.id],
    });
  });

  it("says so when there is no managed certificate to choose", async () => {
    install({ "/api/certificates": [watched] });
    wrapper = await mountApp("test-token", "/hooks");
    await wrapper
      .get('button[aria-label="Choose the certificates that use Reload nginx"]')
      .trigger("click");
    await flushPromises();
    expect(dialog()?.textContent).toContain("There are no managed certificates yet.");
    expect(dialogButton("Save")?.disabled).toBe(true);
  });

  it("changes a hook for every certificate, and keeps the dialog open when it is refused", async () => {
    const { fetchMock, handlers } = install({
      "PUT /api/hooks/7": response({ detail: "Remote commands are switched off" }, 409),
    });
    wrapper = await mountApp("test-token", "/hooks");
    await wrapper.get('button[aria-label="Change Stage on the host"]').trigger("click");
    await flushPromises();
    await fillDialogField("Name", "Stage elsewhere");
    await pressDialogButton("Save hook");
    expect(lastToast("error")).toBe("Remote commands are switched off");
    expect(dialog()).not.toBeNull();

    handlers["PUT /api/hooks/7"] = { ...stage, name: "Stage elsewhere" };
    await pressDialogButton("Save hook");
    expect(bodyOf(fetchMock, "/api/hooks/7")).toMatchObject({ name: "Stage elsewhere" });
    expect(dialog()).toBeNull();
  });

  it("deletes a hook after saying how many certificates lose it", async () => {
    const { fetchMock } = install({ "DELETE /api/hooks/7": { status: "deleted" } });
    wrapper = await mountApp("test-token", "/hooks");
    await wrapper.get('button[aria-label="Delete Stage on the host"]').trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Delete Stage on the host?");
    expect(document.body.textContent).toContain("stop running for 2 certificates");
    await chooseInDialog("Delete hook");
    expect(call(fetchMock, "DELETE", "/api/hooks/7")).toBeDefined();
    expect(lastToast("success")).toBe("Hook deleted.");

    await wrapper.get('button[aria-label="Delete Reload nginx"]').trigger("click");
    await flushPromises();
    expect(document.body.textContent).not.toContain("stop running for");
  });
});

describe("sharing hooks from a certificate", () => {
  let wrapper: Wrapper;
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  const used: DeployHook = {
    ...stage,
    certificate_id: certificate.id,
    last_run_at: null,
    last_status: null,
    last_detail: null,
    other_certificates: 1,
  };

  it("says when a hook is shared, and offers the hooks it does not use yet", async () => {
    const { fetchMock } = install({
      [`/api/certificates/${certificate.id}/hooks`]: [used],
      [`PUT /api/certificates/${certificate.id}/hooks/8`]: { ...used, id: 8 },
    });
    wrapper = await mountApp("test-token", `/certificates/${certificate.id}`);
    expect(wrapper.text()).toContain("Shared with 1 other certificate");
    expect(wrapper.text()).not.toContain("Shared with 1 other certificates");

    await buttonWithText(wrapper, "Use a hook")?.trigger("click");
    await flushPromises();
    // The hook this certificate already uses is not offered again.
    expect(dialog()?.textContent).toContain("Reload nginx");
    expect(dialog()?.textContent).not.toContain("Stage on the host");
    expect(dialog()?.textContent).toContain("Not used by any certificate yet");
    dialog()?.querySelector<HTMLElement>('button[aria-label="Use Reload nginx"]')?.click();
    await flushPromises();

    expect(call(fetchMock, "PUT", `/api/certificates/${certificate.id}/hooks/8`)).toBeDefined();
    expect(dialog()).toBeNull();
  });

  it("names the certificates that already use an offered hook, and says when none is left", async () => {
    const { handlers } = install({
      [`/api/certificates/${certificate.id}/hooks`]: [],
      "/api/hooks": [stage],
      [`PUT /api/certificates/${certificate.id}/hooks/7`]: response({ detail: "Too many" }, 409),
    });
    wrapper = await mountApp("test-token", `/certificates/${certificate.id}`);
    await buttonWithText(wrapper, "Use a hook")?.trigger("click");
    await flushPromises();
    expect(dialog()?.textContent).toContain("Used by example.com, other.example");
    dialog()?.querySelector<HTMLElement>('button[aria-label="Use Stage on the host"]')?.click();
    await flushPromises();
    expect(lastToast("error")).toBe("Too many");
    expect(dialog()).not.toBeNull();

    await pressDialogButton("Close");
    handlers["/api/hooks"] = [];
    await buttonWithText(wrapper, "Use a hook")?.trigger("click");
    await flushPromises();
    expect(dialog()?.textContent).toContain("There is no other hook to use.");
  });

  it("says when the hooks cannot be loaded and tries again", async () => {
    const { handlers } = install({
      [`/api/certificates/${certificate.id}/hooks`]: [],
      "/api/hooks": response({ detail: "Database is down" }, 500),
    });
    wrapper = await mountApp("test-token", `/certificates/${certificate.id}`);
    await buttonWithText(wrapper, "Use a hook")?.trigger("click");
    await flushPromises();
    expect(dialog()?.textContent).toContain("The hooks could not be loaded: Database is down");
    handlers["/api/hooks"] = [reload];
    await pressDialogButton("Try again");
    expect(dialog()?.textContent).toContain("Reload nginx");
  });
});
