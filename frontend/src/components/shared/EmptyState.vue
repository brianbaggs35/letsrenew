<script setup lang="ts">
import type { Component } from "vue";

/** What to show when a list has nothing in it: an icon, a sentence, and optionally an action. */
defineProps<{ icon: Component }>();
</script>

<template>
  <div
    class="text-muted-foreground flex flex-col items-center gap-2 rounded-lg border border-dashed px-6 py-10 text-center text-sm"
  >
    <component :is="icon" class="size-8 opacity-60" aria-hidden="true" />
    <p><slot /></p>
    <slot name="action" />
  </div>
</template>
