<script setup lang="ts">
import { ShieldCheck } from "@lucide/vue";
import ThemeToggle from "@/components/layout/ThemeToggle.vue";
</script>

<template>
  <header class="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 sm:px-6">
    <span class="flex items-center gap-2 text-lg font-semibold tracking-tight">
      <span
        class="bg-primary text-primary-foreground grid size-8 place-items-center rounded-lg shadow-sm"
      >
        <ShieldCheck class="size-5" aria-hidden="true" />
      </span>
      LetsRenew
    </span>
    <div class="ml-auto"><ThemeToggle /></div>
  </header>
  <slot />
</template>
