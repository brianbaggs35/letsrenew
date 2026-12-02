import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  filterCertificates,
  isFiltering,
  noFilter,
  sortCertificates,
} from "./lib/certificate-filters";
import {
  buttonWithText,
  certificate,
  chooseInDialog,
  field,
  go,
  installFetch,
  bodyOf,
  mountApp,
  nextStep,
  response,
  type Wrapper,
  providers,
  remoteConnection,
  settings,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const remote = {
  ...certificate,
  id: 2,
  name: "far.example",
  domains: [],
  managed: false,
  location: "remote",
  remote_connection_id: 7,
  remote_connection_name: "Web 1",
  issuer: "Internal CA",
  issued_at: "2026-10-01T00:00:00Z",
  expires_at: "2026-12-20T00:00:00Z",
  days_left: 10,
};
const expired = {
  ...certificate,
  id: 3,
  name: "old.example",
  days_left: 0,
  expired: true,
  issued_at: "2026-01-01T00:00:00Z",
  expires_at: "2026-04-01T00:00:00Z",
};
const unreadable = {
  ...certificate,
  id: 4,
  name: "lost.example",
  days_left: null,
  expired: null,
  issued_at: null,
  expires_at: null,
  issuer: null,
};
const all = [certificate, remote, expired, unreadable];

const namesOf = (list: { name: string }[]) => list.map((item) => item.name);
const rows = (wrapper: Awaited<ReturnType<typeof mountApp>>) =>
  wrapper.findAll("tbody tr").map((row) => row.get("a").text());

describe("certificate filters", () => {
  const typed = all as never[];

  it("filters by search text, type, status and renewal", () => {
    expect(namesOf(filterCertificates(typed, noFilter()))).toHaveLength(4);
    const filter = (changes: object) => ({ ...noFilter(), ...changes });
    expect(namesOf(filterCertificates(typed, filter({ search: " internal " })))).toEqual([
      "far.example",
    ]);
    expect(namesOf(filterCertificates(typed, filter({ search: "web 1" })))).toEqual([
      "far.example",
    ]);
    expect(namesOf(filterCertificates(typed, filter({ search: "nothing" })))).toEqual([]);
    expect(namesOf(filterCertificates(typed, filter({ location: "remote" })))).toEqual([
      "far.example",
    ]);
    expect(namesOf(filterCertificates(typed, filter({ status: "expired" })))).toEqual([
      "old.example",
    ]);
    expect(namesOf(filterCertificates(typed, filter({ status: "unavailable" })))).toEqual([
      "lost.example",
    ]);
    expect(namesOf(filterCertificates(typed, filter({ renewal: "monitor" })))).toEqual([
      "far.example",
    ]);
    expect(namesOf(filterCertificates(typed, filter({ renewal: "auto" })))).toHaveLength(3);
    expect(isFiltering(noFilter())).toBe(false);
    expect(isFiltering(filter({ search: "x" }))).toBe(true);
  });

  it("sorts by expiry, issue date and name, with unreadable dates last", () => {
    expect(namesOf(sortCertificates(all as never[], "expires"))).toEqual([
      "old.example",
      "example.com",
      "far.example",
      "lost.example",
    ]);
    expect(namesOf(sortCertificates(all as never[], "issued"))).toEqual([
      "far.example",
      "example.com",
      "old.example",
      "lost.example",
    ]);
    expect(namesOf(sortCertificates(all as never[], "name"))).toEqual([
      "example.com",
      "far.example",
      "lost.example",
      "old.example",
    ]);
    expect(namesOf(sortCertificates([unreadable, unreadable] as never[], "expires"))).toHaveLength(
      2,
    );
  });
});

describe("Certificates index and certificate page", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  const install = (extra: Record<string, unknown> = {}) =>
    installFetch({
      "/api/certificates": all,
      "/api/providers": providers,
      "/api/settings": { ...settings, renew_before_days: 21 },
      "/api/remote-connections": [],
      ...extra,
    });

  it("lists the certificates with their dates, soonest expiry first", async () => {
    install();
    const wrapper = await mountApp("test-token");
    expect(rows(wrapper)).toEqual(["old.example", "example.com", "far.example", "lost.example"]);
    const text = wrapper.get("table").text();
    expect(text).toContain("Issued");
    expect(text).toContain("Remote");
    expect(text).toContain("Web 1");
    expect(text).toContain("Monitor only");
    expect(wrapper.get("output").text()).toBe("Showing 4 of 4 certificates");
    expect(wrapper.find('a[href="/certificates/new"]').exists()).toBe(true);
  });

  it("filters and sorts the list and clears the filters", async () => {
    install();
    const wrapper = await mountApp("test-token");
    await field(wrapper, "Type").setValue("remote");
    expect(rows(wrapper)).toEqual(["far.example"]);
    expect(wrapper.get("output").text()).toBe("Showing 1 of 4 certificates");

    await field(wrapper, "Search").setValue("nothing like it");
    expect(wrapper.text()).toContain("No certificates match these filters.");
    expect(wrapper.find("table").exists()).toBe(false);
    await buttonWithText(wrapper, "Clear filters")?.trigger("click");
    expect(rows(wrapper)).toHaveLength(4);
    expect((field(wrapper, "Search").element as HTMLInputElement).value).toBe("");

    await field(wrapper, "Status").setValue("expiring");
    expect(rows(wrapper)).toEqual(["far.example"]);
    await field(wrapper, "Status").setValue("all");
    await field(wrapper, "Renewal").setValue("auto");
    expect(rows(wrapper)).toHaveLength(3);
    await field(wrapper, "Sort by").setValue("name");
    expect(rows(wrapper)).toEqual(["example.com", "lost.example", "old.example"]);
    await wrapper.get("form[role=search] button").trigger("click");
    expect(rows(wrapper)).toHaveLength(4);
  });

  it("shows an empty state that leads to the new certificate page", async () => {
    install({ "/api/certificates": [] });
    const wrapper = await mountApp("test-token");
    expect(wrapper.text()).toContain("No certificates tracked yet.");
    await wrapper.get('a[href="/certificates/new"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates/new");
    expect(wrapper.text()).toContain("Add a certificate.");
    expect(wrapper.get('nav[aria-label="breadcrumb"]').text()).toContain("New certificate");
  });

  const toVerificationStep = async (wrapper: Wrapper) => {
    await nextStep(wrapper);
    await field(wrapper, "Certificate name").setValue("example.com");
    await field(wrapper, "Domains").setValue("example.com");
    await nextStep(wrapper);
  };

  it("offers only enabled DNS providers when issuing a certificate", async () => {
    install({ "/api/providers": [{ ...providers[0], enabled: false }, providers[1]] });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await toVerificationStep(wrapper);
    const options = wrapper.findAll("select option").map((option) => option.text());
    expect(options).not.toContain("IONOS");
    expect(options).toContain("No credentials");
  });

  it("asks for an enabled DNS provider when none is enabled", async () => {
    install({ "/api/providers": [{ ...providers[0], enabled: false }] });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await toVerificationStep(wrapper);
    expect(wrapper.text()).toContain(
      "Add and enable a DNS provider in the DNS providers tab first.",
    );
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Choose an enabled DNS provider to verify the domains.");
  });

  it("goes back through the wizard and holds a remote certificate until a connection is chosen", async () => {
    install({ "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Step 2 of 4: General");
    await buttonWithText(wrapper, "Back")?.trigger("click");
    expect(wrapper.text()).toContain("Step 1 of 4: Location");
    expect(buttonWithText(wrapper, "Back")?.attributes("disabled")).toBeDefined();

    await field(wrapper, "Certificate type").setValue("remote");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Choose a remote connection and a directory on that machine.");
    expect(wrapper.text()).toContain("Step 1 of 4: Location");
  });

  it("shows that the certificate is being issued until the request finishes", async () => {
    let finish = () => {};
    const { handlers } = install({ "/api/providers": providers });
    handlers["POST /api/certificates/issue"] = () =>
      new Promise((resolve) => {
        finish = () => resolve(response({ status: "issued" }, 202));
      });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await field(wrapper, "Copy to directory").setValue("/deploy/example.com");
    await nextStep(wrapper);
    await field(wrapper, "Certificate name").setValue("example.com");
    await field(wrapper, "Domains").setValue("example.com");
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Step 4 of 4: Review");

    const issuing = nextStep(wrapper);
    await flushPromises();
    expect(buttonWithText(wrapper, "Issuing certificate…")?.attributes("disabled")).toBeDefined();
    finish();
    await issuing;
    expect(toast.success).toHaveBeenCalledWith("Certificate issued and deployed.");
  });

  it("renews, checks and stops tracking from the list", async () => {
    install({
      "POST /api/certificates/2/check": {},
      "POST /api/certificates/1/renew": {},
      "DELETE /api/certificates/2": {},
    });
    const wrapper = await mountApp("test-token");
    await wrapper.get('button[aria-label="Renew example.com"]').trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Renewal completed and files deployed.");
    await wrapper.get('button[aria-label="Check far.example"]').trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Certificate checked.");
    await wrapper.get('button[aria-label="Stop tracking far.example"]').trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Stop tracking far.example?");
    await chooseInDialog("Stop tracking");
    expect(toast.success).toHaveBeenCalledWith("Certificate removed from tracking.");
  });

  it("shows everything about a managed local certificate", async () => {
    install();
    const wrapper = await mountApp("test-token", "/certificates/1");
    expect(wrapper.get("h1").text()).toBe("example.com");
    const text = wrapper.text();
    expect(text).toContain("45 days left");
    expect(text).toContain("Let's Encrypt");
    expect(text).toContain("Local: on this machine");
    expect(text).toContain("/cert/example.pem");
    expect(text).toContain("/cert/example.key");
    expect(text).toContain("/deploy");
    expect(text).toContain("IONOS");
    expect(text).toContain("21 days or fewer are left");
    expect(wrapper.find('[aria-label="Time left on example.com"]').exists()).toBe(true);
    expect(wrapper.get('nav[aria-label="breadcrumb"]').text()).toContain("Certificates");
  });

  it("shows a remote certificate that is only watched, and checks it", async () => {
    const { fetchMock } = install({ "POST /api/certificates/2/check": {} });
    const wrapper = await mountApp("test-token", "/certificates/2");
    const text = wrapper.text();
    expect(text).toContain("Remote: on another machine");
    expect(text).toContain("Web 1");
    expect(text).toContain("Certificate file (on the remote machine)");
    expect(text).toContain("Monitored only");
    expect(text).toContain("Not recorded for certificates that were added to be watched.");
    await buttonWithText(wrapper, "Check now")?.trigger("click");
    await flushPromises();
    expect(fetchMock.mock.calls.some(([url]) => String(url) === "/api/certificates/2/check")).toBe(
      true,
    );
  });

  it("shows a certificate that cannot be read and one that serves the app", async () => {
    install({ "/api/certificates": [unreadable, { ...certificate, id: 5, serves_app: true }] });
    const wrapper = await mountApp("test-token", "/certificates/4");
    expect(wrapper.text()).toContain("could not be read, so its dates are unknown");
    expect(buttonWithText(wrapper, "Check now")).toBeUndefined();
    await go(wrapper, "/certificates/5");
    expect(wrapper.text()).toContain("Serving Let's Renew");
    await go(wrapper, "/certificates/6");
    expect(wrapper.text()).toContain("This certificate is not tracked, or it was removed.");
    await wrapper.get('a[href="/certificates"]:not([aria-current])').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
  });

  it("renews and stops tracking from the certificate page", async () => {
    const { handlers } = install({ "POST /api/certificates/1/renew": {} });
    const wrapper = await mountApp("test-token", "/certificates/1");
    await buttonWithText(wrapper, "Renew now")?.trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Renewal completed and files deployed.");

    await buttonWithText(wrapper, "Stop tracking")?.trigger("click");
    await flushPromises();
    await chooseInDialog("Cancel");
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates/1");

    handlers["DELETE /api/certificates/1"] = {};
    handlers["/api/certificates"] = [remote];
    await buttonWithText(wrapper, "Stop tracking")?.trigger("click");
    await flushPromises();
    await chooseInDialog("Stop tracking");
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
  });

  it("stays on the page when stopping fails", async () => {
    const { handlers } = install();
    const wrapper = await mountApp("test-token", "/certificates/1");
    handlers["DELETE /api/certificates/1"] = { ok: false, status: 500, json: async () => ({}) };
    await buttonWithText(wrapper, "Stop tracking")?.trigger("click");
    await flushPromises();
    await chooseInDialog("Stop tracking");
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates/1");
  });
});

describe("Changing a certificate's copy destination", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  const managed = { ...certificate, managed: true, serves_app: false };

  it("copies the certificate to a new local directory and closes", async () => {
    const { fetchMock, handlers } = installFetch({
      "/api/certificates": [managed],
      "/api/providers": providers,
      "/api/remote-connections": [],
    });
    handlers["PUT /api/certificates/1/destination"] = response({ status: "copied" });
    const wrapper = await mountApp("test-token", "/certificates/1");
    await buttonWithText(wrapper, "Change copy destination")?.trigger("click");
    expect(wrapper.text()).toContain("Step 1 of 2: Destination");
    await field(wrapper, "Copy to directory").setValue("/copies/example");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Step 2 of 2: Review");
    await nextStep(wrapper);
    expect(bodyOf(fetchMock, "/api/certificates/1/destination")).toEqual({
      location: "local",
      deploy_path: "/copies/example",
      remote_connection_id: null,
      remote_deploy_path: null,
    });
    expect(toast.success).toHaveBeenCalledWith(
      "Copy destination saved and the certificate copied there.",
    );
    expect(wrapper.text()).not.toContain("Step 1 of 2: Destination");
  });

  it("asks for a remote connection and a directory before saving a remote copy", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [managed],
      "/api/providers": providers,
      "/api/remote-connections": [{ ...remoteConnection, id: 7, name: "Web 1" }],
    });
    const wrapper = await mountApp("test-token", "/certificates/1");
    await buttonWithText(wrapper, "Change copy destination")?.trigger("click");
    await field(wrapper, "Certificate type").setValue("remote");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Choose a remote connection and a directory on that machine.");
    await field(wrapper, "Remote connection").setValue("7");
    await field(wrapper, "Directory on the remote machine").setValue("/etc/ssl/example");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Web 1");
    await nextStep(wrapper);
    expect(bodyOf(fetchMock, "/api/certificates/1/destination")).toEqual({
      location: "remote",
      deploy_path: null,
      remote_connection_id: 7,
      remote_deploy_path: "/etc/ssl/example",
    });
  });

  it("goes back and keeps the wizard open when saving fails", async () => {
    const { handlers } = installFetch({
      "/api/certificates": [managed],
      "/api/providers": providers,
      "/api/remote-connections": [],
    });
    handlers["PUT /api/certificates/1/destination"] = response({ detail: "copy failed" }, 502);
    const wrapper = await mountApp("test-token", "/certificates/1");
    await buttonWithText(wrapper, "Change copy destination")?.trigger("click");
    await nextStep(wrapper);
    await buttonWithText(wrapper, "Back")?.trigger("click");
    expect(wrapper.text()).toContain("Step 1 of 2: Destination");
    await nextStep(wrapper);
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Step 2 of 2: Review");
    expect(wrapper.text()).toContain("Save and copy");
  });

  it("is not offered for a certificate that serves Let's Renew's own HTTPS", async () => {
    installFetch({
      "/api/certificates": [{ ...managed, serves_app: true }],
      "/api/providers": providers,
    });
    const wrapper = await mountApp("test-token", "/certificates/1");
    expect(buttonWithText(wrapper, "Change copy destination")).toBeUndefined();
  });
});
