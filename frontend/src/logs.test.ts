import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it } from "vitest";
import type { LogEntry } from "@/lib/types";
import { certificate, installFetch, mountApp, response, type Wrapper, uuid } from "./test-helpers";

const entries: LogEntry[] = [
  {
    id: 3,
    certificate: "example.com",
    level: "error",
    message: "Certbot could not renew the certificate",
    detail: "Challenge failed for example.com",
    created_at: "2026-12-05T10:30:00Z",
  },
  {
    id: 2,
    certificate: "old.example",
    level: "warning",
    message: "Could not read the certificate on its remote machine",
    detail: null,
    created_at: "2026-12-05T09:00:00Z",
  },
  {
    id: 1,
    certificate: "example.com",
    level: "info",
    message: "Certbot issued the certificate",
    detail: null,
    created_at: "2026-12-04T08:00:00Z",
  },
];

const requested = (fetchMock: ReturnType<typeof installFetch>["fetchMock"]) =>
  fetchMock.mock.calls
    .map(([url]) => String(url))
    .filter((url) => url.startsWith("/api/logs"))
    .map((url) => new URL(url, "http://localhost").searchParams);

const select = (wrapper: Wrapper, label: string) => wrapper.get(`select[aria-label="${label}"]`);

describe("Logs page", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  it("lists what happened, newest first, with details and a link to each tracked certificate", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate],
      "/api/logs": { logs: entries, has_more: false },
    });
    const wrapper = await mountApp("test-token", "/logs");

    expect(wrapper.find('a[aria-current="page"]').text()).toContain("Logs");
    const items = wrapper.findAll('ol[aria-label="Log events"] > li');
    expect(items).toHaveLength(3);
    expect(items[0].text()).toContain("Error");
    expect(items[0].text()).toContain("Certbot could not renew the certificate");
    expect(items[0].get("p.font-mono").text()).toBe("Challenge failed for example.com");
    expect(items[0].get("a").attributes("href")).toBe(`/certificates/${uuid(1)}`);
    expect(items[1].text()).toContain("Warning");
    expect(items[1].find("a").exists()).toBe(false);
    expect(items[1].find("p.font-mono").exists()).toBe(false);
    expect(items[2].text()).toContain("Info");
    expect(items[0].get("time").attributes("datetime")).toBe("2026-12-05T10:30:00Z");
    expect(wrapper.text()).not.toContain("Show older events");
    expect(requested(fetchMock)[0].get("limit")).toBe("50");
  });

  it("filters by certificate and level, and keeps the filters in the address", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate],
      "/api/logs": { logs: entries, has_more: false },
    });
    const wrapper = await mountApp("test-token", "/logs");

    await select(wrapper, "Certificate").setValue("example.com");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.query).toEqual({ certificate: "example.com" });
    expect(requested(fetchMock).at(-1)?.get("certificate")).toBe("example.com");

    await select(wrapper, "Level").setValue("error");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.query).toEqual({
      certificate: "example.com",
      level: "error",
    });
    expect(requested(fetchMock).at(-1)?.get("level")).toBe("error");

    await select(wrapper, "Certificate").setValue("");
    await flushPromises();
    expect(wrapper.router.currentRoute.value.query).toEqual({ level: "error" });
    expect(requested(fetchMock).at(-1)?.has("certificate")).toBe(false);
  });

  it("starts with the filters from the address, even for a certificate that is gone", async () => {
    const { fetchMock } = installFetch({
      "/api/certificates": [certificate],
      "/api/logs": { logs: [], has_more: false },
    });
    const wrapper = await mountApp("test-token", "/logs?certificate=gone.example&level=warning");

    const first = requested(fetchMock)[0];
    expect(first.get("certificate")).toBe("gone.example");
    expect(first.get("level")).toBe("warning");
    expect((select(wrapper, "Certificate").element as HTMLSelectElement).value).toBe(
      "gone.example",
    );
    expect(wrapper.text()).toContain("Nothing matches these filters.");
  });

  it("ignores a level that does not exist", async () => {
    const { fetchMock } = installFetch({ "/api/logs": { logs: [], has_more: false } });
    await mountApp("test-token", "/logs?level=debug&certificate=%20");

    expect(requested(fetchMock)[0].has("level")).toBe(false);
  });

  it("says so when nothing has happened yet", async () => {
    installFetch({ "/api/logs": { logs: [], has_more: false } });
    const wrapper = await mountApp("test-token", "/logs");

    expect(wrapper.text()).toContain("Nothing has happened yet.");
  });

  it("loads older events after the last one shown", async () => {
    let page = 0;
    const { fetchMock } = installFetch({
      "/api/logs": () =>
        response(
          page++ === 0
            ? { logs: entries.slice(0, 2), has_more: true }
            : { logs: entries.slice(2), has_more: false },
        ),
    });
    const wrapper = await mountApp("test-token", "/logs");
    expect(wrapper.findAll("ol > li")).toHaveLength(2);

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "Show older events")
      ?.trigger("click");
    await flushPromises();

    expect(wrapper.findAll("ol > li")).toHaveLength(3);
    expect(requested(fetchMock).at(-1)?.get("before")).toBe("2");
    expect(wrapper.text()).not.toContain("Show older events");
  });

  it("reloads on request", async () => {
    const { fetchMock } = installFetch({ "/api/logs": { logs: entries, has_more: false } });
    const wrapper = await mountApp("test-token", "/logs");

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "Refresh")
      ?.trigger("click");
    await flushPromises();

    expect(requested(fetchMock)).toHaveLength(2);
  });

  it("shows an error and lets the person try again", async () => {
    let failing = true;
    installFetch({
      "/api/logs": () =>
        failing
          ? response({ detail: "The database is busy" }, 500)
          : response({ logs: entries, has_more: false }),
    });
    const wrapper = await mountApp("test-token", "/logs");
    expect(wrapper.text()).toContain("The logs could not be loaded: The database is busy");

    failing = false;
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "Try again")
      ?.trigger("click");
    await flushPromises();

    expect(wrapper.text()).not.toContain("could not be loaded");
    expect(wrapper.findAll("ol > li")).toHaveLength(3);
  });

  it("drops a slow answer for filters that are no longer chosen", async () => {
    const waiting: (() => void)[] = [];
    installFetch({
      "/api/logs": () =>
        new Promise((resolve) => {
          const slow = waiting.length === 0;
          waiting.push(() =>
            resolve(
              response({ logs: slow ? entries.slice(0, 1) : entries.slice(2), has_more: false }),
            ),
          );
          if (!slow) waiting[1]();
        }),
    });
    const wrapper = await mountApp("test-token", "/logs");
    await select(wrapper, "Level").setValue("info");
    await flushPromises();
    expect(wrapper.text()).toContain("Certbot issued the certificate");

    waiting[0]();
    await flushPromises();

    expect(wrapper.text()).toContain("Certbot issued the certificate");
    expect(wrapper.text()).not.toContain("Certbot could not renew");
  });

  it("is linked from a certificate page, filtered to that certificate", async () => {
    installFetch({ "/api/certificates": [certificate] });
    const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);

    const link = wrapper.findAll("a").find((item) => item.text() === "View logs");
    expect(link?.attributes("href")).toBe("/logs?certificate=example.com");
  });
});
