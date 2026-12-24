<script setup lang="ts">
import { computed, ref } from "vue";
import { KeyRound, Pencil, Trash2, TriangleAlert } from "@lucide/vue";
import PluginStatus from "@/components/providers/PluginStatus.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import ItemRow from "@/components/shared/ItemRow.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import type { InstalledPlugins } from "@/lib/plugins";
import { DELETE_PROVIDER_WARNING } from "@/lib/provider-detail";
import type { Provider } from "@/lib/types";

const props = defineProps<{
  providers: Provider[];
  installed: InstalledPlugins | null;
  install: (packageName: string) => Promise<void>;
}>();
const emit = defineEmits<{
  edit: [id: number];
  remove: [id: number];
  toggle: [id: number, enabled: boolean];
}>();

// Provider ids start at 1, so 0 means nothing is waiting to be removed.
const removing = ref(0);
const removingName = computed(
  () => props.providers.find((provider) => provider.id === removing.value)?.name ?? "",
);
// The dialog closes itself before `confirm` fires, so the id stays set after it closes.
const confirmOpen = ref(false);

function askToRemove(id: number) {
  removing.value = id;
  confirmOpen.value = true;
}

function confirmRemove() {
  emit("remove", removing.value);
}
</script>

<template>
  <SectionCard
    title="DNS providers"
    description="Saved configurations used to prove you own a domain. Enabled providers can verify new certificates."
  >
    <div class="grid gap-3">
      <EmptyState v-if="!providers.length" :icon="KeyRound">
        No DNS providers configured.
      </EmptyState>
      <ItemRow
        v-for="provider in providers"
        :key="provider.id"
        :title="provider.name"
        :to="`/providers/${provider.id}`"
        :subtitle="`${provider.package} · dns-${provider.plugin}`"
      >
        <template #meta>
          <StatusBadge :tone="provider.has_credentials ? 'success' : 'neutral'">
            {{ provider.has_credentials ? "Credentials encrypted" : "No credentials" }}
          </StatusBadge>
          <StatusBadge :tone="provider.enabled ? 'success' : 'neutral'">
            {{ provider.enabled ? "Enabled" : "Disabled" }}
          </StatusBadge>
          <PluginStatus
            :package-name="provider.package"
            :installed="installed"
            :install="install"
          />
        </template>
        <template #actions>
          <Switch
            :model-value="provider.enabled"
            :aria-label="`Enable ${provider.name}`"
            @update:model-value="(enabled: boolean) => emit('toggle', provider.id, enabled)"
          />
          <Button
            type="button"
            size="icon-sm"
            variant="ghost"
            :title="`Edit ${provider.name}`"
            :aria-label="`Edit ${provider.name}`"
            @click="emit('edit', provider.id)"
          >
            <Pencil aria-hidden="true" />
          </Button>
          <Button
            type="button"
            size="icon-sm"
            variant="ghost"
            title="Delete provider"
            aria-label="Delete provider"
            @click="askToRemove(provider.id)"
          >
            <Trash2 aria-hidden="true" />
          </Button>
        </template>
      </ItemRow>
      <Alert>
        <TriangleAlert aria-hidden="true" />
        <AlertTitle>Plugin security</AlertTitle>
        <AlertDescription>
          DNS plugins are third-party Python packages and execute inside this container. Only
          configure packages you trust. Secret values are encrypted in the database; keep your
          encryption key safe.
        </AlertDescription>
      </Alert>
    </div>
    <ConfirmDialog
      v-model:open="confirmOpen"
      :title="`Delete ${removingName}?`"
      :description="DELETE_PROVIDER_WARNING"
      confirm-label="Delete provider"
      destructive
      @confirm="confirmRemove"
    />
  </SectionCard>
</template>
