<script setup lang="ts">
import { computed } from "vue";
import { Check } from "@lucide/vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import type { Certificate, Provider, Settings } from "@/lib/types";

const props = defineProps<{
  certificates: Certificate[];
  providers: Provider[];
  settings: Settings;
}>();

const steps = computed(() => [
  {
    to: "/settings/dns-providers",
    title: "Add a DNS provider",
    text: "So Let's Renew can prove you own your domains.",
    done: props.providers.length > 0,
  },
  {
    to: "/settings/letsencrypt",
    title: "Set your Let's Encrypt account email",
    text: "Where expiry warnings and notices are sent.",
    done: Boolean(props.settings.acme_email),
  },
  {
    to: "/certificates/new",
    title: "Issue or add your first certificate",
    text: "Request a new one, or watch one you already have.",
    done: props.certificates.length > 0,
  },
]);
const remaining = computed(() => steps.value.filter((step) => !step.done).length);
</script>

<template>
  <SectionCard
    v-if="remaining"
    title="Get started"
    :description="`${remaining} ${remaining === 1 ? 'step' : 'steps'} left before Let's Renew is fully set up.`"
  >
    <ol class="grid gap-3 sm:grid-cols-3">
      <li v-for="(step, index) in steps" :key="step.to">
        <RouterLink
          :to="step.to"
          class="hover:bg-accent focus-visible:ring-ring/50 flex h-full gap-3 rounded-lg border p-4 transition-colors outline-none focus-visible:ring-3"
        >
          <span
            :class="[
              'grid size-6 shrink-0 place-items-center rounded-full border text-xs font-semibold',
              step.done
                ? 'bg-success text-success-foreground border-transparent'
                : 'text-muted-foreground',
            ]"
          >
            <Check v-if="step.done" class="size-3.5" aria-hidden="true" />
            <template v-else>{{ index + 1 }}</template>
          </span>
          <span class="grid gap-0.5">
            <span class="font-medium" :class="{ 'line-through opacity-70': step.done }">
              {{ step.title }}
            </span>
            <span class="text-muted-foreground text-sm">{{ step.text }}</span>
          </span>
        </RouterLink>
      </li>
    </ol>
  </SectionCard>
</template>
