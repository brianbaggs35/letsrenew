<script setup lang="ts">
import { computed } from "vue";
import { CalendarClock, CircleAlert, RefreshCw, ShieldCheck } from "@lucide/vue";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { certificateStatus } from "@/lib/certificate-status";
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
      value: props.certificates.filter((item) => item.managed).length,
      icon: RefreshCw,
      tone: "text-success",
    },
  ];
});
</script>

<template>
  <section aria-label="Certificate summary" class="grid grid-cols-2 gap-3 lg:grid-cols-4">
    <Card v-for="stat in stats" :key="stat.label" class="gap-2 py-4">
      <CardContent class="flex items-center gap-3 px-4">
        <component :is="stat.icon" :class="['size-5 shrink-0', stat.tone]" aria-hidden="true" />
        <div class="min-w-0">
          <Skeleton v-if="loading && !certificates.length" class="h-7 w-10" />
          <p v-else class="text-2xl leading-none font-semibold tabular-nums">{{ stat.value }}</p>
          <p class="text-muted-foreground mt-1 text-xs leading-tight">{{ stat.label }}</p>
        </div>
      </CardContent>
    </Card>
  </section>
</template>
