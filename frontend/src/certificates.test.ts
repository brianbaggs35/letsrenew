import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CertificateFilters from "@/components/certificates/CertificateFilters.vue";
import DestinationFields from "@/components/certificates/DestinationFields.vue";
import { certificateLocation, certificateRenewal } from "./lib/certificate-detail";
import {
  filterCertificates,
  isFiltering,
  noFilter,
  sortCertificates,
} from "./lib/certificate-filters";
import type { Certificate } from "./lib/types";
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
  uuid,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const remote = {
  ...certificate,
  id: uuid(2),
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
  id: uuid(3),
  name: "old.example",
  days_left: 0,
  expired: true,
  issued_at: "2026-01-01T00:00:00Z",
  expires_at: "2026-04-01T00:00:00Z",
};
const unreadable = {
  ...certificate,
  id: uuid(4),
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

describe("certificate detail information", () => {
  const managedCertificate = certificate as Certificate;

  it("describes certificate locations including imported remote files", () => {
    expect(certificateLocation(undefined)).toEqual([]);
    expect(certificateLocation(managedCertificate)).toMatchObject([
      { label: "Type", value: "Local: on this machine" },
      { label: "Connection", value: null },
      { label: "Certificate file", value: managedCertificate.cert_path },
      { label: "Private key file", value: managedCertificate.key_path },
      { label: "Copied to", value: managedCertificate.deploy_path },
    ]);

    const remoteImported = {
      ...managedCertificate,
      managed: false,
      location: "remote",
      remote_deploy_path: "/etc/ssl",
    } as Certificate;
    expect(certificateLocation(remoteImported)).toMatchObject([
      { label: "Type", value: "Remote: on another machine" },
      { label: "Connection", value: remoteImported.remote_connection_name },
      { label: "Certificate file (on the remote machine)" },
      { label: "Private key file", value: remoteImported.key_path },
      { label: "Copied to (on the remote machine)", value: "/etc/ssl" },
    ]);

    const managedRemote = { ...remoteImported, managed: true } as Certificate;
    expect(certificateLocation(managedRemote)[2].label).toBe("Certificate file");
  });

  it("describes monitored, paused and scheduled renewal states", () => {
    expect(certificateRenewal(undefined, false, null, 30)).toEqual([]);
    expect(certificateRenewal({ ...managedCertificate, managed: false }, false, null, 30)).toEqual([
      { label: "Renewal", value: "Monitored only: Let's Renew does not renew it" },
    ]);
    expect(certificateRenewal(managedCertificate, false, null, 30)).toEqual([
      { label: "Renewal", value: "Automatic renewal is not scheduled" },
    ]);
    expect(certificateRenewal(managedCertificate, true, "IONOS", 21)).toEqual([
      { label: "Renewal", value: "Renewed automatically" },
      { label: "DNS provider", value: "IONOS" },
      { label: "Renews when", value: "21 days or fewer are left" },
    ]);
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
    const clearButtons = wrapper
      .findAll("button")
      .filter((button) => button.text() === "Clear filters");
    await clearButtons.at(-1)?.trigger("click");
    expect(rows(wrapper)).toHaveLength(4);
    expect((field(wrapper, "Search").element as HTMLInputElement).value).toBe("");
    wrapper.findComponent(CertificateFilters).vm.$emit("update:filter", noFilter());
    await flushPromises();

    await field(wrapper, "Status").setValue("expiring");
    expect(rows(wrapper)).toEqual(["far.example"]);
    await field(wrapper, "Status").setValue("all");
    await field(wrapper, "Renewal").setValue("auto");
    expect(rows(wrapper)).toHaveLength(3);
    await field(wrapper, "Sort by").setValue("name");
    expect(rows(wrapper)).toEqual(["example.com", "lost.example", "old.example"]);
    await wrapper.get("form[role=search]").trigger("submit");
    await wrapper.get("form[role=search] button").trigger("click");
    expect(rows(wrapper)).toHaveLength(4);
  });

  it("accepts destination model updates in the issue and copy wizards", async () => {
    install();
    const issueWrapper = await mountApp("test-token", "/certificates/new");
    const remoteDestination = {
      location: "remote",
      deploy_path: "",
      serve_app: false,
      remote_connection_id: 7,
      remote_deploy_path: "/etc/ssl/example",
    };
    issueWrapper.findComponent(DestinationFields).vm.$emit("update:modelValue", remoteDestination);
    await flushPromises();
    expect((field(issueWrapper, "Certificate type").element as HTMLSelectElement).value).toBe(
      "remote",
    );
    issueWrapper.unmount();

    install();
    const copyWrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    await buttonWithText(copyWrapper, "Change copy destination")?.trigger("click");
    copyWrapper.findComponent(DestinationFields).vm.$emit("update:modelValue", remoteDestination);
    await flushPromises();
    expect((field(copyWrapper, "Certificate type").element as HTMLSelectElement).value).toBe(
      "remote",
    );
    copyWrapper.unmount();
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

  it("browses an existing certificate and sets up automatic renewal", async () => {
    let browseCount = 0;
    const inspection = {
      name: "example.com",
      domains: ["example.com", "www.example.com"],
      issued_at: "2026-09-02T00:00:00Z",
      expires_at: "2026-12-01T00:00:00Z",
      issuer: "Let's Encrypt",
    };
    const { fetchMock, handlers } = install({
      "/api/providers": providers,
      "POST /api/certificates/inspect": inspection,
      "POST /api/certificates/issue": { status: "issued" },
    });
    handlers["GET /api/files/browse"] = () => {
      browseCount += 1;
      if (browseCount === 1) {
        return response({
          path: "/certificates",
          parent: "/",
          entries: [{ name: "live", path: "/certificates/live", is_directory: true }],
        });
      }
      if (browseCount === 2) {
        return response({
          path: "/certificates/live",
          parent: "/certificates",
          entries: [
            {
              name: "fullchain.pem",
              path: "/certificates/live/fullchain.pem",
              is_directory: false,
            },
          ],
        });
      }
      if (browseCount === 3) {
        return response({
          path: "/deploy",
          parent: "/",
          entries: [{ name: "sites", path: "/deploy/sites", is_directory: true }],
        });
      }
      return response({ path: "/deploy/sites", parent: "/deploy", entries: [] });
    };
    const wrapper = await mountApp("test-token", "/certificates/new");

    const importForm = wrapper.findAll("form")[1];
    await importForm
      .findAll("button")
      .find((button) => button.text() === "Browse")
      ?.trigger("click");
    await flushPromises();
    const folder = [
      ...document.body.querySelectorAll<HTMLButtonElement>('[role="dialog"] button'),
    ].find((button) => button.textContent?.trim() === "live");
    folder?.click();
    await flushPromises();
    const certificateFile = [
      ...document.body.querySelectorAll<HTMLButtonElement>('[role="dialog"] button'),
    ].find((button) => button.textContent?.trim() === "fullchain.pem");
    certificateFile?.click();
    await flushPromises();
    expect(field(wrapper, "Certificate file path").element).toHaveProperty(
      "value",
      "/certificates/live/fullchain.pem",
    );

    await field(wrapper, "Label").setValue("example.com");
    await buttonWithText(wrapper, "Set up automatic renewal")?.trigger("click");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/certificates/inspect")).toEqual({
      cert_path: "/certificates/live/fullchain.pem",
      location: "local",
      remote_connection_id: null,
    });
    expect(wrapper.text()).toContain("Your existing certificate and renewal setup stay untouched.");

    await buttonWithText(wrapper, "Browse")?.trigger("click");
    await flushPromises();
    const destinationFolder = [
      ...document.body.querySelectorAll<HTMLButtonElement>('[role="dialog"] button'),
    ].find((button) => button.textContent?.trim() === "sites");
    destinationFolder?.click();
    await flushPromises();
    expect(document.body.textContent).toContain("This folder has no available items.");
    const chooseFolder = [
      ...document.body.querySelectorAll<HTMLButtonElement>('[role="dialog"] button'),
    ].find((button) => button.textContent?.trim() === "Choose this folder");
    chooseFolder?.click();
    await flushPromises();

    await nextStep(wrapper);
    expect(field(wrapper, "Certificate name").element).toHaveProperty("value", "example.com");
    expect(field(wrapper, "Domains").element).toHaveProperty(
      "value",
      "example.com\nwww.example.com",
    );
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await nextStep(wrapper);

    expect(bodyOf(fetchMock, "/api/certificates/issue")).toMatchObject({
      name: "example.com",
      domains: ["example.com", "www.example.com"],
      deploy_path: "/deploy/sites",
      location: "local",
    });
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
    wrapper.unmount();
  });

  it("shows the common name of each certificate in the browse dialog", async () => {
    const details = {
      common_name: "files.example.com",
      domains: ["files.example.com", "www.example.com", "dav.example.com"],
      issued_at: "2020-09-02T00:00:00Z",
      expires_at: "2099-12-01T00:00:00Z",
      issuer: "Let's Encrypt",
    };
    const { fetchMock, handlers } = install({ "/api/providers": providers });
    handlers["GET /api/files/browse"] = () =>
      response({
        path: "/var/etc/acme-client/certs",
        parent: "/var/etc/acme-client",
        entries: [
          {
            name: "67b0e5556d0591.89396230",
            path: "/var/etc/acme-client/certs/67b0e5556d0591.89396230",
            is_directory: true,
            details,
          },
          {
            name: "old.pem",
            path: "/var/etc/acme-client/certs/old.pem",
            is_directory: false,
            details: {
              ...details,
              common_name: "old.example.com",
              domains: ["old.example.com"],
              expires_at: "2020-12-01T00:00:00Z",
            },
          },
          { name: "privkey.pem", path: "/x/privkey.pem", is_directory: false },
        ],
      });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await wrapper
      .findAll("form")[1]
      .findAll("button")
      .find((button) => button.text() === "Browse")
      ?.trigger("click");
    await flushPromises();

    const rows = [...document.body.querySelectorAll<HTMLButtonElement>('[role="dialog"] button')];
    const folder = rows.find((row) => row.textContent?.includes("67b0e5556d0591.89396230"));
    expect(folder?.textContent).toContain("CN");
    expect(folder?.textContent).toContain("files.example.com");
    expect(folder?.textContent).toContain("+2 more");
    expect(folder?.textContent).toContain("Expires");
    expect(folder?.textContent).toContain("Let's Encrypt");
    expect(folder?.querySelector("[title]")?.getAttribute("title")).toBe(
      "files.example.com, www.example.com, dav.example.com",
    );
    const expired = rows.find((row) => row.textContent?.includes("old.pem"));
    expect(expired?.textContent).toContain("old.example.com");
    expect(expired?.textContent).toContain("Expired");
    expect(expired?.textContent).not.toContain("more");
    const other = rows.find((row) => row.textContent?.includes("privkey.pem"));
    expect(other?.textContent?.trim()).toBe("privkey.pem");
    const request = fetchMock.mock.calls
      .map(([url]) => String(url))
      .find((url) => url.includes("browse"));
    expect(request).toContain("describe=true");
    wrapper.unmount();
  });

  it("keeps a failed browse on screen and tries it again", async () => {
    let attempts = 0;
    const { handlers } = install({ "/api/providers": providers });
    handlers["GET /api/files/browse"] = () => {
      attempts += 1;
      if (attempts === 1) {
        return response({ detail: "SSH connection to OPNsense timed out." }, 502);
      }
      return response({
        path: "/var/etc/acme-client",
        parent: "/var/etc",
        entries: [{ name: "certs", path: "/var/etc/acme-client/certs", is_directory: true }],
      });
    };
    const wrapper = await mountApp("test-token", "/certificates/new");
    await wrapper
      .findAll("form")[1]
      .findAll("button")
      .find((button) => button.text() === "Browse")
      ?.trigger("click");
    await flushPromises();

    const alert = document.body.querySelector('[role="dialog"] [role="alert"]');
    expect(alert?.textContent).toContain("SSH connection to OPNsense timed out.");
    const retry = [...document.body.querySelectorAll<HTMLButtonElement>("button")].find(
      (button) => button.textContent?.trim() === "Try again",
    );
    retry?.click();
    await flushPromises();

    expect(document.body.querySelector('[role="alert"]')).toBeNull();
    expect(document.body.textContent).toContain("certs");
    expect(attempts).toBe(2);
    wrapper.unmount();
  });

  it("inspects and cancels adoption from a trusted remote certificate", async () => {
    const trusted = { ...remoteConnection, host_key_fingerprint: "SHA256:trusted" };
    const { fetchMock } = install({
      "/api/providers": providers,
      "/api/remote-connections": [trusted],
      "POST /api/certificates/inspect": {
        name: "remote.example",
        domains: ["remote.example"],
        issued_at: "2026-09-02T00:00:00Z",
        expires_at: "2026-12-01T00:00:00Z",
        issuer: "Let's Encrypt",
      },
    });
    const wrapper = await mountApp("test-token", "/certificates/new");

    const importForm = wrapper.findAll("form")[1];
    await importForm.get('select[aria-label="Certificate type"]').setValue("remote");
    await importForm.get('select[aria-label="Remote connection"]').setValue("7");
    await importForm
      .get('input[aria-label="Certificate path on the remote machine"]')
      .setValue("/etc/letsencrypt/live/remote.example/fullchain.pem");
    await importForm
      .findAll("button")
      .find((button) => button.text() === "Set up automatic renewal")
      ?.trigger("click");
    await flushPromises();

    expect(bodyOf(fetchMock, "/api/certificates/inspect")).toEqual({
      cert_path: "/etc/letsencrypt/live/remote.example/fullchain.pem",
      location: "remote",
      remote_connection_id: 7,
    });
    const adoptionForm = wrapper.findAll("form")[0];
    expect(adoptionForm.get('select[aria-label="Certificate type"]').element).toHaveProperty(
      "value",
      "remote",
    );
    expect(adoptionForm.get('select[aria-label="Remote connection"]').element).toHaveProperty(
      "value",
      "7",
    );
    expect(
      adoptionForm.get('input[aria-label="Directory on the remote machine"]').element,
    ).toHaveProperty("value", "/etc/letsencrypt/live/remote.example");
    // The folder the certificate was chosen in carries over, and the wizard says what that means.
    expect(adoptionForm.text()).toContain("will replace the files in it");
    await buttonWithText(wrapper, "Cancel")?.trigger("click");
    expect(buttonWithText(wrapper, "Set up automatic renewal")).toBeDefined();
    wrapper.unmount();
  });

  it("reports missing certificate paths and inspection failures", async () => {
    install({
      "/api/providers": providers,
      "POST /api/certificates/inspect": response({ detail: "Certificate could not be read" }, 422),
    });
    const wrapper = await mountApp("test-token", "/certificates/new");

    await buttonWithText(wrapper, "Set up automatic renewal")?.trigger("click");
    expect(toast.error).toHaveBeenCalledWith("Choose the existing certificate file first.");
    await field(wrapper, "Certificate file path").setValue("/certificates/missing.pem");
    await buttonWithText(wrapper, "Set up automatic renewal")?.trigger("click");
    await flushPromises();
    expect(toast.error).toHaveBeenCalledWith("Certificate could not be read");
    expect(buttonWithText(wrapper, "Set up automatic renewal")).toBeDefined();
    wrapper.unmount();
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
      [`POST /api/certificates/${uuid(2)}/check`]: {},
      [`POST /api/certificates/${uuid(1)}/renew`]: {},
      [`DELETE /api/certificates/${uuid(2)}`]: {},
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
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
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
    const { fetchMock } = install({ [`POST /api/certificates/${uuid(2)}/check`]: {} });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(2)}`);
    const text = wrapper.text();
    expect(text).toContain("Remote: on another machine");
    expect(text).toContain("Web 1");
    expect(text).toContain("Certificate file (on the remote machine)");
    expect(text).toContain("Monitored only");
    expect(text).toContain("Not recorded for certificates that were added to be watched.");
    await buttonWithText(wrapper, "Check now")?.trigger("click");
    await flushPromises();
    expect(
      fetchMock.mock.calls.some(([url]) => String(url) === `/api/certificates/${uuid(2)}/check`),
    ).toBe(true);
  });

  const inspection = {
    name: "far.example",
    domains: ["far.example", "www.far.example"],
    issued_at: "2026-10-01T00:00:00Z",
    expires_at: "2026-12-20T00:00:00Z",
    issuer: "Let's Encrypt",
  };

  it("sets up renewal for a certificate that is only watched", async () => {
    const trusted = { ...remoteConnection, host_key_fingerprint: "SHA256:trusted" };
    const { fetchMock } = install({
      "/api/providers": providers,
      "/api/remote-connections": [trusted],
      "POST /api/certificates/inspect": inspection,
    });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(2)}`);
    expect(wrapper.find('a[href*="/certificates/new"]').exists()).toBe(true);
    expect(wrapper.text()).toContain("Set up automatic renewal");
    await wrapper.get('a[href*="adopt="]').trigger("click");
    await flushPromises();

    expect(bodyOf(fetchMock, "/api/certificates/inspect")).toEqual({
      cert_path: "/cert/example.pem",
      location: "remote",
      remote_connection_id: 7,
    });
    expect(wrapper.text()).toContain("far.example is only being watched now.");
    await buttonWithText(wrapper, "Cancel")?.trigger("click");
    await flushPromises();
    expect(wrapper.text()).not.toContain("is only being watched now");
    expect(wrapper.router.currentRoute.value.query.adopt).toBeUndefined();

    await go(wrapper, `/certificates/new?adopt=${uuid(2)}`);
    await flushPromises();
    await nextStep(wrapper);
    expect(field(wrapper, "Domains").element).toHaveProperty(
      "value",
      "far.example\nwww.far.example",
    );
    expect(field(wrapper, "Certificate name").element).toHaveProperty("value", "far.example");

    wrapper.unmount();
  });

  it("names the new certificate after its domain when the tracked label is not a valid name", async () => {
    install({
      "/api/providers": providers,
      "/api/certificates": [{ ...remote, name: "Web server" }],
      "POST /api/certificates/inspect": inspection,
    });
    const wrapper = await mountApp("test-token", `/certificates/new?adopt=${uuid(2)}`);
    await flushPromises();
    expect(wrapper.text()).toContain("Web server stays as it is.");
    expect(wrapper.text()).toContain("The new certificate is added as far.example");
    await nextStep(wrapper);
    expect(field(wrapper, "Certificate name").element).toHaveProperty("value", "far.example");
    wrapper.unmount();
  });

  it("says when the certificate to set up renewal for cannot be read", async () => {
    install({
      "/api/providers": providers,
      "POST /api/certificates/inspect": response({ detail: "Unreadable" }, 422),
    });
    const wrapper = await mountApp("test-token", `/certificates/new?adopt=${uuid(2)}`);
    await flushPromises();
    expect(toast.error).toHaveBeenCalledWith("Unreadable");
    expect(wrapper.text()).not.toContain("is only being watched now");
    wrapper.unmount();
  });

  it("shows a certificate that cannot be read and one that serves the app", async () => {
    install({
      "/api/certificates": [unreadable, { ...certificate, id: uuid(5), serves_app: true }],
    });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(4)}`);
    expect(wrapper.text()).toContain("could not be read, so its dates are unknown");
    expect(buttonWithText(wrapper, "Check now")).toBeUndefined();
    await go(wrapper, `/certificates/${uuid(5)}`);
    expect(wrapper.text()).toContain("Serving Let's Renew");
    await go(wrapper, `/certificates/${uuid(6)}`);
    expect(wrapper.text()).toContain("This certificate is not tracked, or it was removed.");
    await wrapper.get('a[href="/certificates"]:not([aria-current])').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
  });

  it("renews and stops tracking from the certificate page", async () => {
    const { handlers } = install({ [`POST /api/certificates/${uuid(1)}/renew`]: {} });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    await buttonWithText(wrapper, "Renew now")?.trigger("click");
    await flushPromises();
    expect(toast.success).toHaveBeenCalledWith("Renewal completed and files deployed.");

    await buttonWithText(wrapper, "Stop tracking")?.trigger("click");
    await flushPromises();
    await chooseInDialog("Cancel");
    expect(wrapper.router.currentRoute.value.path).toBe(`/certificates/${uuid(1)}`);

    handlers[`DELETE /api/certificates/${uuid(1)}`] = {};
    handlers["/api/certificates"] = [remote];
    await buttonWithText(wrapper, "Stop tracking")?.trigger("click");
    await flushPromises();
    await chooseInDialog("Stop tracking");
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
  });

  it("stays on the page when stopping fails", async () => {
    const { handlers } = install();
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    handlers[`DELETE /api/certificates/${uuid(1)}`] = {
      ok: false,
      status: 500,
      json: async () => ({}),
    };
    await buttonWithText(wrapper, "Stop tracking")?.trigger("click");
    await flushPromises();
    await chooseInDialog("Stop tracking");
    expect(wrapper.router.currentRoute.value.path).toBe(`/certificates/${uuid(1)}`);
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
    handlers[`PUT /api/certificates/${uuid(1)}/destination`] = response({ status: "copied" });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    await buttonWithText(wrapper, "Change copy destination")?.trigger("click");
    expect(wrapper.text()).toContain("Step 1 of 2: Destination");
    await field(wrapper, "Copy to directory").setValue("/copies/example");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Step 2 of 2: Review");
    await nextStep(wrapper);
    expect(bodyOf(fetchMock, `/api/certificates/${uuid(1)}/destination`)).toEqual({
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
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    await buttonWithText(wrapper, "Change copy destination")?.trigger("click");
    await field(wrapper, "Certificate type").setValue("remote");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Choose a remote connection and a directory on that machine.");
    await field(wrapper, "Remote connection").setValue("7");
    await field(wrapper, "Directory on the remote machine").setValue("/etc/ssl/example");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Web 1");
    await nextStep(wrapper);
    expect(bodyOf(fetchMock, `/api/certificates/${uuid(1)}/destination`)).toEqual({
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
    handlers[`PUT /api/certificates/${uuid(1)}/destination`] = response(
      { detail: "copy failed" },
      502,
    );
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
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
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
    expect(buttonWithText(wrapper, "Change copy destination")).toBeUndefined();
  });
});
