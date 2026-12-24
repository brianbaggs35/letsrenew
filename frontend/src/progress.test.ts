import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { duration, progressPercent, stepStates } from "./lib/progress";
import { progressId } from "./composables/useProgress";
import {
  buttonWithText,
  certificate,
  dialog,
  installFetch,
  mountApp,
  providers,
  response,
  uuid,
} from "./test-helpers";

vi.mock("vue-sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const RENEW = `/api/certificates/${uuid(1)}/renew`;

/** A request that stays open until the test answers it, and answers to "what is it doing?". */
function held(extra: Record<string, unknown> = {}) {
  let answer!: (value: unknown) => void;
  const asked: string[] = [];
  const reply = new Promise((resolve) => (answer = resolve));
  let snapshot: unknown = { certificate: "example.com", stage: "plugin", completed: 0, lines: [] };
  const fetchSetup = installFetch({
    "/api/certificates": [certificate],
    "/api/providers": providers,
    [`POST ${RENEW}`]: () => reply,
    ...extra,
  });
  const original = fetchSetup.fetchMock.getMockImplementation()!;
  fetchSetup.fetchMock.mockImplementation((input, init) => {
    const url = String(input);
    if (url.startsWith("/api/progress/")) {
      asked.push(url);
      return Promise.resolve(response(snapshot));
    }
    return original(input, init);
  });
  return {
    ...fetchSetup,
    asked,
    answer: (value: unknown) => answer(value),
    says: (value: unknown) => (snapshot = value),
  };
}

async function renewNow() {
  const wrapper = await mountApp("test-token", `/certificates/${uuid(1)}`);
  await buttonWithText(wrapper, "Renew now")!.trigger("click");
  await flushPromises();
  return wrapper;
}

const text = () => dialog()?.textContent ?? "";

async function press(label: string) {
  [...document.body.querySelectorAll<HTMLButtonElement>('[role="dialog"] button')]
    .find((button) => button.textContent?.trim() === label)!
    .click();
  await flushPromises();
}

describe("the progress window", () => {
  beforeEach(() => {
    sessionStorage.clear();
    document.body.innerHTML = "";
    vi.useFakeTimers({ shouldAdvanceTime: false });
  });

  afterEach(() => vi.useRealTimers());

  it("opens at once, follows the server and shows the latest lines", async () => {
    const server = held();
    const wrapper = await renewNow();
    expect(text()).toContain("Renewing example.com");
    expect(text()).toContain("Waiting for the first line…");

    server.says({
      certificate: "example.com",
      stage: "certbot",
      completed: 0,
      lines: ["Waiting 10 seconds for DNS changes to propagate"],
    });
    await vi.advanceTimersByTimeAsync(2000);
    await flushPromises();

    expect(text()).toContain("Waiting 10 seconds for DNS changes to propagate");
    expect(dialog()?.querySelector('[aria-current="step"]')?.textContent).toContain(
      "Verify the domains",
    );
    expect(text()).toContain("2 s");
    const [first] = server.asked;
    expect(first).toMatch(/^\/api\/progress\/[0-9a-f]{32}$/);
    const request = server.fetchMock.mock.calls.find(([url]) => url === RENEW)!;
    expect((request[1]!.headers as Record<string, string>)["X-Progress-Id"]).toBe(
      first.split("/").at(-1),
    );

    server.answer(response({ status: "renewed", hooks: [] }));
    await flushPromises();
    expect(text()).toContain("Finished");
    const asked = server.asked.length;
    await vi.advanceTimersByTimeAsync(5000);
    expect(server.asked).toHaveLength(asked);

    await press("Close");
    expect(dialog()).toBeNull();
    wrapper.unmount();
  });

  it("says why it did not work", async () => {
    const server = held();
    const wrapper = await renewNow();

    server.answer(response({ detail: "DNS record missing" }, 502));
    await flushPromises();

    expect(text()).toContain("That did not work");
    expect(dialog()?.querySelector('[role="alert"]')?.textContent).toContain("DNS record missing");
    wrapper.unmount();
  });

  it("says which hook failed after the certificate was renewed", async () => {
    const server = held();
    const wrapper = await renewNow();

    server.answer(
      response({ hooks: [{ id: 1, name: "copy", status: "failed", detail: "no folder" }] }),
    );
    await flushPromises();

    expect(text()).toContain("1 of 1 hooks failed: no folder");
    wrapper.unmount();
  });

  it("can be hidden while the work carries on, and ignores answers it can't use", async () => {
    const server = held();
    const wrapper = await renewNow();
    server.says({ detail: "not a snapshot" });
    await vi.advanceTimersByTimeAsync(1000);

    await press("Hide");
    expect(dialog()).toBeNull();
    server.answer(response({ status: "renewed" }));
    await flushPromises();

    expect(dialog()).toBeNull();
    wrapper.unmount();
  });

  it("keeps quiet when asking about the progress fails", async () => {
    const server = held();
    const wrapper = await renewNow();
    const original = server.fetchMock.getMockImplementation()!;
    server.fetchMock.mockImplementation((input, init) =>
      String(input).startsWith("/api/progress/")
        ? Promise.resolve(response({ detail: "Not yet" }, 404))
        : original(input, init),
    );
    await vi.advanceTimersByTimeAsync(2000);

    expect(text()).toContain("Waiting for the first line…");
    server.answer(response({ status: "renewed" }));
    await flushPromises();
    expect(text()).toContain("Nothing was reported.");
    wrapper.unmount();
  });
});

describe("progress helpers", () => {
  const running = (stage: "plugin" | "certbot" | "copy" | "hooks", completed = 0, total = 1) => ({
    state: "running" as const,
    total,
    snapshot: { stage, completed },
  });

  it("fills the bar by step and by certificate", () => {
    expect(progressPercent({ state: "running", total: 1, snapshot: null })).toBe(13);
    expect(progressPercent(running("hooks"))).toBe(88);
    expect(progressPercent(running("plugin", 1, 2))).toBe(56);
    expect(progressPercent(running("hooks", 5, 2))).toBe(100);
    expect(progressPercent({ state: "done", total: 3, snapshot: null })).toBe(100);
  });

  it("marks the steps before the current one as done", () => {
    expect(stepStates(running("copy")).map((step) => step.state)).toEqual([
      "done",
      "done",
      "active",
      "waiting",
    ]);
    expect(stepStates({ ...running("certbot"), state: "failed" })[1].state).toBe("failed");
  });

  it("writes how long it has been", () => {
    expect(duration(45)).toBe("45 s");
    expect(duration(125)).toBe("2 min 05 s");
  });

  it("makes ids of 32 hexadecimal characters, different each time", () => {
    expect(progressId()).toMatch(/^[0-9a-f]{32}$/);
    expect(progressId()).not.toBe(progressId());
  });
});
