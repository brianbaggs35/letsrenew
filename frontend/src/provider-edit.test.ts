import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  bodyOf,
  catalog,
  dialog,
  dialogField,
  fillDialogField,
  installFetch,
  mountApp,
  pressDialogButton,
  providers,
  response,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const custom = {
  ...providers[1],
  id: 3,
  name: "Custom DNS",
  plugin: "custom",
  has_credentials: true,
  configured_fields: ["dns_custom_key"],
};
const google = {
  ...providers[0],
  id: 4,
  name: "Google",
  plugin: "google",
  package: "certbot-dns-google",
  configured_fields: ["service_account_json"],
  values: {},
  options: {},
};
const install = (overrides: Record<string, unknown> = {}) =>
  installFetch({
    "/api/providers": providers,
    "PUT /api/providers/1": {},
    ...overrides,
  });

async function openEditor(path = "/settings/dns-providers", name = "IONOS") {
  const wrapper = await mountApp("test-token", path);
  await wrapper.get(`button[aria-label="Edit ${name}"]`).trigger("click");
  await flushPromises();
  return wrapper;
}

describe("Editing a DNS provider", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.mocked(toast.success).mockClear();
    vi.mocked(toast.error).mockClear();
  });

  it("opens with what is saved, shows no secret and says which ones are saved", async () => {
    install();
    const wrapper = await openEditor();

    expect(dialog()?.textContent).toContain("Edit IONOS");
    expect(dialogField("Configuration name")?.value).toBe("IONOS");
    expect(dialogField("API endpoint")?.value).toBe("https://api.example.test");
    expect(dialogField("Plugin options JSON")?.value).toBe('{"propagation-seconds":"60"}');
    for (const label of ["API key prefix", "API key secret"]) {
      expect(dialogField(label)?.getAttribute("type")).toBe("password");
      expect(dialogField(label)?.value).toBe("");
      expect(dialogField(label)?.getAttribute("placeholder")).toBe("••••••••");
    }
    expect(dialog()?.textContent).toContain("Saved. Leave empty to keep it.");
    wrapper.unmount();
  });

  it("sends only the secrets that were typed, so the rest keep their saved values", async () => {
    const { fetchMock } = install();
    const wrapper = await openEditor();

    await fillDialogField("Configuration name", "IONOS (new key)");
    await fillDialogField("API key secret", "new-secret");
    await pressDialogButton("Save changes");

    expect(bodyOf(fetchMock, "/api/providers/1")).toEqual({
      name: "IONOS (new key)",
      credentials: {
        dns_ionos_secret: "new-secret",
        dns_ionos_endpoint: "https://api.example.test",
      },
      options: { "propagation-seconds": "60" },
    });
    expect(toast.success).toHaveBeenCalledWith(
      "DNS provider updated. Credentials are encrypted in the database.",
    );
    expect(dialog()).toBeNull();
    wrapper.unmount();
  });

  it("clears a setting that was emptied and replaces the options", async () => {
    const { fetchMock } = install();
    const wrapper = await openEditor();

    await fillDialogField("API endpoint", "");
    await fillDialogField("Plugin options JSON", '{"propagation-seconds":"120"}');
    await pressDialogButton("Save changes");

    expect(bodyOf(fetchMock, "/api/providers/1")).toEqual({
      name: "IONOS",
      credentials: { dns_ionos_endpoint: "" },
      options: { "propagation-seconds": "120" },
    });
    wrapper.unmount();
  });

  it("keeps the dialog open and shows the reason when the change is refused", async () => {
    install({ "PUT /api/providers/1": response({ detail: "Server is required" }, 422) });
    const wrapper = await openEditor();

    await pressDialogButton("Save changes");

    expect(toast.error).toHaveBeenCalledWith("Server is required");
    expect(dialog()).not.toBeNull();
    expect(dialogField("Configuration name")?.value).toBe("IONOS");
    wrapper.unmount();
  });

  it("refuses options that are not a JSON object, and can be cancelled", async () => {
    const { fetchMock } = install();
    const wrapper = await openEditor();

    for (const text of ["nope", "[1]", "null"]) {
      await fillDialogField("Plugin options JSON", text);
      await pressDialogButton("Save changes");
      expect(dialog()?.querySelector('[role="alert"]')?.textContent).toBe(
        "The plugin options must be valid JSON, such as {}.",
      );
    }
    expect(fetchMock.mock.calls.some((call) => call[1]?.method === "PUT")).toBe(false);

    await pressDialogButton("Cancel");
    expect(dialog()).toBeNull();
    wrapper.unmount();
  });

  it("starts again from what is saved each time it opens", async () => {
    install();
    const wrapper = await openEditor();
    await fillDialogField("API key secret", "typed-but-not-saved");
    await pressDialogButton("Cancel");

    await wrapper.get('button[aria-label="Edit IONOS"]').trigger("click");
    await flushPromises();

    expect(dialogField("API key secret")?.value).toBe("");
    wrapper.unmount();
  });

  it("edits a hidden JSON credential and one for another plugin, and keeps them when left empty", async () => {
    const { fetchMock } = install({
      "/api/providers": [google, custom],
      "PUT /api/providers/3": {},
      "PUT /api/providers/4": {},
    });
    const wrapper = await openEditor("/settings/dns-providers", "Google");

    expect(dialogField("Service account JSON")?.getAttribute("type")).toBe("password");
    await fillDialogField("Service account JSON", '{"project_id":"new"}');
    await pressDialogButton("Save changes");
    expect(bodyOf(fetchMock, "/api/providers/4").credentials).toEqual({
      service_account_json: '{"project_id":"new"}',
    });

    await wrapper.get('button[aria-label="Edit Custom DNS"]').trigger("click");
    await flushPromises();
    expect(dialogField("Credentials JSON")?.getAttribute("type")).toBe("password");
    expect(dialog()?.textContent).toContain("Saved. Leave empty to keep them");
    await pressDialogButton("Save changes");
    expect(bodyOf(fetchMock, "/api/providers/3").credentials).toEqual({});

    await wrapper.get('button[aria-label="Edit Custom DNS"]').trigger("click");
    await flushPromises();
    await fillDialogField("Credentials JSON", '{"dns_custom_key":"fresh"}');
    await pressDialogButton("Save changes");
    expect(bodyOf(fetchMock, "/api/providers/3").credentials).toEqual({
      dns_custom_key: "fresh",
    });
    wrapper.unmount();
  });

  it("says when a provider has no credentials yet", async () => {
    install({ "/api/providers": [{ ...custom, has_credentials: false, configured_fields: [] }] });
    const wrapper = await openEditor("/settings/dns-providers", "Custom DNS");

    expect(dialog()?.textContent).toContain("Hidden as you type.");
    await fillDialogField("Credentials JSON", "{not json");
    await pressDialogButton("Save changes");
    expect(dialog()?.querySelector('[role="alert"]')?.textContent).toContain(
      "The credentials must be valid JSON",
    );
    wrapper.unmount();
  });
});

describe("Hiding credentials as they are typed", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  it("hides every key, token and secret of every provider, and shows only the settings", async () => {
    installFetch({ "/api/providers/catalog": catalog });
    const wrapper = await mountApp("test-token", "/settings/dns-providers");
    const select = wrapper.get('select[aria-label="Provider"]');

    for (const item of catalog) {
      await select.setValue(item.plugin);
      for (const field of item.fields) {
        const input = wrapper.get(
          `[id="${wrapper
            .findAll("label")
            .find((label) => label.text().startsWith(field.label))
            ?.attributes("for")}"]`,
        );
        expect(input.attributes("type") === "password", `${item.name}: ${field.label}`).toBe(
          field.secret,
        );
      }
    }
    wrapper.unmount();
  });

  it("keeps password managers from offering to save a credential as a login", async () => {
    installFetch();
    const wrapper = await mountApp("test-token", "/settings/dns-providers");

    const secret = wrapper.get('input[type="password"]');
    expect(secret.attributes("autocomplete")).toBe("new-password");
    expect(secret.attributes("spellcheck")).toBe("false");
    wrapper.unmount();
  });
});
