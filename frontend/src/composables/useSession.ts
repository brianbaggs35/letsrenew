import { computed, ref } from "vue";

const STORAGE_KEY = "letsrenew-token";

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
      throw new Error(body.detail || `Request failed (${response.status})`);
    }
    return response.json();
  }

  async function signIn(password: string) {
    const result = await api<{ token: string }>("/api/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    });
    token.value = result.token;
    sessionStorage.setItem(STORAGE_KEY, result.token);
  }

  return { authenticated, api, signIn, signOut };
}

export type Session = ReturnType<typeof useSession>;
