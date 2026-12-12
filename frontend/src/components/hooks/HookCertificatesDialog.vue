<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { LoaderCircle, ShieldCheck } from "@lucide/vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { Certificate, SharedHook } from "@/lib/types";

const props = defineProps<{
  /** The hook whose certificates are being chosen. */
  hook: SharedHook | null;
  /** Hooks can only be used by managed certificates (the ones Let's Renew issues). */
  certificates: Certificate[];
  submit: (certificateIds: string[]) => Promise<boolean>;
}>();
const open = defineModel<boolean>("open", { default: false });

const chosen = ref<string[]>([]);
const busy = ref(false);
const managed = computed(() => props.certificates.filter((certificate) => certificate.managed));

// Each time the dialog opens it starts from the certificates that use the hook now.
watch(open, (isOpen) => {
  if (isOpen) chosen.value = props.hook?.certificates.map((certificate) => certificate.id) ?? [];
});

function toggle(id: string, on: boolean) {
  chosen.value = on
    ? [...new Set([...chosen.value, id])]
    : chosen.value.filter((item) => item !== id);
}

async function save() {
  busy.value = true;
  try {
    if (await props.submit(chosen.value)) open.value = false;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>Certificates that use {{ hook?.name ?? "this hook" }}</DialogTitle>
        <DialogDescription>
          The hook runs for each certificate you tick, after every issue and renewal. Certificates
          that are only watched have nothing to run it on, so they are not listed.
        </DialogDescription>
      </DialogHeader>
      <EmptyState v-if="!managed.length" :icon="ShieldCheck">
        There are no managed certificates yet. Issue one first, then choose it here.
      </EmptyState>
      <ul v-else class="grid max-h-80 gap-2 overflow-y-auto">
        <li
          v-for="certificate in managed"
          :key="certificate.id"
          class="flex items-center gap-3 rounded-lg border p-3"
        >
          <Checkbox
            :model-value="chosen.includes(certificate.id)"
            :aria-label="`Use on ${certificate.name}`"
            @update:model-value="toggle(certificate.id, Boolean($event))"
          />
          <div class="min-w-0 flex-1">
            <p class="truncate font-medium">{{ certificate.name }}</p>
            <p class="text-muted-foreground truncate text-sm">
              {{ certificate.domains.join(", ") }}
            </p>
          </div>
        </li>
      </ul>
      <DialogFooter class="gap-2">
        <Button type="button" variant="outline" @click="open = false">Cancel</Button>
        <Button type="button" :disabled="busy || !managed.length" @click="save">
          <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
          {{ busy ? "Saving…" : "Save" }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
