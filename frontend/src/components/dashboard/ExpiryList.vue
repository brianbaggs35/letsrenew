<script setup lang="ts">
import { computed } from "vue";
import { CalendarCheck } from "@lucide/vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import MeterBar from "@/components/shared/MeterBar.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { certificateStatus, formattedDate } from "@/lib/certificate-status";
import { isAutoRenewing } from "@/lib/certificate-filters";
import type { Certificate } from "@/lib/types";

const props = defineProps<{ certificates: Certificate[]; limit?: number }>();

/** Let's Encrypt certificates last 90 days, so a full bar is a fresh one. */
const LIFETIME_DAYS = 90;

const upcoming = computed(() =>
  [...props.certificates]
    .filter((certificate) => certificate.days_left !== null)
    .sort((a, b) => (a.days_left ?? 0) - (b.days_left ?? 0))
    .slice(0, props.limit ?? 6)
    .map((certificate) => ({ certificate, status: certificateStatus(certificate) })),
);
</script>

<template>
  <SectionCard title="Upcoming expirations" description="The certificates that run out first.">
    <template #actions>
      <Button as-child variant="ghost" size="sm">
        <RouterLink to="/certificates">View all</RouterLink>
      </Button>
    </template>
    <EmptyState v-if="!upcoming.length" :icon="CalendarCheck">
      Nothing is expiring. Certificates you add will show up here, soonest first.
    </EmptyState>
    <ol v-else class="grid gap-4">
      <li v-for="{ certificate, status } in upcoming" :key="certificate.id" class="grid gap-2">
        <div class="flex items-baseline justify-between gap-3">
          <p class="min-w-0 truncate font-medium">
            <RouterLink
              :to="`/certificates/${certificate.id}`"
              class="hover:text-primary underline-offset-4 hover:underline"
            >
              {{ certificate.name }}
            </RouterLink>
          </p>
          <StatusBadge :tone="status.tone">{{ status.label }}</StatusBadge>
        </div>
        <MeterBar
          :value="((certificate.days_left ?? 0) / LIFETIME_DAYS) * 100"
          :tone="status.tone"
          :label="`Time left on ${certificate.name}`"
        />
        <p class="text-muted-foreground text-xs">
          Expires {{ formattedDate(certificate.expires_at) }}
          <template v-if="isAutoRenewing(certificate)"> · renews automatically</template>
        </p>
      </li>
    </ol>
  </SectionCard>
</template>
