<script setup lang="ts">
import type { HTMLAttributes } from "vue";
import { cn } from "@/lib/utils";

// `as` is a local addition to the stock component so a card can use the heading level that
// fits the page (h2 under the page title) instead of always an h3.
const props = withDefaults(
  defineProps<{
    class?: HTMLAttributes["class"];
    as?: "h1" | "h2" | "h3" | "h4";
  }>(),
  { as: "h3" },
);
</script>

<template>
  <component
    :is="props.as"
    data-slot="card-title"
    :class="cn('leading-none font-semibold', props.class)"
  >
    <slot />
  </component>
</template>
