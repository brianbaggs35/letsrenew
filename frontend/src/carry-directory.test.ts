import { flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it } from "vitest";
import { adoptedDestination, parentDirectory } from "./lib/destination";
import {
  buttonWithText,
  field,
  installFetch,
  mountApp,
  providers,
  remoteConnection,
} from "./test-helpers";

const trusted = { ...remoteConnection, host_key_fingerprint: "SHA256:abc" };
const inspection = {
  name: "nas.example",
  domains: ["nas.example"],
  issued_at: "2026-09-02T00:00:00Z",
  expires_at: "2026-12-01T00:00:00Z",
  issuer: "Let's Encrypt",
};

describe("the folder of an existing certificate", () => {
  it("is the folder that holds the file", () => {
    expect(parentDirectory("/etc/ssl/nas/fullchain.pem")).toBe("/etc/ssl/nas");
    expect(parentDirectory("/fullchain.pem")).toBe("/");
    expect(parentDirectory("fullchain.pem")).toBe("");
    expect(parentDirectory("")).toBe("");
  });

  it("becomes the destination of the new certificate, when the machine allows it", () => {
    const remote = { name: "nas.example", location: "remote", source_directory: "/etc/ssl/nas" };
    expect(adoptedDestination(remote).remote_deploy_path).toBe("/etc/ssl/nas");
    expect(adoptedDestination({ ...remote, source_directory: "" }).remote_deploy_path).toBe(
      "/etc/ssl/letsrenew/nas.example",
    );
    const local = { name: "nas.example", location: "local", source_directory: "/deploy/nas" };
    expect(adoptedDestination(local).deploy_path).toBe("/deploy/nas");
    // A local destination must be inside the mounted /deploy folder.
    expect(
      adoptedDestination({ ...local, source_directory: "/certificates/live/x" }).deploy_path,
    ).toBe("/deploy/nas.example");
    expect(adoptedDestination(undefined)).toEqual({
      deploy_path: "/deploy",
      remote_deploy_path: "",
    });
  });
});

describe("Set up automatic renewal after browsing", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
  });

  it("opens with the folder the certificate was chosen in as the destination", async () => {
    installFetch({
      "/api/providers": providers,
      "/api/remote-connections": [trusted],
      "POST /api/certificates/inspect": inspection,
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    const importForm = wrapper.findAll("form")[1];
    await importForm.get('select[aria-label="Certificate type"]').setValue("remote");
    await importForm.get('select[aria-label="Remote connection"]').setValue("7");
    await importForm
      .get('input[aria-label="Certificate path on the remote machine"]')
      .setValue("/var/etc/acme-client/certs/67b0e5556d0591.89396230/fullchain.pem");
    await buttonWithText(wrapper, "Set up automatic renewal")?.trigger("click");
    await flushPromises();

    expect(field(wrapper, "Directory on the remote machine").element).toHaveProperty(
      "value",
      "/var/etc/acme-client/certs/67b0e5556d0591.89396230",
    );
    expect(wrapper.text()).toContain("will replace the files in it");
    // Choosing another folder takes the warning away.
    await field(wrapper, "Directory on the remote machine").setValue("/etc/ssl/new");
    expect(wrapper.text()).not.toContain("will replace the files in it");
    wrapper.unmount();
  });

  it("keeps the usual local destination, which must be inside the deploy folder", async () => {
    installFetch({
      "/api/providers": providers,
      "POST /api/certificates/inspect": inspection,
    });
    const wrapper = await mountApp("test-token", "/certificates/new");
    await field(wrapper, "Certificate file path").setValue("/certificates/live/nas/fullchain.pem");
    await buttonWithText(wrapper, "Set up automatic renewal")?.trigger("click");
    await flushPromises();
    expect(field(wrapper, "Copy to directory").element).toHaveProperty(
      "value",
      "/deploy/nas.example",
    );
    expect(wrapper.text()).not.toContain("will replace the files in it");
    wrapper.unmount();
  });
});
