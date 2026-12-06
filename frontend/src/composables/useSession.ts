import { computed, ref } from "vue";
import {
  createPasskeyCredential,
  getPasskeyCredential,
  type AuthenticationOptionsJSON,
  type RegistrationOptionsJSON,
} from "@/lib/passkeys";

const STORAGE_KEY = "letsrenew-token";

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

  async function signIn(password: string) {
    const result = await api<{ token: string }>("/api/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    });
    setToken(result.token);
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
    api,
    signIn,
    signInWithPasskey,
    registerPasskey,
    changePassword,
    signOut,
  };
}

export type Session = ReturnType<typeof useSession>;
