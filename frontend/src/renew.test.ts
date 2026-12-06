import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  buttonWithText,
  certificate,
  bodyOf,
  field,
  installFetch,
  mountApp,
  nextStep,
  response,
  type Wrapper,
  providers,
  uuid,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const second = { ...certificate, id: uuid(2), name: "shop.example", domains: ["shop.example"] };
const remote = {
  ...certificate,
  id: uuid(3),
  name: "far.example",
  managed: false,
  location: "remote",
};

const renewed = (number: number, name: string) => ({
  id: uuid(number),
  name,
  status: "renewed",
  detail: "",
});

async function tick(wrapper: Wrapper, number: number) {
  await wrapper.get(`#renew-${uuid(number)}`).trigger("click");
  await flushPromises();
}

describe("Renewing several certificates", () => {
  beforeEach(() => {
    vi.mocked(toast.success).mockClear();
    vi.mocked(toast.error).mockClear();
  });

  it("explains an empty list and links to issuing a certificate", async () => {
    installFetch({ "/api/certificates": [remote] });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    expect(wrapper.text()).toContain("No managed certificates yet");
    await wrapper.get('a[href="/certificates/new"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates/new");
    wrapper.unmount();
  });

  it("lists only managed certificates and blocks a run with none ticked", async () => {
    installFetch({ "/api/certificates": [certificate, second, remote] });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    expect(wrapper.find(`#renew-${uuid(3)}`).exists()).toBe(false);
    await nextStep(wrapper);
    expect(wrapper.get('[role="alert"]').text()).toBe("Choose at least one certificate to renew.");
    wrapper.unmount();
  });

  it("asks for an enabled provider before the review", async () => {
    installFetch({ "/api/certificates": [certificate] });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    await tick(wrapper, 1);
    await nextStep(wrapper);
    await nextStep(wrapper);
    expect(wrapper.get('[role="alert"]').text()).toBe(
      "Choose an enabled DNS provider to verify the certificates.",
    );
    wrapper.unmount();
  });

  it("offers only enabled providers", async () => {
    installFetch({
      "/api/certificates": [certificate],
      "/api/providers": [providers[0], { ...providers[1], enabled: false }],
    });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    await tick(wrapper, 1);
    await nextStep(wrapper);
    const options = wrapper.findAll("#renew-provider option").map((option) => option.text());
    expect(options).toEqual(["Select provider", "IONOS"]);
    wrapper.unmount();
  });

  it("renews the ticked certificates and lists each outcome", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate, second],
      "/api/providers": providers,
      "POST /api/certificates/renew-many": response({
        results: [
          renewed(1, "example.com"),
          { id: uuid(2), status: "failed", detail: "DNS timed out" },
        ],
      }),
    });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    await tick(wrapper, 1);
    await tick(wrapper, 2);
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("example.com, shop.example");

    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(bodyOf(fetchMock, "/api/certificates/renew-many")).toEqual({
      certificate_ids: [uuid(1), uuid(2)],
      provider_id: 1,
    });
    expect(wrapper.get('[aria-label="Renewal results"]').text()).toContain("Renewed");
    expect(wrapper.get('[aria-label="Renewal results"]').text()).toContain("Failed: DNS timed out");
    expect(toast.error).toHaveBeenCalledWith("1 of 2 certificates could not be renewed.");
    wrapper.unmount();
  });

  it("reports success with a toast when every certificate renews", async () => {
    installFetch({
      "/api/certificates": [certificate],
      "/api/providers": providers,
      "POST /api/certificates/renew-many": response({ results: [renewed(1, "example.com")] }),
    });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    await tick(wrapper, 1);
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(toast.success).toHaveBeenCalledWith("1 certificates renewed and deployed.");
    wrapper.unmount();
  });

  it("stays on the review and shows the error when the request is refused", async () => {
    installFetch({
      "/api/certificates": [certificate],
      "/api/providers": providers,
      "POST /api/certificates/renew-many": response(
        { detail: "Set the account email first." },
        422,
      ),
    });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    await tick(wrapper, 1);
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find('[aria-label="Renewal results"]').exists()).toBe(false);
    expect(toast.error).toHaveBeenCalled();
    wrapper.unmount();
  });

  it("unticking a certificate removes it from the run", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate, second],
      "/api/providers": providers,
      "POST /api/certificates/renew-many": response({ results: [renewed(2, "shop.example")] }),
    });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    await tick(wrapper, 1);
    await tick(wrapper, 2);
    await tick(wrapper, 1);
    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(bodyOf(fetchMock, "/api/certificates/renew-many").certificate_ids).toEqual([uuid(2)]);
    wrapper.unmount();
  });

  it("goes back a step and starts again after a run", async () => {
    installFetch({
      "/api/certificates": [certificate],
      "/api/providers": providers,
      "POST /api/certificates/renew-many": response({ results: [renewed(1, "example.com")] }),
    });
    const wrapper = await mountApp("test-token", "/certificates/renew");

    await tick(wrapper, 1);
    await nextStep(wrapper);
    expect(wrapper.text()).toContain("Step 2 of 3: Verification");
    await buttonWithText(wrapper, "Back")?.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Step 1 of 3: Certificates");

    await nextStep(wrapper);
    await field(wrapper, "DNS provider").setValue("1");
    await nextStep(wrapper);
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    await buttonWithText(wrapper, "Renew more")?.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Step 1 of 3: Certificates");
    expect(wrapper.find('[aria-label="Renewal results"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it("is reached from the certificates list", async () => {
    installFetch({ "/api/certificates": [certificate], "/api/providers": providers });
    const wrapper = await mountApp("test-token", "/certificates");

    await wrapper.get('a[href="/certificates/renew"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/certificates/renew");
    expect(wrapper.text()).toContain("Renew several certificates at once.");
    wrapper.unmount();
  });
});
