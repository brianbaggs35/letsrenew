<script setup lang="ts">
import { computed } from "vue";
import { RefreshCw, Trash2 } from "@lucide/vue";
import ItemRow from "@/components/shared/ItemRow.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { certificateStatus, formattedDate } from "@/lib/certificate-status";
import type { Certificate } from "@/lib/types";

const props = defineProps<{ certificate: Certificate }>();
defineEmits<{ renew: []; check: []; remove: [] }>();

const status = computed(() => certificateStatus(props.certificate));
const subtitle = computed(() => {
  const certificate = props.certificate;
  const where = certificate.remote_connection_name
    ? `${certificate.remote_connection_name}: ${certificate.remote_deploy_path ?? certificate.cert_path}`
    : certificate.cert_path;
  return certificate.domains.join(", ") || where;
});
</script>

<template>
  <ItemRow :title="certificate.name" :subtitle="subtitle" :data-status="status.key">
    <template #meta>
      <div class="mr-2 text-left">
        <StatusBadge :tone="status.tone">{{ status.label }}</StatusBadge>
        <p class="text-muted-foreground mt-1 text-xs">
          Expires {{ formattedDate(certificate.expires_at) }}
        </p>
      </div>
      <StatusBadge :tone="certificate.location === 'remote' ? 'brand' : 'neutral'">
        {{ certificate.location === "remote" ? "Remote" : "Local" }}
      </StatusBadge>
      <StatusBadge v-if="certificate.serves_app" tone="brand">Serving Let's Renew</StatusBadge>
      <StatusBadge :tone="certificate.managed ? 'success' : 'neutral'">
        {{ certificate.managed ? "Auto-renew" : "Monitor only" }}
      </StatusBadge>
    </template>
    <template #actions>
      <Button
        v-if="certificate.managed"
        type="button"
        size="sm"
        variant="outline"
        @click="$emit('renew')"
      >
        <RefreshCw aria-hidden="true" />
        Renew
      </Button>
      <Button
        v-else-if="certificate.location === 'remote'"
        type="button"
        size="sm"
        variant="outline"
        @click="$emit('check')"
      >
        <RefreshCw aria-hidden="true" />
        Check
      </Button>
      <Button
        type="button"
        size="icon-sm"
        variant="ghost"
        title="Remove from tracking"
        aria-label="Remove from tracking"
        @click="$emit('remove')"
      >
        <Trash2 aria-hidden="true" />
      </Button>
    </template>
  </ItemRow>
</template>
