import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it } from "vitest";
import {
  buttonWithText,
  certificate,
  dialog,
  dialogField,
  field,
  installFetch,
  mountApp,
  providers,
  remoteConnection,
  type Wrapper,
} from "./test-helpers";

// Every window that browses files or folders shows the common name (CN) of the certificates and
// of the folders that hold one, the same way, so that entries named with ids can be told apart.
const trusted = {
  ...remoteConnection,
  host_key_fingerprint: "SHA256:abc",
  host_key_type: "ssh-ed25519",
};
const details = {
  common_name: "files.example.com",
  domains: ["files.example.com", "www.example.com"],
  issued_at: "2026-09-02T00:00:00Z",
  expires_at: "2099-12-01T00:00:00Z",
  issuer: "Let's Encrypt",
};
const listing = {
  path: "/var/etc/acme-client/certs",
  parent: "/var/etc/acme-client",
  entries: [
    {
      name: "67b0e5556d0591.89396230",
      path: "/x/67b0e5556d0591.89396230",
      is_directory: true,
      details,
    },
    { name: "plain", path: "/x/plain", is_directory: true },
  ],
};

// What a row says about a certificate, once its spaces are taken out.
const COMMON_NAME = "CN:files.example.com";
const squashed = (text: string | null | undefined) => (text ?? "").replaceAll(/\s+/g, "");

function install() {
  return installFetch({
    "/api/providers": providers,
    "/api/certificates": [certificate],
    "/api/hooks": [],
    "/api/remote-connections": [trusted],
    "/api/files/browse": listing,
  });
}

/** The nth "Browse" button of the page (in document order). */
const browseButton = (wrapper: Wrapper, index: number) =>
  wrapper.findAll("button").filter((button) => button.text() === "Browse")[index];

async function expectCommonNames(
  fetchMock: ReturnType<typeof install>["fetchMock"],
  wrapper: Wrapper,
  button: ReturnType<typeof browseButton>,
  where: string,
) {
  fetchMock.mockClear();
  await button.trigger("click");
  await flushPromises();
  const request = fetchMock.mock.calls
    .map(([url]) => String(url))
    .find((url) => url.startsWith("/api/files/browse"));
  expect(request, `${where}: the browse request`).toContain("describe=true");
  const open = [...document.body.querySelectorAll('[role="dialog"]')].at(-1);
  expect(open?.textContent).toContain("Browse");
  const folder = [...(open?.querySelectorAll("button") ?? [])].find((row) =>
    row.textContent?.includes("67b0e5556d0591.89396230"),
  );
  expect(squashed(folder?.textContent), `${where}: the folder row`).toContain(COMMON_NAME);
  expect(folder?.textContent).toContain("+1 more");
  const plain = [...(open?.querySelectorAll("button") ?? [])].find((row) =>
    row.textContent?.includes("plain"),
  );
  expect(plain?.textContent).not.toContain("CN");
  // Close the window so that the next one can be opened.
  document.body.querySelector<HTMLElement>('[role="dialog"] [data-slot="dialog-close"]')?.click();
  wrapper.element.ownerDocument.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  await flushPromises();
}

describe("the CN in every browse window", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  it("is shown when choosing a certificate, a key or a destination folder on this machine", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    // The wizard's destination directory, then the certificate and the private key to track.
    await expectCommonNames(fetchMock, wrapper, browseButton(wrapper, 0), "destination directory");
    await expectCommonNames(fetchMock, wrapper, browseButton(wrapper, 1), "certificate file");
    await expectCommonNames(fetchMock, wrapper, browseButton(wrapper, 2), "private key file");
    wrapper.unmount();
  });

  it("is shown when choosing a destination folder on a remote machine", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    await field(wrapper, "Certificate type").setValue("remote");
    await field(wrapper, "Remote connection").setValue("7");
    await expectCommonNames(fetchMock, wrapper, browseButton(wrapper, 0), "remote destination");
    wrapper.unmount();
  });

  it("is shown when choosing the destination folder of a new automation", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/automations/new");
    await expectCommonNames(fetchMock, wrapper, browseButton(wrapper, 0), "automation destination");
    wrapper.unmount();
  });

  it("is shown when choosing the folder to scan, on this machine and on a remote one", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/certificates/new");
    await buttonWithText(wrapper, "Scan a folder for certificates")?.trigger("click");
    await flushPromises();
    const scan = () =>
      [...(dialog()?.querySelectorAll("button") ?? [])].find((b) => b.textContent === "Browse");
    expect(scan()).toBeTruthy();
    fetchMock.mockClear();
    scan()?.click();
    await flushPromises();
    const request = fetchMock.mock.calls
      .map(([url]) => String(url))
      .find((url) => url.startsWith("/api/files/browse"));
    expect(request).toContain("describe=true");
    expect(request).toContain("directories_only=true");
    expect(squashed(document.body.textContent)).toContain(COMMON_NAME);
    wrapper.unmount();
  });

  it.each([
    ["this machine", "0"],
    ["a remote machine", "7"],
  ])("is shown when choosing the folder of a hook on %s", async (_name, where) => {
    const { fetchMock } = install();
    const wrapper = await mountApp("test-token", "/hooks");
    await buttonWithText(wrapper, "New hook")?.trigger("click");
    await flushPromises();
    const select = dialogField("Where");
    if (!select) throw new Error("No Where field");
    select.value = where;
    select.dispatchEvent(new Event("change", { bubbles: true }));
    await flushPromises();
    fetchMock.mockClear();
    [...(dialog()?.querySelectorAll("button") ?? [])]
      .find((button) => button.textContent === "Browse")
      ?.click();
    await flushPromises();
    const request = fetchMock.mock.calls
      .map(([url]) => String(url))
      .find((url) => url.startsWith("/api/files/browse"));
    expect(request).toContain("describe=true");
    expect(request).toContain(where === "0" ? "purpose=deployment" : "remote_connection_id=7");
    expect(squashed(document.body.textContent)).toContain(COMMON_NAME);
    wrapper.unmount();
  });
});
