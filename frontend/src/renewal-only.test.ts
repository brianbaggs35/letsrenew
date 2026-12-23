import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { toast } from "vue-sonner";
import {
  bodyOf,
  buttonWithText,
  certificate,
  field,
  installFetch,
  mountApp,
  nextStep,
  providers,
  remoteConnection,
  renewalAutomation,
  uuid,
  type Wrapper,
} from "./test-helpers";

vi.mock("vue-sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
  Toaster: { template: "<div />" },
}));

const watched = {
  ...certificate,
  id: uuid(2),
  name: "nas.example",
  managed: false,
  domains: [],
};
const inspection = {
  name: "nas.example",
  domains: ["nas.example"],
  issued_at: "2026-09-02T00:00:00Z",
  expires_at: new Date(Date.now() + 50 * 86_400_000 + 3_600_000).toISOString(),
  issuer: "Let's Encrypt",
};
const pending = {
  ...certificate,
  id: uuid(3),
  name: "waiting.example",
  pending_issue: true,
  source_connection_id: 7,
  cert_path: "/etc/ssl/waiting/fullchain.pem",
};

/** Goes through the wizard to its last step, choosing the provider on the way. */
async function toReview(wrapper: Wrapper) {
  await nextStep(wrapper);
  await nextStep(wrapper);
  await field(wrapper, "DNS provider").setValue("1");
  await nextStep(wrapper);
}

describe("Set up automatic renewal only", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  function install(overrides: Record<string, unknown> = {}) {
    return installFetch({
      "/api/providers": providers,
      "/api/certificates": [watched],
      "POST /api/certificates/inspect": inspection,
      [`POST /api/certificates/${uuid(2)}/renewal-only`]: renewalAutomation,
      ...overrides,
    });
  }

  it("is offered next to issuing and keeps the existing certificate", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", `/certificates/new?adopt=${uuid(2)}`);
    await flushPromises();
    await toReview(wrapper);
    expect(wrapper.text()).toContain("keeps your existing certificate (50 days left)");
    expect(wrapper.text()).toContain("14 days or fewer are left");
    expect(buttonWithText(wrapper, "Issue and set up renewal")).toBeDefined();

    await buttonWithText(wrapper, "Set up automatic renewal only")?.trigger("click");
    await flushPromises();

    expect(bodyOf(fetchMock, `/api/certificates/${uuid(2)}/renewal-only`)).toMatchObject({
      name: "nas.example",
      domains: ["nas.example"],
      provider_id: 1,
    });
    expect(fetchMock.mock.calls.map((call) => String(call[0]))).not.toContain(
      "/api/certificates/issue",
    );
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates");
    wrapper.unmount();
  });

  it("stays in the wizard and says why when it is refused", async () => {
    install({
      [`POST /api/certificates/${uuid(2)}/renewal-only`]: new Error("Already renewed"),
    });
    const wrapper = await mountApp("test-token", `/certificates/new?adopt=${uuid(2)}`);
    await flushPromises();
    await toReview(wrapper);

    await buttonWithText(wrapper, "Set up automatic renewal only")?.trigger("click");
    await flushPromises();

    expect(toast.error).toHaveBeenCalledWith("Already renewed");
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates/new");
    wrapper.unmount();
  });

  it("is not offered for a certificate that doesn't exist yet", async () => {
    install();
    const wrapper = await mountApp("test-token", "/automations/new");
    await nextStep(wrapper);
    await field(wrapper, "Certificate name").setValue("new.example");
    await field(wrapper, "Domains").setValue("new.example");
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    expect(wrapper.text()).not.toContain("Set up automatic renewal only");
    wrapper.unmount();
  });

  it("says on the certificate's page that nothing has been issued yet", async () => {
    install({
      "/api/certificates": [pending],
      "/api/remote-connections": [{ ...remoteConnection, name: "NAS" }],
    });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(3)}`);

    expect(wrapper.text()).toContain("has not issued this certificate yet");
    expect(wrapper.text()).toContain("Existing files are on");
    expect(wrapper.text()).toContain("NAS");
    expect(wrapper.text()).toContain("the existing certificate is in use until then");
    expect(buttonWithText(wrapper, "Issue now")).toBeDefined();
    await buttonWithText(wrapper, "Change copy destination")?.trigger("click");
    expect(wrapper.text()).toContain("so nothing is copied now");
    await nextStep(wrapper);
    expect(buttonWithText(wrapper, "Save destination")).toBeDefined();
    wrapper.unmount();
  });

  it("says the destination is only saved when nothing was issued yet", async () => {
    install({
      "/api/certificates": [pending],
      [`PUT /api/certificates/${uuid(3)}/destination`]: { status: "saved" },
    });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(3)}`);
    await buttonWithText(wrapper, "Change copy destination")?.trigger("click");
    await nextStep(wrapper);
    await nextStep(wrapper);

    expect(toast.success).toHaveBeenCalledWith(
      "Copy destination saved. The certificate is copied there once it is issued.",
    );
    wrapper.unmount();
  });

  it("offers Issue now on the automation's page", async () => {
    install({
      "/api/automations": [{ ...renewalAutomation, certificate: pending }],
    });
    const wrapper = await mountApp("test-token", `/automations/${renewalAutomation.id}`);
    expect(buttonWithText(wrapper, "Issue now")).toBeDefined();
    wrapper.unmount();
  });
});
