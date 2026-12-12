<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { LoaderCircle, TriangleAlert, Workflow } from "@lucide/vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { errorMessage } from "@/composables/useSession";
import { hookSummary } from "@/lib/hooks";
import type { SharedHook } from "@/lib/types";

const props = defineProps<{
  /** The hooks this certificate already uses, which are not offered again. */
  usedIds: number[];
  load: () => Promise<SharedHook[]>;
  /** Makes the certificate use a hook. Resolves to whether it worked. */
  use: (hook: SharedHook) => Promise<boolean>;
}>();
const open = defineModel<boolean>("open", { default: false });

const hooks = ref<SharedHook[]>([]);
const loading = ref(false);
const loadError = ref("");
const using = ref<number | null>(null);
const available = computed(() => hooks.value.filter((hook) => !props.usedIds.includes(hook.id)));

async function fetchHooks() {
  loading.value = true;
  loadError.value = "";
  try {
    hooks.value = await props.load();
  } catch (reason) {
    hooks.value = [];
    loadError.value = errorMessage(reason);
  } finally {
    loading.value = false;
  }
}

watch(open, (isOpen) => {
  if (isOpen) void fetchHooks();
});

async function choose(hook: SharedHook) {
  using.value = hook.id;
  try {
    if (await props.use(hook)) open.value = false;
  } finally {
    using.value = null;
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>Use a hook you already made</DialogTitle>
        <DialogDescription>
          The hook is shared: changing it later changes it for every certificate that uses it.
        </DialogDescription>
      </DialogHeader>
      <div v-if="loading" class="flex h-24 items-center justify-center">
        <LoaderCircle class="size-5 animate-spin" aria-label="Loading hooks" />
      </div>
      <EmptyState v-else-if="loadError" :icon="TriangleAlert">
        The hooks could not be loaded: {{ loadError }}
        <template #action>
          <Button size="sm" variant="outline" @click="fetchHooks">Try again</Button>
        </template>
      </EmptyState>
      <EmptyState v-else-if="!available.length" :icon="Workflow">
        There is no other hook to use. Add a new one, or make hooks on the Hooks page.
      </EmptyState>
      <ul v-else class="grid max-h-96 gap-2 overflow-y-auto">
        <li
          v-for="hook in available"
          :key="hook.id"
          class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border p-3"
        >
          <div class="min-w-0 flex-1 basis-48">
            <p class="truncate font-medium">{{ hook.name }}</p>
            <p class="text-muted-foreground text-sm break-words">{{ hookSummary(hook) }}</p>
            <p class="text-muted-foreground text-xs">
              {{
                hook.certificates.length
                  ? `Used by ${hook.certificates.map((certificate) => certificate.name).join(", ")}`
                  : "Not used by any certificate yet"
              }}
            </p>
          </div>
          <Button
            size="sm"
            variant="outline"
            :disabled="using !== null"
            :aria-label="`Use ${hook.name}`"
            @click="choose(hook)"
          >
            <LoaderCircle v-if="using === hook.id" class="animate-spin" aria-hidden="true" />
            Use
          </Button>
        </li>
      </ul>
    </DialogContent>
  </Dialog>
</template>
