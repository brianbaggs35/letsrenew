<script setup lang="ts">
import { LogOut, ShieldCheck } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import ThemeToggle from "@/components/layout/ThemeToggle.vue";

export type View = "certificates" | "providers";

defineProps<{ authenticated: boolean; view: View }>();
defineEmits<{ navigate: [view: View]; signOut: [] }>();

const views: { key: View; label: string }[] = [
  { key: "certificates", label: "Certificates" },
  { key: "providers", label: "DNS providers" },
];
</script>

<template>
  <header class="bg-background/80 sticky top-0 z-30 border-b backdrop-blur">
    <div
      class="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 sm:px-6 sm:py-0 sm:h-16"
    >
      <a href="/" class="flex items-center gap-2 text-lg font-semibold tracking-tight">
        <span
          class="bg-primary text-primary-foreground grid size-8 place-items-center rounded-lg shadow-sm"
        >
          <ShieldCheck class="size-5" aria-hidden="true" />
        </span>
        <span>LetsRenew</span>
      </a>
      <nav
        v-if="authenticated"
        aria-label="Main"
        class="order-last flex w-full items-center gap-1 sm:order-none sm:ml-2 sm:w-auto"
      >
        <Button
          v-for="item in views"
          :key="item.key"
          type="button"
          size="sm"
          :variant="view === item.key ? 'secondary' : 'ghost'"
          :aria-current="view === item.key ? 'page' : undefined"
          @click="$emit('navigate', item.key)"
        >
          {{ item.label }}
        </Button>
      </nav>
      <div class="ml-auto flex items-center gap-1">
        <ThemeToggle />
        <Button
          v-if="authenticated"
          type="button"
          variant="outline"
          size="sm"
          @click="$emit('signOut')"
        >
          <LogOut aria-hidden="true" />
          <span class="max-sm:sr-only">Sign out</span>
        </Button>
      </div>
    </div>
  </header>
</template>
