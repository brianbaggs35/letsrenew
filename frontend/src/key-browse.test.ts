import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it } from "vitest";
import {
  dialog,
  field,
  installFetch,
  mountApp,
  providers,
  remoteConnection,
  response,
  type Wrapper,
} from "./test-helpers";

const trusted = { ...remoteConnection, host_key_fingerprint: "SHA256:abc" };
const folder = "/var/etc/acme-client/certs/67b0e5556d0591.89396230";
const details = {
  common_name: "files.example.com",
  domains: ["files.example.com"],
  issued_at: "2026-09-02T00:00:00Z",
  expires_at: "2099-12-01T00:00:00Z",
  issuer: "Let's Encrypt",
};
const listing = {
  path: folder,
  parent: "/var/etc/acme-client/certs",
  entries: [
    { name: "cert.pem", path: `${folder}/cert.pem`, is_directory: false, details },
    { name: "privkey.pem", path: `${folder}/privkey.pem`, is_directory: false },
    { name: "private.key", path: `${folder}/private.key`, is_directory: false },
  ],
};

const browseUrls = (fetchMock: ReturnType<typeof installFetch>["fetchMock"]) =>
  fetchMock.mock.calls
    .map(([url]) => String(url))
    .filter((url) => url.startsWith("/api/files/browse"));

async function openBrowse(wrapper: Wrapper, index: number) {
  const buttons = wrapper
    .findAll("form")[1]
    .findAll("button")
    .filter((button) => button.text() === "Browse");
  await buttons[index].trigger("click");
  await flushPromises();
}

describe("browsing for the private key", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  async function remoteForm(handlers: Record<string, unknown> = {}) {
    const { fetchMock } = installFetch({
      "/api/providers": providers,
      "/api/remote-connections": [trusted],
      "/api/files/browse": listing,
      ...handlers,
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    const importForm = wrapper.findAll("form")[1];
    await importForm.get('select[aria-label="Certificate type"]').setValue("remote");
    await importForm.get('select[aria-label="Remote connection"]').setValue("7");
    return { wrapper, fetchMock };
  }

  it("opens in the folder of the certificate that was chosen, listing the same things", async () => {
    const { wrapper, fetchMock } = await remoteForm();
    await field(wrapper, "Certificate path on the remote machine").setValue(`${folder}/cert.pem`);

    await openBrowse(wrapper, 1);

    expect(browseUrls(fetchMock).at(-1)).toContain(`path=${encodeURIComponent(folder)}&`);
    expect(browseUrls(fetchMock).at(-1)).toContain("describe=true");
    expect(dialog()?.textContent).toContain("Browse private key");
    expect(dialog()?.textContent?.replaceAll(/\s+/g, "")).toContain("CN:files.example.com");
    expect(dialog()?.textContent).toContain("privkey.pem");
    expect(dialog()?.textContent).toContain("private.key");
    wrapper.unmount();
  });

  it("opens where the key already is, and the certificate picker where its file is", async () => {
    const { wrapper, fetchMock } = await remoteForm();
    await field(wrapper, "Certificate path on the remote machine").setValue(`${folder}/cert.pem`);
    await field(wrapper, "Private key path on the remote machine").setValue(
      "/etc/ssl/other/privkey.pem",
    );

    await openBrowse(wrapper, 1);
    expect(browseUrls(fetchMock).at(-1)).toContain(`path=${encodeURIComponent("/etc/ssl/other")}&`);
    wrapper.unmount();
    document.body.innerHTML = "";

    const second = await remoteForm();
    await field(second.wrapper, "Certificate path on the remote machine").setValue(
      `${folder}/cert.pem`,
    );
    await openBrowse(second.wrapper, 0);
    expect(browseUrls(second.fetchMock).at(-1)).toContain(`path=${encodeURIComponent(folder)}&`);
    second.wrapper.unmount();
  });

  it("opens at the usual place when nothing was chosen, or the folder cannot be read", async () => {
    const empty = await remoteForm();
    await openBrowse(empty.wrapper, 1);
    expect(browseUrls(empty.fetchMock).at(-1)).toContain("path=&");
    empty.wrapper.unmount();
    document.body.innerHTML = "";

    let calls = 0;
    const { wrapper, fetchMock } = await remoteForm({
      "GET /api/files/browse": () => {
        calls += 1;
        return response(
          calls === 1 ? { detail: "Could not browse" } : listing,
          calls === 1 ? 422 : 200,
        );
      },
    });
    await field(wrapper, "Certificate path on the remote machine").setValue("/gone/cert.pem");
    await openBrowse(wrapper, 1);

    const urls = browseUrls(fetchMock);
    expect(urls[0]).toContain(`path=${encodeURIComponent("/gone")}&`);
    expect(urls[1]).toContain("path=&");
    expect(dialog()?.querySelector('[role="alert"]')).toBeNull();
    expect(dialog()?.textContent).toContain("privkey.pem");
    wrapper.unmount();
  });
});
