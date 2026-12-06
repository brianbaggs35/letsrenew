import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { emptyHookForm, hookBody, hookFormFrom, hookProblem, hookSummary } from "./lib/hooks";
import type { DeployHook } from "./lib/types";
import {
  bodyOf,
  buttonWithText,
  certificate,
  chooseInDialog,
  field,
  installFetch,
  mountApp,
  remoteConnection,
  response,
  settings,
  type Wrapper,
  uuid,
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
const hook: DeployHook = {
  id: 5,
  certificate_id: uuid(1),
  name: "Link into Certbot",
  kind: "symlink",
  remote_connection_id: 7,
  remote_connection_name: "Web 1",
  directory: "/etc/letsencrypt/live/example.com",
  link_target_directory: "/srv/letsrenew/example.com",
  command: null,
  all_files: false,
  enabled: true,
  created_at: "2026-12-01T00:00:00Z",
  last_run_at: null,
  last_status: null,
  last_detail: null,
};
const reload: DeployHook = {
  ...hook,
  id: 6,
  name: "Reload nginx",
  kind: "command",
  directory: null,
  link_target_directory: null,
  command: "systemctl reload nginx",
  last_run_at: "2026-12-02T00:00:00Z",
  last_status: "failed",
  last_detail: "The command exited with status 1.",
};
const copy: DeployHook = {
  ...hook,
  id: 7,
  name: "Stage on the host",
  kind: "copy",
  remote_connection_id: null,
  remote_connection_name: null,
  directory: "/deploy/example.com",
  link_target_directory: null,
  all_files: true,
  last_run_at: "2026-12-03T00:00:00Z",
  last_status: "ok",
  last_detail: "Copied 4 files to /deploy/example.com",
};

const dialog = () => document.body.querySelector<HTMLElement>('[role="dialog"]');
const dialogButton = (text: string) =>
  [...(dialog()?.querySelectorAll<HTMLButtonElement>("button") ?? [])].find(
    (button) => button.textContent?.trim() === text,
  );
const dialogField = (label: string) => {
  const match = [...(dialog()?.querySelectorAll("label") ?? [])].find((item) =>
    item.textContent?.trim().startsWith(label),
  );
  return dialog()?.querySelector<HTMLInputElement>(`[id="${match?.getAttribute("for")}"]`);
};

async function fill(label: string, value: string) {
  const control = dialogField(label);
  if (!control) throw new Error(`No field ${label}`);
  control.value = value;
  control.dispatchEvent(
    new Event(control.tagName === "SELECT" ? "change" : "input", { bubbles: true }),
  );
  await flushPromises();
}

async function press(text: string) {
  dialogButton(text)?.click();
  await flushPromises();
}

const lastToast = (kind: "success" | "error") => vi.mocked(toast[kind]).mock.calls.at(-1)?.[0];

function install(extra: Record<string, unknown> = {}) {
  return installFetch({
    "/api/certificates": [certificate],
    "/api/remote-connections": [trusted],
    [`/api/certificates/${uuid(1)}/hooks`]: [hook, reload, copy],
    ...extra,
  });
}

describe("hook helpers", () => {
  it("validates each kind of hook", () => {
    const form = { ...emptyHookForm(), name: "Copy", directory: "/deploy/x" };
    expect(hookProblem(form)).toBe("");
    expect(hookProblem({ ...form, name: " " })).toBe("Give the hook a name.");
    expect(hookProblem({ ...form, directory: "deploy" })).toContain("absolute path");
    expect(hookProblem({ ...form, kind: "symlink" })).toContain("links point to");
    expect(hookProblem({ ...form, kind: "symlink", link_target_directory: "/srv/x" })).toBe("");
    expect(hookProblem({ ...form, kind: "command" })).toContain("choose a connection");
    expect(hookProblem({ ...form, kind: "command", remote_connection_id: 7 })).toBe(
      "Enter the command to run.",
    );
    expect(
      hookProblem({ ...form, kind: "command", remote_connection_id: 7, command: "reload" }),
    ).toBe("");
  });

  it("builds request bodies that leave out what a kind does not use", () => {
    const form = {
      ...emptyHookForm(),
      name: " Link ",
      kind: "symlink" as const,
      remote_connection_id: 7,
      directory: " /live/x ",
      link_target_directory: "/srv/x",
      command: "ignored",
      all_files: true,
    };
    expect(hookBody(form)).toEqual({
      name: "Link",
      kind: "symlink",
      remote_connection_id: 7,
      directory: "/live/x",
      link_target_directory: "/srv/x",
      command: null,
      all_files: true,
      enabled: true,
    });
    expect(hookBody({ ...form, kind: "copy", remote_connection_id: 0 })).toMatchObject({
      remote_connection_id: null,
      link_target_directory: null,
    });
    expect(hookBody({ ...form, kind: "command", command: " reload " })).toMatchObject({
      directory: null,
      link_target_directory: null,
      command: "reload",
      all_files: false,
    });
  });

  it("describes hooks and fills the form from one", () => {
    expect(hookSummary(hook)).toBe(
      "Links fullchain.pem and privkey.pem in /etc/letsencrypt/live/example.com to /srv/letsrenew/example.com on Web 1",
    );
    expect(hookSummary(copy)).toBe(
      "Copies all four Certbot files to /deploy/example.com on this machine",
    );
    expect(hookSummary(reload)).toBe("Runs “systemctl reload nginx” on Web 1");
    expect(hookFormFrom(reload)).toMatchObject({
      kind: "command",
      remote_connection_id: 7,
      directory: "",
    });
    expect(hookFormFrom(copy).remote_connection_id).toBe(0);
  });
});

describe("Hooks on a certificate", () => {
  let wrapper: Wrapper;

  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("lists the hooks with how they last went", async () => {
    install();
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    expect(wrapper.text()).toContain("After renewal");
    expect(wrapper.text()).toContain("Link into Certbot");
    expect(wrapper.text()).toContain("Not run yet");
    expect(wrapper.text()).toContain("The command exited with status 1.");
    expect(wrapper.text()).toContain("Failed");
    expect(wrapper.text()).toContain("Copied 4 files to /deploy/example.com");
  });

  it("shows an empty state, and none for a certificate that is only watched", async () => {
    install({ [`/api/certificates/${uuid(1)}/hooks`]: [] });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    expect(wrapper.text()).toContain("No hooks yet.");

    document.body.innerHTML = "";
    install({
      "/api/certificates": [{ ...certificate, managed: false }],
      [`/api/certificates/${uuid(1)}/hooks`]: [],
    });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    expect(wrapper.text()).not.toContain("After renewal");
  });

  it("adds a hook that links files on a remote machine", async () => {
    const { fetchMock } = install({
      [`POST /api/certificates/${uuid(1)}/hooks`]: { ...hook, id: 9 },
    });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    const add = wrapper.findAll("button").find((button) => button.text() === "Add hook");
    await add?.trigger("click");
    await flushPromises();
    expect(dialog()?.textContent).toContain("Add a hook");

    await press("Save hook");
    expect(dialog()?.textContent).toContain("Give the hook a name.");
    await fill("Name", "Link into Certbot");
    await fill("What it does", "symlink");
    await fill("Where", "7");
    await fill("Directory that holds the links", "/etc/letsencrypt/live/example.com");
    await fill("Directory the links point to", "/srv/letsrenew/example.com");
    await press("Save hook");

    expect(bodyOf(fetchMock, `/api/certificates/${uuid(1)}/hooks`)).toEqual({
      name: "Link into Certbot",
      kind: "symlink",
      remote_connection_id: 7,
      directory: "/etc/letsencrypt/live/example.com",
      link_target_directory: "/srv/letsrenew/example.com",
      command: null,
      all_files: false,
      enabled: true,
    });
    expect(lastToast("success")).toBe("Hook saved.");
    expect(dialog()).toBeNull();
  });

  it("changes a hook, and keeps the dialog open when the save is refused", async () => {
    const { fetchMock, handlers } = install({
      "PUT /api/hooks/6": response({ detail: "Remote commands are switched off." }, 409),
    });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    await wrapper.get('button[aria-label="Change Reload nginx"]').trigger("click");
    await flushPromises();
    expect(dialogField("Command")?.value).toBe("systemctl reload nginx");
    expect(dialog()?.textContent).toContain("Remote commands are switched off.");

    await fill("Command", "systemctl restart nginx");
    await press("Save hook");
    expect(lastToast("error")).toBe("Remote commands are switched off.");
    expect(dialog()).not.toBeNull();

    handlers["PUT /api/hooks/6"] = { ...reload };
    await press("Save hook");
    expect(bodyOf(fetchMock, "/api/hooks/6")).toMatchObject({
      kind: "command",
      command: "systemctl restart nginx",
      remote_connection_id: 7,
    });
    expect(dialog()).toBeNull();
  });

  it("saves a local copy hook and offers the deployment folder", async () => {
    const { fetchMock } = install({
      [`POST /api/certificates/${uuid(1)}/hooks`]: { ...copy, id: 10 },
    });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    const add = wrapper.findAll("button").find((button) => button.text() === "Add hook");
    await add?.trigger("click");
    await flushPromises();
    await fill("Name", "Stage");
    await fill("Directory that receives the files", "/deploy/stage");
    dialog()?.querySelector<HTMLElement>("#hook-all-files")?.click();
    await flushPromises();
    await press("Save hook");
    expect(bodyOf(fetchMock, `/api/certificates/${uuid(1)}/hooks`)).toMatchObject({
      kind: "copy",
      remote_connection_id: null,
      directory: "/deploy/stage",
      all_files: true,
    });
  });

  it("runs a hook now and reports how it went", async () => {
    const { handlers } = install({
      "POST /api/hooks/5/run": { id: 5, name: "x", status: "ok", detail: "Linked 2 files" },
    });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    await wrapper.get('button[aria-label="Run Link into Certbot now"]').trigger("click");
    await flushPromises();
    expect(lastToast("success")).toBe("Linked 2 files");

    handlers["POST /api/hooks/5/run"] = { id: 5, name: "x", status: "failed", detail: "Broken" };
    await wrapper.get('button[aria-label="Run Link into Certbot now"]').trigger("click");
    await flushPromises();
    expect(lastToast("error")).toBe("Broken");

    handlers["POST /api/hooks/5/run"] = response({ detail: "Hook not found" }, 404);
    await wrapper.get('button[aria-label="Run Link into Certbot now"]').trigger("click");
    await flushPromises();
    expect(lastToast("error")).toBe("Hook not found");
  });

  it("removes a hook after asking", async () => {
    const { fetchMock } = install({ "DELETE /api/hooks/6": { status: "deleted" } });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    await wrapper.get('button[aria-label="Remove Reload nginx"]').trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Remove Reload nginx?");
    await chooseInDialog("Remove hook");
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) => String(url) === "/api/hooks/6" && init?.method === "DELETE",
      ),
    ).toBe(true);
    expect(lastToast("success")).toBe("Hook removed.");
  });

  it("says when the hooks cannot be loaded and tries again", async () => {
    const { handlers } = install({
      [`/api/certificates/${uuid(1)}/hooks`]: response({ detail: "No managed certificate" }, 404),
    });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    expect(wrapper.text()).toContain("The hooks could not be loaded: No managed certificate");
    expect(toast.error).not.toHaveBeenCalled();

    handlers[`/api/certificates/${uuid(1)}/hooks`] = [hook];
    await buttonWithText(wrapper, "Try again")?.trigger("click");
    await flushPromises();
    expect(wrapper.text()).not.toContain("could not be loaded");
    expect(wrapper.text()).toContain("Link into Certbot");
  });

  it("warns on renewal when a hook failed", async () => {
    install({
      [`POST /api/certificates/${uuid(1)}/renew`]: {
        status: "renewed",
        hooks: [
          { id: 5, name: "Link", status: "ok", detail: "" },
          { id: 6, name: "Reload", status: "failed", detail: "Exit status 1" },
        ],
      },
    });
    wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    const renew = wrapper.findAll("button").find((button) => button.text() === "Renew now");
    await renew?.trigger("click");
    await flushPromises();
    expect(lastToast("error")).toBe("1 of 2 hooks failed: Exit status 1");
  });
});

describe("Deployment settings", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("saves the remote directory, the commands switch and the timeout", async () => {
    const { fetchMock, handlers } = install();
    handlers["PUT /api/settings"] = { ...settings };
    const wrapper = await mountApp("test-token", "/settings/deployment");
    expect(wrapper.text()).toContain("How certificates reach your machines");
    expect(
      (field(wrapper, "Certificate directory on remote").element as HTMLInputElement).value,
    ).toBe("/etc/letsencrypt/live");

    await field(wrapper, "Certificate directory on remote").setValue("/srv/certs");
    await field(wrapper, "Seconds a command").setValue("90");
    await wrapper.get('[role="switch"]').trigger("click");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/settings")).toEqual({
      ...settings,
      remote_certificate_directory: "/srv/certs",
      allow_remote_commands: true,
      hook_timeout_seconds: 90,
    });
    expect(lastToast("success")).toBe("Settings saved.");
  });
});
