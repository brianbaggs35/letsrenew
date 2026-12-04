<script setup lang="ts">
import { computed } from "vue";
import { CalendarClock, CircleAlert, RefreshCw, ShieldCheck } from "@lucide/vue";
import StatCard from "@/components/shared/StatCard.vue";
import { certificateStatus } from "@/lib/certificate-status";
import { isAutoRenewing } from "@/lib/certificate-filters";
import type { Certificate } from "@/lib/types";

const props = defineProps<{ certificates: Certificate[]; loading: boolean }>();

const stats = computed(() => {
  const statuses = props.certificates.map((certificate) => certificateStatus(certificate).key);
  return [
    {
      label: "Tracked certificates",
      value: props.certificates.length,
      icon: ShieldCheck,
      tone: "text-primary",
    },
    {
      label: "Expiring within 30 days",
      value: statuses.filter((key) => key === "expiring").length,
      icon: CalendarClock,
      tone: "text-warning",
    },
    {
      label: "Expired",
      value: statuses.filter((key) => key === "expired").length,
      icon: CircleAlert,
      tone: "text-destructive",
    },
    {
      label: "Auto-renewing",
      value: props.certificates.filter(isAutoRenewing).length,
      icon: RefreshCw,
      tone: "text-success",
    },
  ];
});
</script>

<template>
  <section aria-label="Certificate summary" class="grid grid-cols-2 gap-3 lg:grid-cols-4">
    <StatCard
      v-for="stat in stats"
      :key="stat.label"
      :label="stat.label"
      :value="stat.value"
      :icon="stat.icon"
      :tone="stat.tone"
      :loading="loading && !certificates.length"
    />
  </section>
</template>
