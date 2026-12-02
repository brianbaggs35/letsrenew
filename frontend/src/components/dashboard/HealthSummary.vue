<script setup lang="ts">
import { computed } from "vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { certificateStatus, type CertificateStatus } from "@/lib/certificate-status";
import type { Certificate, Settings } from "@/lib/types";

const props = defineProps<{ certificates: Certificate[]; settings: Settings }>();

const groups: { key: CertificateStatus["key"]; label: string; colour: string }[] = [
  { key: "valid", label: "Healthy", colour: "bg-success" },
  { key: "expiring", label: "Expiring soon", colour: "bg-warning" },
  { key: "expired", label: "Expired", colour: "bg-destructive" },
  { key: "unavailable", label: "Unavailable", colour: "bg-muted-foreground" },
];

const counts = computed(() => {
  const statuses = props.certificates.map((certificate) => certificateStatus(certificate).key);
  return groups.map((group) => ({
    ...group,
    count: statuses.filter((key) => key === group.key).length,
  }));
});
const total = computed(() => props.certificates.length);
const managed = computed(() => props.certificates.filter((item) => item.managed).length);
</script>

<template>
  <SectionCard title="Certificate health" description="How your certificates are doing right now.">
    <div class="grid gap-5">
      <div
        role="img"
        :aria-label="`${total} certificates: ${counts.map((item) => `${item.count} ${item.label.toLowerCase()}`).join(', ')}`"
        class="bg-muted flex h-3 w-full overflow-hidden rounded-full"
      >
        <div
          v-for="item in counts"
          :key="item.key"
          :class="item.colour"
          :style="{ width: total ? `${(item.count / total) * 100}%` : '0%' }"
        />
      </div>
      <ul class="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        <li v-for="item in counts" :key="item.key" class="flex items-center gap-2">
          <span :class="['size-2.5 shrink-0 rounded-full', item.colour]" aria-hidden="true" />
          <span class="text-muted-foreground">{{ item.label }}</span>
          <span class="ml-auto font-medium tabular-nums">{{ item.count }}</span>
        </li>
      </ul>
      <dl class="grid gap-2 border-t pt-4 text-sm">
        <div class="flex justify-between gap-4">
          <dt class="text-muted-foreground">Renewed automatically</dt>
          <dd class="font-medium">{{ managed }} of {{ total }}</dd>
        </div>
        <div class="flex justify-between gap-4">
          <dt class="text-muted-foreground">Renews at</dt>
          <dd class="font-medium">{{ settings.renew_before_days }} days left</dd>
        </div>
        <div class="flex justify-between gap-4">
          <dt class="text-muted-foreground">Let's Encrypt</dt>
          <dd class="font-medium">{{ settings.acme_staging ? "Staging (test)" : "Production" }}</dd>
        </div>
      </dl>
    </div>
  </SectionCard>
</template>
