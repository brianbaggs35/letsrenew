<script setup lang="ts">
import { computed, ref } from "vue";
import { Download, LoaderCircle } from "@lucide/vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { installedVersion, isPackageName, type InstalledPlugins } from "@/lib/plugins";

/** Whether a DNS plugin's package is installed, with a button that installs it. */
const props = defineProps<{
  packageName: string;
  /** Null while it isn't known yet. */
  installed: InstalledPlugins | null;
  install: (packageName: string) => Promise<void>;
}>();

const busy = ref(false);
const known = computed(() => props.installed !== null && isPackageName(props.packageName));
const version = computed(() =>
  props.installed ? installedVersion(props.installed, props.packageName) : null,
);

async function run() {
  busy.value = true;
  try {
    await props.install(props.packageName.trim());
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div v-if="known" class="flex flex-wrap items-center gap-2">
    <StatusBadge :tone="version ? 'success' : 'warning'">
      {{ version ? `Plugin installed (${version})` : "Plugin not installed" }}
    </StatusBadge>
    <Button
      v-if="!version"
      type="button"
      size="sm"
      variant="outline"
      :disabled="busy"
      :aria-label="`Install plugin ${packageName.trim()}`"
      @click="run"
    >
      <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
      <Download v-else aria-hidden="true" />
      {{ busy ? "Installing…" : "Install plugin" }}
    </Button>
  </div>
</template>
