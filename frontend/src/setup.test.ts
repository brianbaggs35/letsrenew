import { flushPromises } from "@vue/test-utils";
import { toast } from "vue-sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  bodyOf,
  buttonWithText,
  field,
  installFetch,
  mountApp,
  response,
  settings,
  type Wrapper,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const PASSWORD = "a-good-long-password";

function install(overrides: Record<string, unknown> = {}) {
  return installFetch({
    "/api/setup/status": { state: "needs_account" },
    "POST /api/setup/verify": { setup_token: "the-pass" },
    "POST /api/setup/account": { token: "new-admin-token" },
    "POST /api/setup/letsencrypt/test": {
      status: "ok",
      server: "production",
      terms_of_service: "https://letsencrypt.org/documents/LE-SA-v1.5.pdf",
    },
    "PUT /api/settings": {},
    "POST /api/setup/complete": { state: "complete" },
    ...overrides,
  });
}

const submit = async (wrapper: Wrapper) => {
  await wrapper.get("form").trigger("submit");
  await flushPromises();
};

async function enterCode(wrapper: Wrapper, code = "ABCD-EFGH-JKLM") {
  await field(wrapper, "Setup code").setValue(code);
  await submit(wrapper);
}

async function createAccount(wrapper: Wrapper, password = PASSWORD, confirm = password) {
  await field(wrapper, "Username").setValue("brian");
  await field(wrapper, "Password").setValue(password);
  await field(wrapper, "Confirm password").setValue(confirm);
  await submit(wrapper);
}

