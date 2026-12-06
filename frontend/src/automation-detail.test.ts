import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it } from "vitest";
import type { LogEntry } from "@/lib/types";
import {
  bodyOf,
  buttonWithText,
  certificate,
  chooseInDialog,
  installFetch,
  mountApp,
  remoteConnection,
  renewalAutomation,
  response,
  uuid,
} from "./test-helpers";

const page = `/automations/${uuid(10)}`;
const entries: LogEntry[] = [
  {
    id: 2,
    certificate: "example.com",
    level: "error",
    message: "Certbot could not renew the certificate",
    detail: null,
    created_at: "2026-12-05T10:30:00Z",
  },
  {
    id: 1,
    certificate: "example.com",
    level: "info",
    message: "Copied the certificate to /deploy/example.com",
    detail: null,
    created_at: "2026-12-04T08:00:00Z",
  },
];

const paused = {
  ...renewalAutomation,
  enabled: false,
  certificate: { ...renewalAutomation.certificate, automation_enabled: false },
};

const called = (
  fetchMock: ReturnType<typeof installFetch>["fetchMock"],
  path: string,
  method: string,
) => fetchMock.mock.calls.some((call) => String(call[0]) === path && call[1]?.method === method);

describe("Automation page", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  it("shows the schedule, copy destination, hooks and latest events of one automation", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate],
      "/api/automations": [renewalAutomation],
      "/api/providers": [{ id: 1, name: "IONOS", enabled: true, has_credentials: true }],
      "/api/logs": { logs: entries, has_more: false },
    });
    const wrapper = await mountApp("test-token", page);

    expect(wrapper.get("h1").text()).toBe("example.com");
    expect(wrapper.find('a[aria-current="page"]').text()).toContain("Automations");
    expect(wrapper.get("nav[aria-label='breadcrumb']").text()).toContain("Automations");
    const text = wrapper.text();
    expect(text).toContain("Active");
    expect(text).toContain("14 days or fewer are left");
    expect(text).toContain("IONOS");
    expect(text).toContain("Local: on this machine");
    expect(text).toContain("/deploy");
    expect(text).toContain("No hooks yet.");
    const events = wrapper.findAll('ol[aria-label="Recent events"] > li');
    expect(events).toHaveLength(2);
    expect(events[0].text()).toContain("Certbot could not renew the certificate");
    const query = fetchMock.mock.calls
      .map(([url]) => String(url))
      .find((url) => url.startsWith("/api/logs"));
    expect(new URL(query ?? "", "http://localhost").searchParams.get("limit")).toBe("5");
    expect(new URL(query ?? "", "http://localhost").searchParams.get("certificate")).toBe(
      "example.com",
    );
    expect(wrapper.get('a[href="/logs?certificate=example.com"]').text()).toContain("All logs");
    expect(wrapper.get(`a[href="/certificates/${uuid(1)}"]`).text()).toContain("Open certificate");
    wrapper.unmount();
  });

  it("pauses and resumes the automation, and renews the certificate on demand", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate],
      "/api/automations": [renewalAutomation],
      [`POST /api/certificates/${uuid(1)}/renew`]: {},
    });
    const wrapper = await mountApp("test-token", page);

    await buttonWithText(wrapper, "Pause automation")?.trigger("click");
    await flushPromises();
    expect(bodyOf(fetchMock, `/api/automations/${uuid(10)}`)).toEqual({ enabled: false });

    await buttonWithText(wrapper, "Renew now")?.trigger("click");
    await flushPromises();
    expect(called(fetchMock, `/api/certificates/${uuid(1)}/renew`, "POST")).toBe(true);
    wrapper.unmount();
  });

  it("explains a paused automation and offers to resume it", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [{ ...certificate, automation_enabled: false }],
      "/api/automations": [paused],
    });
    const wrapper = await mountApp("test-token", page);

    expect(wrapper.text()).toContain("Paused: no renewal is scheduled");
    expect(wrapper.text()).not.toContain("days or fewer are left");
    await buttonWithText(wrapper, "Resume automation")?.trigger("click");
    await flushPromises();
    expect(bodyOf(fetchMock, `/api/automations/${uuid(10)}`)).toEqual({ enabled: true });
    wrapper.unmount();
  });

  it("removes the automation after a confirmation and returns to the list", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate],
      "/api/automations": [renewalAutomation],
    });
    const wrapper = await mountApp("test-token", page);

    await buttonWithText(wrapper, "Remove automation")?.trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("Remove automation for example.com?");
    await chooseInDialog("Remove automation");

    expect(called(fetchMock, `/api/automations/${uuid(10)}`, "DELETE")).toBe(true);
    expect(called(fetchMock, `/api/certificates/${uuid(1)}`, "DELETE")).toBe(false);
    expect(wrapper.router.currentRoute.value.path).toBe("/automations");
    wrapper.unmount();
  });

  it("stays on the page when the automation could not be removed", async () => {
    installFetch({
      "/api/certificates": [certificate],
      "/api/automations": [renewalAutomation],
      [`DELETE /api/automations/${uuid(10)}`]: response({ detail: "Nope" }, 500),
    });
    const wrapper = await mountApp("test-token", page);

    await buttonWithText(wrapper, "Remove automation")?.trigger("click");
    await flushPromises();
    await chooseInDialog("Remove automation");

    expect(wrapper.router.currentRoute.value.path).toBe(page);
    wrapper.unmount();
  });

  it("changes the copy destination from the page and can be cancelled", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate],
      "/api/automations": [renewalAutomation],
      [`PUT /api/certificates/${uuid(1)}/destination`]: {},
    });
    const wrapper = await mountApp("test-token", page);

    const change = () => buttonWithText(wrapper, "Change copy destination");
    expect(wrapper.text()).not.toContain("Saving copies the current certificate");
    await change()?.trigger("click");
    expect(wrapper.text()).toContain("Saving copies the current certificate");
    expect(change()?.attributes("disabled")).toBeDefined();
    await buttonWithText(wrapper, "Cancel")?.trigger("click");
    expect(wrapper.text()).not.toContain("Saving copies the current certificate");
    expect(called(fetchMock, `/api/certificates/${uuid(1)}/destination`, "PUT")).toBe(false);

    await change()?.trigger("click");
    await wrapper.findAll("form")[0].trigger("submit");
    await flushPromises();
    await wrapper.findAll("form")[0].trigger("submit");
    await flushPromises();
    expect(called(fetchMock, `/api/certificates/${uuid(1)}/destination`, "PUT")).toBe(true);
    expect(wrapper.text()).not.toContain("Saving copies the current certificate");
    wrapper.unmount();
  });

  it("names the remote machine a copy goes to, and the one serving Let's Renew has a fixed destination", async () => {
    const remote = {
      ...renewalAutomation.certificate,
      location: "remote",
      remote_connection_id: 7,
      remote_connection_name: "Web 1",
      remote_deploy_path: "/etc/ssl/example",
    };
    installFetch({
      "/api/certificates": [remote],
      "/api/automations": [{ ...renewalAutomation, certificate: remote }],
      "/api/remote-connections": [remoteConnection],
    });
    const remoteWrapper = await mountApp("test-token", page);
    expect(remoteWrapper.text()).toContain("Remote: on another machine");
    expect(remoteWrapper.text()).toContain("Web 1");
    expect(remoteWrapper.text()).toContain("/etc/ssl/example");
    remoteWrapper.unmount();

    const serving = { ...renewalAutomation.certificate, serves_app: true };
    installFetch({
      "/api/certificates": [serving],
      "/api/automations": [{ ...renewalAutomation, certificate: serving }],
    });
    const servingWrapper = await mountApp("test-token", page);
    expect(servingWrapper.text()).toContain("its destination is fixed");
    expect(buttonWithText(servingWrapper, "Change copy destination")).toBeUndefined();
    servingWrapper.unmount();
  });

  it("shows when there is nothing to report and when the events cannot be loaded", async () => {
    installFetch({
      "/api/certificates": [{ ...certificate, days_left: 1 }],
      "/api/automations": [
        {
          ...renewalAutomation,
          certificate: { ...renewalAutomation.certificate, days_left: 1, issuer: null },
        },
      ],
    });
    const quiet = await mountApp("test-token", page);
    expect(quiet.text()).toContain("Nothing has happened yet.");
    expect(quiet.text()).toContain("1 day");
    quiet.unmount();

    let failing = true;
    installFetch({
      "/api/certificates": [{ ...certificate, days_left: null }],
      "/api/automations": [
        {
          ...renewalAutomation,
          certificate: { ...renewalAutomation.certificate, days_left: null },
        },
      ],
      "/api/logs": () =>
        response(
          failing ? { detail: "Logs are away" } : { logs: entries, has_more: false },
          failing ? 500 : 200,
        ),
    });
    const broken = await mountApp("test-token", page);
    expect(broken.text()).toContain("The activity could not be loaded: Logs are away");
    failing = false;
    await buttonWithText(broken, "Try again")?.trigger("click");
    await flushPromises();
    expect(broken.findAll('ol[aria-label="Recent events"] > li')).toHaveLength(2);
    broken.unmount();
  });

  it("says so when the automation does not exist, or was removed", async () => {
    installFetch({
      "/api/certificates": [certificate],
      "/api/automations": [renewalAutomation],
    });
    const wrapper = await mountApp("test-token", `/automations/${uuid(99)}`);

    expect(wrapper.text()).toContain("This automation doesn't exist or was removed.");
    await wrapper.get('a[href="/automations"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/automations");
    wrapper.unmount();
  });

  it("opens from the Manage link on the Automations list", async () => {
    installFetch({
      "/api/certificates": [certificate],
      "/api/automations": [renewalAutomation],
    });
    const wrapper = await mountApp("test-token", "/automations");

    await wrapper.get('a[aria-label="Manage automation for example.com"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe(page);
    expect(wrapper.get("h1").text()).toBe("example.com");
    wrapper.unmount();
  });
});
