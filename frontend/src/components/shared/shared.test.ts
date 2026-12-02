import { mount } from "@vue/test-utils";
import { Box } from "@lucide/vue";
import { describe, expect, it } from "vitest";
import EmptyState from "./EmptyState.vue";
import FormField from "./FormField.vue";
import DescriptionList from "./DescriptionList.vue";
import ItemRow from "./ItemRow.vue";
import PageBreadcrumb from "./PageBreadcrumb.vue";
import PageHeader from "./PageHeader.vue";
import SectionCard from "./SectionCard.vue";
import StatCard from "./StatCard.vue";
import StatusBadge from "./StatusBadge.vue";

describe("shared components", () => {
  it("PageHeader shows its text and optional actions", () => {
    const bare = mount(PageHeader, { props: { title: "Title" } });
    expect(bare.get("h1").text()).toBe("Title");
    expect(bare.find("p").exists()).toBe(false);

    const full = mount(PageHeader, {
      props: { title: "Title", eyebrow: "Eyebrow", description: "Description" },
      slots: { actions: "<button>Go</button>" },
    });
    expect(full.text()).toContain("Eyebrow");
    expect(full.text()).toContain("Description");
    expect(full.get("button").text()).toBe("Go");
  });

  it("SectionCard renders a heading, description, body and actions", () => {
    const wrapper = mount(SectionCard, {
      props: { title: "Panel", description: "About" },
      slots: { default: "<p>Body</p>", actions: "<button>Act</button>" },
    });
    expect(wrapper.get("h2").text()).toBe("Panel");
    expect(wrapper.text()).toContain("About");
    expect(wrapper.text()).toContain("Body");
    expect(wrapper.text()).toContain("Act");
    expect(mount(SectionCard, { props: { title: "Plain" } }).text()).toBe("Plain");
  });

  it("StatCard shows a value, or a skeleton while loading", () => {
    const ready = mount(StatCard, { props: { label: "Things", value: 7, icon: Box } });
    expect(ready.text()).toContain("7");
    expect(ready.text()).toContain("Things");
    const loading = mount(StatCard, {
      props: { label: "Things", value: 7, icon: Box, loading: true, tone: "text-warning" },
    });
    expect(loading.text()).not.toContain("7");
    expect(loading.find('[data-slot="skeleton"]').exists()).toBe(true);
  });

  it("EmptyState shows its message and action", () => {
    const wrapper = mount(EmptyState, {
      props: { icon: Box },
      slots: { default: "Nothing here", action: "<button>Add</button>" },
    });
    expect(wrapper.text()).toContain("Nothing here");
    expect(wrapper.get("button").text()).toBe("Add");
  });

  it("ItemRow shows a title, subtitle and slots only when given", () => {
    const bare = mount(ItemRow, { props: { title: "Row" } });
    expect(bare.text()).toBe("Row");
    const full = mount(ItemRow, {
      props: { title: "Row", subtitle: "Sub" },
      slots: { meta: "<i>meta</i>", actions: "<b>actions</b>" },
    });
    expect(full.text()).toContain("Sub");
    expect(full.text()).toContain("meta");
    expect(full.text()).toContain("actions");
  });

  it("StatusBadge maps every tone to a style", () => {
    for (const tone of ["success", "warning", "danger", "neutral", "brand"] as const) {
      expect(mount(StatusBadge, { props: { tone }, slots: { default: tone } }).text()).toBe(tone);
    }
  });

  it("FormField ties the label, hint and error to the control", () => {
    const wrapper = mount(FormField, {
      props: { label: "Name", optional: true, description: "Hint", error: "Bad" },
      slots: { default: `<template #default="{ id }"><input :id="id" /></template>` },
    });
    const id = wrapper.get("input").attributes("id");
    expect(wrapper.get("label").attributes("for")).toBe(id);
    expect(wrapper.text()).toContain("(optional)");
    expect(wrapper.get(`#${CSS.escape(`${id}-hint`)}`).text()).toBe("Hint");
    expect(wrapper.get('[role="alert"]').text()).toBe("Bad");

    const plain = mount(FormField, { props: { label: "Name" } });
    expect(plain.find('[role="alert"]').exists()).toBe(false);
    expect(plain.text()).toBe("Name");
  });

  it("PageBreadcrumb links every item but the last", () => {
    const wrapper = mount(PageBreadcrumb, {
      props: { items: [{ label: "Certificates", to: "/certificates" }, { label: "example.com" }] },
      global: { stubs: { RouterLink: { props: ["to"], template: '<a :href="to"><slot /></a>' } } },
    });
    expect(wrapper.get("a").attributes("href")).toBe("/certificates");
    expect(wrapper.findAll("li").map((item) => item.text())).toContain("example.com");
    expect(wrapper.findAll("a")).toHaveLength(1);
    expect(wrapper.get('[aria-current="page"]').text()).toBe("example.com");
  });

  it("DescriptionList shows a dash for an empty value", () => {
    const wrapper = mount(DescriptionList, {
      props: {
        items: [
          { label: "Issuer", value: "Let's Encrypt" },
          { label: "Key", value: null },
        ],
      },
    });
    expect(wrapper.findAll("dt").map((item) => item.text())).toEqual(["Issuer", "Key"]);
    expect(wrapper.findAll("dd").map((item) => item.text())).toEqual(["Let's Encrypt", "—"]);
  });
});