describe("First-run setup wizard", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.clearAllMocks();
  });

  it("asks for the setup code first, and says when it is wrong", async () => {
    const { handlers, fetchMock } = install();
    handlers["POST /api/setup/verify"] = response({ detail: "That is not the setup code." }, 401);
    const wrapper = await mountApp();
    expect(wrapper.text()).toContain("Set up Let's Renew");
    expect(wrapper.text()).toContain("Step 1 of 4: Setup code");
    expect(wrapper.text()).toContain("make setup-code");
    expect(wrapper.text()).not.toContain("Welcome back");

    await enterCode(wrapper, "wrong");
    expect(wrapper.get('[role="alert"]').text()).toBe("That is not the setup code.");
    expect(wrapper.text()).toContain("Step 1 of 4");
    expect(bodyOf(fetchMock, "/api/setup/verify")).toEqual({ code: "wrong" });
    expect(sessionStorage.getItem("letsrenew-setup-pass")).toBeNull();
  });

  it("walks from the code to a finished setup", async () => {
    const { fetchMock } = install({
      "/api/remote-connections": [],
    });
    const wrapper = await mountApp();

    await enterCode(wrapper);
    expect(wrapper.text()).toContain("Step 2 of 4: Account");
    expect(sessionStorage.getItem("letsrenew-setup-pass")).toBe("the-pass");

    await createAccount(wrapper);
    const account = fetchMock.mock.calls.find(([url]) => String(url) === "/api/setup/account");
    expect(JSON.parse(String(account?.[1]?.body))).toEqual({
      username: "brian",
      password: PASSWORD,
    });
    expect(new Headers(account?.[1]?.headers).get("X-Setup-Token")).toBe("the-pass");
    expect(sessionStorage.getItem("letsrenew-token")).toBe("new-admin-token");
    expect(sessionStorage.getItem("letsrenew-setup-pass")).toBeNull();
    expect(wrapper.text()).toContain("Step 3 of 4: Let's Encrypt");

    await field(wrapper, "Account email").setValue("me@example.com");
    await buttonWithText(wrapper, "Test connection")?.trigger("click");
    await flushPromises();
    expect(bodyOf(fetchMock, "/api/setup/letsencrypt/test")).toEqual({
      email: "me@example.com",
      staging: false,
    });
    expect(wrapper.text()).toContain("production service answered");
    expect(wrapper.get('a[href*="letsencrypt.org"]').text()).toContain("Subscriber Agreement");

    await submit(wrapper);
    expect(bodyOf(fetchMock, "/api/settings")).toMatchObject({
      acme_email: "me@example.com",
      acme_staging: false,
    });
    expect(wrapper.text()).toContain("Step 4 of 4: Remote machines");
    expect(wrapper.text()).toContain("Remote connections");

    await buttonWithText(wrapper, "Finish setup")?.trigger("click");
    await flushPromises();
    expect(fetchMock.mock.calls.some(([url]) => String(url) === "/api/setup/complete")).toBe(true);
    expect(wrapper.text()).not.toContain("Set up Let's Renew");
    expect(wrapper.text()).toContain("Your certificates");
    expect(wrapper.router.currentRoute.value.path).toBe("/");
  });

  it("checks the password before creating the account", async () => {
    const { fetchMock } = install();
    const wrapper = await mountApp();
    await enterCode(wrapper);

    await field(wrapper, "Password").setValue("short");
    expect(wrapper.text()).toContain("Use at least 12 characters.");
    await field(wrapper, "Password").setValue(PASSWORD);
    await field(wrapper, "Confirm password").setValue("something else entirely");
    expect(wrapper.text()).toContain("The two passwords do not match.");
    await submit(wrapper);
    expect(wrapper.get('[role="alert"]').text()).toContain("do not match");
    expect(fetchMock.mock.calls.some(([url]) => String(url) === "/api/setup/account")).toBe(false);

    await buttonWithText(wrapper, "Back")?.trigger("click");
    expect(wrapper.text()).toContain("Step 1 of 4");
  });

  it("goes back to the code when the pass has run out", async () => {
    const { handlers } = install();
    handlers["POST /api/setup/account"] = response({ detail: "Enter the setup code again" }, 401);
    const wrapper = await mountApp();
    await enterCode(wrapper);
    await createAccount(wrapper);

    expect(wrapper.text()).toContain("Step 1 of 4: Setup code");
    expect(sessionStorage.getItem("letsrenew-setup-pass")).toBeNull();
  });

  it("stays on the account step when the account could not be created for another reason", async () => {
    const { handlers } = install();
    handlers["POST /api/setup/account"] = response({ detail: "Not available" }, 500);
    const wrapper = await mountApp();
    await enterCode(wrapper);
    await createAccount(wrapper);

    expect(wrapper.text()).toContain("Step 2 of 4: Account");
    expect(wrapper.get('[role="alert"]').text()).toBe("Not available");
    expect(sessionStorage.getItem("letsrenew-setup-pass")).toBe("the-pass");
  });

  it("carries on at the account step after a reload, with the pass it already has", async () => {
    sessionStorage.setItem("letsrenew-setup-pass", "kept-pass");
    install();
    const wrapper = await mountApp();
    expect(wrapper.text()).toContain("Step 2 of 4: Account");
  });

  it("explains a failed test, uses staging when asked and can be skipped", async () => {
    sessionStorage.setItem("letsrenew-token", "admin-token");
    const { handlers, fetchMock } = install({ "/api/setup/status": { state: "in_progress" } });
    handlers["POST /api/setup/letsencrypt/test"] = response(
      { detail: "Could not reach Let's Encrypt: no route" },
      502,
    );
    const wrapper = await mountApp("admin-token");
    expect(wrapper.text()).toContain("Step 3 of 4: Let's Encrypt");
    expect(buttonWithText(wrapper, "Test connection")?.attributes("disabled")).toBeDefined();

    await field(wrapper, "Account email").setValue("me@example.com");
    await wrapper.get('button[role="switch"]').trigger("click");
    await buttonWithText(wrapper, "Test connection")?.trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("Could not reach Let's Encrypt");
    expect(bodyOf(fetchMock, "/api/setup/letsencrypt/test").staging).toBe(true);

    await buttonWithText(wrapper, "Skip for now")?.trigger("click");
    expect(wrapper.text()).toContain("Step 4 of 4");
    await buttonWithText(wrapper, "Back")?.trigger("click");
    expect(wrapper.text()).toContain("Step 3 of 4");
  });

  it("does not move on when the Let's Encrypt settings could not be saved", async () => {
    const { handlers } = install({ "/api/setup/status": { state: "in_progress" } });
    handlers["PUT /api/settings"] = response({ detail: "Database is down" }, 500);
    const wrapper = await mountApp("admin-token");
    await submit(wrapper);
    expect(toast.error).toHaveBeenCalledWith("Database is down");
    expect(wrapper.text()).toContain("Step 3 of 4");
    expect(wrapper.get('[role="alert"]').text()).toContain("could not be saved");
  });

  it("keeps the wizard open when setup could not be finished", async () => {
    const { handlers } = install({ "/api/setup/status": { state: "in_progress" } });
    handlers["POST /api/setup/complete"] = response({ detail: "Try again" }, 500);
    const wrapper = await mountApp("admin-token");
    await buttonWithText(wrapper, "Skip for now")?.trigger("click");
    await buttonWithText(wrapper, "Finish setup")?.trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toBe("Try again");
    expect(wrapper.text()).toContain("Set up Let's Renew");
  });

  it("shows the sign-in page when an account exists but setup is unfinished and nobody is signed in", async () => {
    install({ "/api/setup/status": { state: "in_progress" } });
    const wrapper = await mountApp();
    expect(wrapper.text()).toContain("Welcome back");
    expect(wrapper.text()).not.toContain("Set up Let's Renew");
  });

  it("shows the sign-in page when the server can't say where setup stands", async () => {
    install({ "/api/setup/status": response({ detail: "Down" }, 502) });
    const wrapper = await mountApp();
    expect(wrapper.text()).toContain("Welcome back");

    document.body.innerHTML = "";
    install({ "/api/setup/status": undefined });
    expect((await mountApp()).text()).toContain("Welcome back");
  });

  it("opens the app, not the wizard, once setup is complete", async () => {
    install({ "/api/setup/status": { state: "complete" }, "/api/settings": settings });
    const wrapper = await mountApp("admin-token");
    expect(wrapper.text()).not.toContain("Set up Let's Renew");
    expect(wrapper.text()).toContain("Your certificates");
  });
});
