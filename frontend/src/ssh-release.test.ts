import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it } from "vitest";
import {
  buttonWithText,
  certificate,
  dialog,
  fillDialogField,
  installFetch,
  mountApp,
  providers,
  remoteConnection,
  type Wrapper,
} from "./test-helpers";

// The server keeps a machine's SSH connection while it is browsed; closing the window must say so.
const trusted = { ...remoteConnection, host_key_fingerprint: "SHA256:abc" };
const listing = { path: "/etc", parent: "/", entries: [] };
const RELEASE = "/api/remote-connections/7/session";

function install() {
  return installFetch({
    "/api/providers": providers,
    "/api/certificates": [certificate],
    "/api/remote-connections": [trusted],
    "/api/files/browse": listing,
    "DELETE /api/remote-connections/7/session": { status: "closed" },
  });
}

const releases = (fetchMock: ReturnType<typeof install>["fetchMock"]) =>
  fetchMock.mock.calls.filter(
    ([url, init]) => String(url) === RELEASE && init?.method === "DELETE",
  );

async function openScan(wrapper: Wrapper) {
  await buttonWithText(wrapper, "Scan a folder for certificates")?.trigger("click");
  await flushPromises();
  await fillDialogField("Where the certificates are", "remote");
  await fillDialogField("Remote connection", "7");
}

/** The dialog on top, which is the one a person would close. */
function topDialog() {
  return [...document.body.querySelectorAll<HTMLElement>('[role="dialog"]')].at(-1);
}

async function closeTopDialog() {
  const close = [...(topDialog()?.querySelectorAll("button") ?? [])].find(
    (button) => button.textContent?.trim() === "Close",
  );
  close?.click();
  await flushPromises();
}

async function browseInDialog() {
  const browse = [...(dialog()?.querySelectorAll("button") ?? [])].find(
    (button) => button.textContent?.trim() === "Browse",
  );
  browse?.click();
  await flushPromises();
}

describe("closing a window that browsed a remote machine", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  it("closes the connection when the scan window closes", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScan(wrapper);
    expect(releases(fetchMock)).toHaveLength(0);

    await closeTopDialog();

    expect(releases(fetchMock)).toHaveLength(1);
    expect(releases(fetchMock)[0][1]?.keepalive).toBe(true);
    wrapper.unmount();
  });

  it("keeps it while the folder window inside the scan window closes", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScan(wrapper);
    await browseInDialog();

    await closeTopDialog();
    expect(releases(fetchMock)).toHaveLength(0);

    await closeTopDialog();
    expect(releases(fetchMock)).toHaveLength(1);
    wrapper.unmount();
  });

  it("closes it when the page is left or closed with a window open", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    await openScan(wrapper);

    window.dispatchEvent(new Event("pagehide"));
    await flushPromises();

    expect(releases(fetchMock)).toHaveLength(1);
    await wrapper.router.push("/certificates");
    await flushPromises();
    expect(releases(fetchMock).length).toBeGreaterThan(1);
    wrapper.unmount();
  });

  it("asks for nothing when this machine was browsed", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    await buttonWithText(wrapper, "Scan a folder for certificates")?.trigger("click");
    await flushPromises();

    await closeTopDialog();

    expect(releases(fetchMock)).toHaveLength(0);
    wrapper.unmount();
  });
});
