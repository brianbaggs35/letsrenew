import { computed, ref } from "vue";
import {
  createPasskeyCredential,
  getPasskeyCredential,
  type AuthenticationOptionsJSON,
  type RegistrationOptionsJSON,
} from "@/lib/passkeys";

const STORAGE_KEY = "letsrenew-token";
const SETUP_PASS_KEY = "letsrenew-setup-pass";

/** Where first-run setup stands. "loading" lasts until the server has answered. */
export type SetupState = "loading" | "needs_account" | "in_progress" | "complete";

/** A refused request: the message is the server's own words and `status` is the HTTP status. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function errorMessage(reason: unknown) {
  return reason instanceof Error ? reason.message : String(reason);
}

/** The signed-in admin session and an API client that sends its token. */
export function useSession() {
  const token = ref(sessionStorage.getItem(STORAGE_KEY) || "");
  const authenticated = computed(() => Boolean(token.value));
  const setupState = ref<SetupState>("loading");
  // What the setup code was traded for; it opens the account step and lasts a few minutes.
  const setupPass = ref(sessionStorage.getItem(SETUP_PASS_KEY) || "");

  function signOut() {
    token.value = "";
    sessionStorage.removeItem(STORAGE_KEY);
  }

  async function api<T>(url: string, options: RequestInit = {}): Promise<T> {
    const response = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}),
        ...options.headers,
      },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      if (response.status === 401) signOut();
      throw new ApiError(body.detail || `Request failed (${response.status})`, response.status);
    }
    return response.json();
  }

  async function signIn(username: string, password: string) {
    const result = await api<{ token: string }>("/api/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setToken(result.token);
  }

  /** Asks whether the first-run wizard is still to be done. If the server can't say, it isn't. */
  async function loadSetupState() {
    try {
      const result = await api<{ state: SetupState }>("/api/setup/status");
      setupState.value = result?.state ?? "complete";
    } catch {
      setupState.value = "complete";
    }
  }

  /** Trades the setup code from the container's log for a pass to create the account. */
  async function verifySetupCode(code: string) {
    const result = await api<{ setup_token: string }>("/api/setup/verify", {
      method: "POST",
      body: JSON.stringify({ code }),
    });
    setupPass.value = result.setup_token;
    sessionStorage.setItem(SETUP_PASS_KEY, result.setup_token);
  }

  /** Creates the administrator account and signs in as it. */
  async function createAdminAccount(username: string, password: string) {
    let result: { token: string };
    try {
      result = await api<{ token: string }>("/api/setup/account", {
        method: "POST",
        headers: { "X-Setup-Token": setupPass.value },
        body: JSON.stringify({ username, password }),
      });
    } catch (reason) {
      // A pass that was refused has run out; the code has to be entered again.
      if (reason instanceof ApiError && reason.status === 401) forgetSetupPass();
      throw reason;
    }
    forgetSetupPass();
    setToken(result.token);
    setupState.value = "in_progress";
  }

  function forgetSetupPass() {
    setupPass.value = "";
    sessionStorage.removeItem(SETUP_PASS_KEY);
  }

  async function testLetsEncrypt(email: string, staging: boolean) {
    return api<{ status: string; server: string; terms_of_service: string | null }>(
      "/api/setup/letsencrypt/test",
      { method: "POST", body: JSON.stringify({ email, staging }) },
    );
  }

  /** Ends setup: the wizard's routes are closed for good on the server. */
  async function completeSetup() {
    await api("/api/setup/complete", { method: "POST" });
    setupState.value = "complete";
  }

  async function signInWithPasskey() {
    const options = await api<AuthenticationOptionsJSON>("/api/passkeys/authentication/options", {
      method: "POST",
    });
    const credential = await getPasskeyCredential(options);
    const result = await api<{ token: string }>("/api/passkeys/authentication/verify", {
      method: "POST",
      body: JSON.stringify({ credential }),
    });
    setToken(result.token);
  }

  async function registerPasskey(name: string) {
    const options = await api<RegistrationOptionsJSON>(
      "/api/profile/passkeys/registration/options",
      { method: "POST" },
    );
    const credential = await createPasskeyCredential(options);
    return api("/api/profile/passkeys/registration/verify", {
      method: "POST",
      body: JSON.stringify({ name, credential }),
    });
  }

  async function changePassword(currentPassword: string, newPassword: string) {
    const result = await api<{ token: string }>("/api/profile/password", {
      method: "PUT",
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    });
    setToken(result.token);
  }

  function setToken(value: string) {
    token.value = value;
    sessionStorage.setItem(STORAGE_KEY, value);
  }

  return {
    authenticated,
    setupState,
    setupPass,
    api,
    signIn,
    loadSetupState,
    verifySetupCode,
    createAdminAccount,
    testLetsEncrypt,
    completeSetup,
    signInWithPasskey,
    registerPasskey,
    changePassword,
    signOut,
  };
}

export type Session = ReturnType<typeof useSession>;
