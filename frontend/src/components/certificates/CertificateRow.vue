<script setup lang="ts">
import { computed } from "vue";
import { RefreshCw, Trash2 } from "@lucide/vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { certificateStatus, formattedDate } from "@/lib/certificate-status";
import type { Certificate } from "@/lib/types";

const props = defineProps<{ certificate: Certificate }>();
defineEmits<{ renew: []; remove: [] }>();

const status = computed(() => certificateStatus(props.certificate));
</script>

<template>
  <article
    class="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-lg border p-4"
    :data-status="status.key"
  >
    <div class="min-w-0 flex-1 basis-56">
      <p class="truncate font-medium">{{ certificate.name }}</p>
      <p class="text-muted-foreground truncate text-sm">
        {{ certificate.domains.join(", ") || certificate.cert_path }}
      </p>
    </div>
    <div class="text-right max-sm:text-left">
      <Badge :variant="status.variant">{{ status.label }}</Badge>
      <p class="text-muted-foreground mt-1 text-xs">
        Expires {{ formattedDate(certificate.expires_at) }}
      </p>
    </div>
    <div class="flex flex-wrap items-center gap-2">
      <Badge v-if="certificate.serves_app" variant="default">Serving Let's Renew</Badge>
      <Badge :variant="certificate.managed ? 'outline' : 'secondary'">
        {{ certificate.managed ? "Auto-renew" : "Monitor only" }}
      </Badge>
    </div>
    <div class="ml-auto flex items-center gap-1">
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
        type="button"
        size="icon-sm"
        variant="ghost"
        title="Remove from tracking"
        aria-label="Remove from tracking"
        @click="$emit('remove')"
      >
        <Trash2 aria-hidden="true" />
      </Button>
    </div>
  </article>
</template>
