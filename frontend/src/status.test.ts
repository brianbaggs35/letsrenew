import { beforeEach, describe, expect, it } from "vitest";
import { installFetch, mountApp } from "./test-helpers";

type StatusComponent = {
  name: string;
  status: "operational" | "degraded" | "down" | "unavailable";
  version: string | null;
  detail: string;
};

const statusReport: {
  overall_status: "operational" | "degraded";
  checked_at: string;
  components: StatusComponent[];
} = {
  overall_status: "operational" as const,
  checked_at: "2026-12-04T10:00:00Z",
  components: [
    {
      name: "LetsRenew",
      status: "operational" as const,
      version: "1.0.7",
      detail: "The application is responding.",
    },
    {
      name: "PostgreSQL",
      status: "operational" as const,
      version: "18.0",
      detail: "Database connection is healthy.",
    },
    {
      name: "nginx",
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
