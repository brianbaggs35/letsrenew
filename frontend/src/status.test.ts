import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it } from "vitest";
import type { StatusDetail, StatusReport } from "@/lib/types";
import { buttonWithText, installFetch, mountApp, response } from "./test-helpers";

const statusReport: StatusReport = {
  overall_status: "operational" as const,
  checked_at: "2026-12-04T10:00:00Z",
  components: [
    {
      name: "LetsRenew",
      slug: "letsrenew",
      status: "operational" as const,
      version: "1.0.9",
      detail: "The application is responding.",
    },
    {
      name: "PostgreSQL",
      slug: "postgresql",
      status: "operational" as const,
      version: "18.0",
      detail: "Database connection is healthy.",
    },
    {
      name: "nginx",
      slug: "nginx",
      status: "operational" as const,
      version: "nginx/1.29.0",
      detail: "The web server process is running.",
    },
  ],
};

describe("Status page", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  it("shows service health, versions, and a refresh action in the navigation", async () => {
    const { fetchMock } = installFetch({ "/api/status": statusReport });
    const wrapper = await mountApp("test-token", "/status");

    expect(wrapper.text()).toContain("All systems operational");
    expect(wrapper.text()).toContain("PostgreSQL");
    expect(wrapper.text()).toContain("18.0");
    expect(wrapper.text()).toContain("nginx/1.29.0");
    expect(wrapper.find('a[aria-current="page"]').text()).toContain("Status");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/status",
      expect.objectContaining({
        headers: expect.objectContaining({ Authorization: "Bearer test-token" }),
      }),
    );

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "Refresh")
      ?.trigger("click");
    expect(fetchMock.mock.calls.filter(([url]) => url === "/api/status")).toHaveLength(2);
  });

  it("reports unavailable dependencies and shows API errors", async () => {
    installFetch({
      "/api/status": {
        ...statusReport,
        overall_status: "degraded",
        components: statusReport.components
          .map((component) =>
            component.name === "PostgreSQL"
              ? {
                  ...component,
                  status: "down" as const,
                  version: null,
                  detail: "Unable to connect to the database.",
                }
              : component,
          )
          .concat({
            name: "Certbot",
            slug: "certbot",
            status: "unavailable",
            version: null,
            detail: "Certbot is not installed.",
          }),
      },
    });
    const wrapper = await mountApp("test-token", "/status");
    expect(wrapper.text()).toContain("Degraded");
    expect(wrapper.text()).toContain("unavailable");
    expect(wrapper.text()).toContain("Unavailable");

    installFetch({ "/api/status": new Error("Status check failed") });
    const failed = await mountApp("test-token", "/status");
    expect(failed.get('[role="alert"]').text()).toBe("Status check failed");
  });
});

const postgresql: StatusDetail = {
  ...statusReport.components[1],
  about: "The database that stores certificates, renewal automations and logs.",
  checked_at: "2026-12-04T10:05:00Z",
  facts: [
    { label: "Database", value: "letsrenew" },
    { label: "Size", value: "9 MB" },
    { label: "Process ID", value: null },
  ],
};
const nginx: StatusDetail = {
  ...statusReport.components[2],
  about: "The web server in front of Let's Renew.",
  checked_at: "2026-12-04T10:06:00Z",
  facts: [{ label: "Server name", value: "renew.example.com" }],
};

describe("Status component page", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  it("puts a space after Version: and opens a component's own page from its card", async () => {
    const { fetchMock } = installFetch({
      "/api/status": statusReport,
      "/api/status/postgresql": postgresql,
    });
    const wrapper = await mountApp("test-token", "/status");

    expect(wrapper.text()).toContain("Version: 18.0");
    expect(wrapper.text()).not.toContain("Version:18.0");
    expect(wrapper.get('a[aria-label="Details for nginx"]').attributes("href")).toBe(
      "/status/nginx",
    );
    await wrapper.get('a[aria-label="Details for PostgreSQL"]').trigger("click");
    await flushPromises();

    expect(wrapper.router.currentRoute.value.path).toBe("/status/postgresql");
    expect(wrapper.find('a[aria-current="page"]').text()).toContain("Status");
    expect(wrapper.get("h1").text()).toBe("PostgreSQL");
    expect(fetchMock).toHaveBeenCalledWith("/api/status/postgresql", expect.anything());
    wrapper.unmount();
  });

  it("explains the component, its health and the facts about it", async () => {
    installFetch({ "/api/status/postgresql": postgresql });
    const wrapper = await mountApp("test-token", "/status/postgresql");

    const text = wrapper.text();
    expect(text).toContain("The database that stores certificates");
    expect(text).toContain("Database connection is healthy.");
    expect(text).toContain("18.0");
    expect(text).toContain("letsrenew");
    expect(text).toContain("9 MB");
    expect(wrapper.get("nav[aria-label='breadcrumb'] a").attributes("href")).toBe("/status");
    expect(wrapper.findAll("dt").map((term) => term.text())).toContain("Size");
    // A fact with no value shows a dash, like every other detail page.
    expect(wrapper.findAll("dd").at(-1)?.text()).toBe("—");
    wrapper.unmount();
  });

  it("checks the component again on request", async () => {
    const { fetchMock } = installFetch({ "/api/status/postgresql": postgresql });
    const wrapper = await mountApp("test-token", "/status/postgresql");

    await buttonWithText(wrapper, "Check again")?.trigger("click");
    await flushPromises();

    expect(fetchMock.mock.calls.filter(([url]) => url === "/api/status/postgresql")).toHaveLength(
      2,
    );
    wrapper.unmount();
  });

  it("shows the component that was asked for after moving to another one", async () => {
    let answerFirst: (value: unknown) => void = () => undefined;
    const slow = new Promise((resolve) => (answerFirst = resolve));
    installFetch({
      "/api/status/postgresql": () => slow,
      "/api/status/nginx": response(nginx),
    });
    const wrapper = await mountApp("test-token", "/status/postgresql");
    await wrapper.router.push("/status/nginx");
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("nginx");

    answerFirst(response(postgresql));
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("nginx");
    wrapper.unmount();
  });

  it("says so when there is no such component", async () => {
    installFetch({
      "/api/status/redis": response({ detail: "Status component not found" }, 404),
    });
    const wrapper = await mountApp("test-token", "/status/redis");

    expect(wrapper.text()).toContain("This component doesn't exist.");
    await wrapper.get('a[href="/status"]').trigger("click");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.path).toBe("/status");
    wrapper.unmount();
  });

  it("shows other failures and tries again", async () => {
    let failing = true;
    installFetch({
      "/api/status/postgresql": () =>
        failing ? response({ detail: "The status is away" }, 500) : response(postgresql),
    });
    const wrapper = await mountApp("test-token", "/status/postgresql");

    expect(wrapper.text()).toContain("The status could not be loaded: The status is away");
    failing = false;
    await buttonWithText(wrapper, "Try again")?.trigger("click");
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("PostgreSQL");
    wrapper.unmount();
  });
});
