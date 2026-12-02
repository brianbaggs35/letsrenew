import { ref, watchEffect } from "vue";

const STORAGE_KEY = "letsrenew-theme";

export type Theme = "light" | "dark";

function storedTheme(): Theme {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "light" || stored === "dark") return stored;
  } catch {
    // Storage can be blocked; fall back to the system preference.
  }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

const theme = ref<Theme>(storedTheme());

/** The light or dark theme: the saved choice, else the system preference. Shared by every caller. */
export function useTheme() {
  watchEffect(() => {
    document.documentElement.classList.toggle("dark", theme.value === "dark");
  });

  function toggleTheme() {
    theme.value = theme.value === "dark" ? "light" : "dark";
    try {
      localStorage.setItem(STORAGE_KEY, theme.value);
    } catch {
      // The choice still applies for this visit.
    }
  }

  return { theme, toggleTheme };
}
