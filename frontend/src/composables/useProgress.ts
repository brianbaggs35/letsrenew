import { ref } from "vue";
import { errorMessage, type Session } from "@/composables/useSession";
import type { ProgressSnapshot } from "@/lib/types";

const POLL_MILLISECONDS = 1000;

/** A request that issues or renews certificates, as the progress window shows it. */
export type Operation = {
  title: string;
  /** How many certificates the request works on. */
  total: number;
  state: "running" | "done" | "failed";
  /** What the server last said it was doing; null until it has said anything. */
  snapshot: ProgressSnapshot | null;
  error: string;
  seconds: number;
  /** False once the window was closed or hidden. The work goes on regardless. */
  open: boolean;
};

/** An id the server keeps a request's progress under. `randomUUID` needs HTTPS, this doesn't. */
export function progressId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Follows long requests: shows a window and asks the server what each one is doing. */
export function useProgress(session: Session) {
  const operation = ref<Operation | null>(null);
  // Each request gets a number, so a slow answer about an earlier one can't replace a newer one.
  let latest = 0;
  let poll: ReturnType<typeof setTimeout> | undefined;
  let clock: ReturnType<typeof setInterval> | undefined;

  function stopTimers() {
    clearTimeout(poll);
    clearInterval(clock);
  }

  async function refresh(id: string, request: number) {
    try {
      const snapshot = await session.api<ProgressSnapshot>(`/api/progress/${id}`);
      if (request === latest && operation.value && snapshot?.lines) {
        operation.value.snapshot = snapshot;
      }
    } catch {
      // The server may not have started on the request yet; the next round asks again.
    }
  }

  function schedule(id: string, request: number) {
    poll = setTimeout(async () => {
      await refresh(id, request);
      if (request === latest && operation.value?.state === "running") schedule(id, request);
    }, POLL_MILLISECONDS);
  }

  function finish(request: number, error: string) {
    if (request !== latest || !operation.value) return;
    stopTimers();
    operation.value.state = error ? "failed" : "done";
    operation.value.error = error;
  }

  /**
   * Makes the request with the header the server follows it by, and shows how it goes.
   * `problemIn` says what went wrong in an answer that arrived but reports a failure.
   */
  async function track<T>(
    title: string,
    call: (headers: Record<string, string>) => Promise<T>,
    options: { total?: number; problemIn?: (result: T) => string } = {},
  ) {
    const request = ++latest;
    const id = progressId();
    stopTimers();
    operation.value = {
      title,
      total: options.total ?? 1,
      state: "running",
      snapshot: null,
      error: "",
      seconds: 0,
      open: true,
    };
    clock = setInterval(() => {
      if (operation.value) operation.value.seconds += 1;
    }, 1000);
    schedule(id, request);
    try {
      const result = await call({ "X-Progress-Id": id });
      // The last lines arrive with the answer, after the last round of asking.
      await refresh(id, request);
      finish(request, options.problemIn?.(result) ?? "");
      return result;
    } catch (reason) {
      await refresh(id, request);
      finish(request, errorMessage(reason));
      throw reason;
    }
  }

  /** Closes the window. A request that is still running carries on. */
  function dismiss() {
    if (operation.value) operation.value.open = false;
  }

  /** Forgets the request, such as when signing out. */
  function reset() {
    latest += 1;
    stopTimers();
    operation.value = null;
  }

  return { operation, track, dismiss, reset };
}
