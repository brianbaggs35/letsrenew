import { flushPromises, mount } from "@vue/test-utils";
import { nextTick } from "vue";
import { afterEach, describe, expect, it } from "vitest";
import { toast } from "vue-sonner";
import { useTheme } from "@/composables/useTheme";
import { Toaster } from ".";

function toaster() {
  return document.body.querySelector<HTMLElement>("[data-sonner-toaster]");
}

describe("Toasts follow the light and dark theme", () => {
  afterEach(() => {
    document.body.innerHTML = "";
    localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  it("draws dark toasts when the app is dark and light ones when it is light", async () => {
    const { theme, toggleTheme } = useTheme();
    if (theme.value === "dark") toggleTheme();
    const wrapper = mount(Toaster, { attachTo: document.body, props: { richColors: true } });
    toast.success("Saved");
    await flushPromises();
    expect(toaster()?.getAttribute("data-sonner-theme")).toBe("light");

    toggleTheme();
    await nextTick();
    await flushPromises();
    expect(toaster()?.getAttribute("data-sonner-theme")).toBe("dark");

    toggleTheme();
    await nextTick();
    expect(toaster()?.getAttribute("data-sonner-theme")).toBe("light");
    wrapper.unmount();
  });

  it("lets a caller choose the theme itself", async () => {
    const { theme, toggleTheme } = useTheme();
    if (theme.value === "dark") toggleTheme();
    const wrapper = mount(Toaster, { attachTo: document.body, props: { theme: "dark" } });
    toast("Hello");
    await flushPromises();
    expect(toaster()?.getAttribute("data-sonner-theme")).toBe("dark");
    wrapper.unmount();
  });
});
