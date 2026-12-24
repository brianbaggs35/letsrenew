<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Globe, Pencil, Power, Trash2 } from "@lucide/vue";
import PluginStatus from "@/components/providers/PluginStatus.vue";
import ProviderEditDialog from "@/components/providers/ProviderEditDialog.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import ItemRow from "@/components/shared/ItemRow.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { injectWorkspace } from "@/composables/workspace-context";
import { certificateStatus, formattedDate } from "@/lib/certificate-status";
import type { InstalledPlugins } from "@/lib/plugins";
import { DELETE_PROVIDER_WARNING, providerKeys, providerSummary } from "@/lib/provider-detail";

const workspace = injectWorkspace();
const route = useRoute();
const router = useRouter();

const provider = computed(() =>
  workspace.providers.value.find((item) => String(item.id) === route.params.id),
);
const entry = computed(() =>
  workspace.catalog.value.find((item) => item.plugin === provider.value?.plugin),
);
const certificates = computed(() =>
  workspace.certificates.value.filter((item) => item.provider_id === provider.value?.id),
);
const summary = computed(() =>
  provider.value ? providerSummary(provider.value, entry.value, certificates.value) : [],
);
const keys = computed(() => (provider.value ? providerKeys(provider.value, entry.value) : []));

const editOpen = ref(false);
const confirmOpen = ref(false);
const installed = ref<InstalledPlugins | null>(null);

async function loadPlugins() {
  installed.value = (await workspace.listPlugins()) ?? installed.value;
}

async function install(packageName: string) {
  if (await workspace.installPlugin(packageName)) await loadPlugins();
}

async function remove() {
  if (provider.value && (await workspace.removeProvider(provider.value.id))) {
    await router.push("/providers");
  }
}

onMounted(loadPlugins);
</script>

<template>
  <PageBreadcrumb
    :items="[{ label: 'DNS Providers', to: '/providers' }, { label: provider?.name ?? 'Provider' }]"
  />

  <template v-if="provider">
    <PageHeader
      eyebrow="DNS provider"
      :title="provider.name"
      :description="`Proves you own a domain by adding a DNS record through ${entry?.name ?? 'its Certbot plugin'}.`"
    >
      <template #actions>
        <StatusBadge :tone="provider.enabled ? 'success' : 'neutral'">
          {{ provider.enabled ? "Enabled" : "Disabled" }}
        </StatusBadge>
        <Button variant="outline" @click="editOpen = true">
          <Pencil aria-hidden="true" />
          Edit
        </Button>
        <Button
          variant="outline"
          @click="workspace.setProviderEnabled(provider.id, !provider.enabled)"
        >
          <Power aria-hidden="true" />
          {{ provider.enabled ? "Disable" : "Enable" }}
        </Button>
        <Button variant="outline" @click="confirmOpen = true">
          <Trash2 aria-hidden="true" />
          Delete
        </Button>
      </template>
    </PageHeader>

    <div class="grid items-start gap-6 lg:grid-cols-2">
      <SectionCard title="Overview" description="The plugin Certbot uses for this provider.">
        <div class="grid gap-5">
          <DescriptionList :items="summary" />
          <PluginStatus
            :package-name="provider.package"
            :installed="installed"
            :install="install"
          />
        </div>
      </SectionCard>

      <SectionCard
        title="Credentials and settings"
        description="Saved encrypted. Secret values are never shown again."
      >
        <DescriptionList v-if="keys.length" :items="keys" />
        <p v-else class="text-muted-foreground text-sm">No credentials or options are saved.</p>
      </SectionCard>
    </div>

    <SectionCard
      title="Certificates"
      description="The certificates that are verified with this provider."
    >
      <div class="grid gap-3">
        <EmptyState v-if="!certificates.length" :icon="Globe">
          No certificate uses this provider yet.
          <template #action>
            <Button as-child size="sm" variant="outline">
              <RouterLink to="/certificates/new">Issue a certificate</RouterLink>
            </Button>
          </template>
        </EmptyState>
        <ItemRow
          v-for="certificate in certificates"
          :key="certificate.id"
          :title="certificate.name"
          :to="`/certificates/${certificate.id}`"
          :subtitle="certificate.domains.join(', ')"
        >
          <template #meta>
            <StatusBadge :tone="certificateStatus(certificate).tone">
              {{ certificateStatus(certificate).label }}
            </StatusBadge>
            <span class="text-muted-foreground text-xs">
              Expires {{ formattedDate(certificate.expires_at) }}
            </span>
          </template>
        </ItemRow>
      </div>
    </SectionCard>

    <ProviderEditDialog
      v-model:open="editOpen"
      :provider="provider"
      :catalog="workspace.catalog.value"
      :submit="workspace.updateProvider"
    />
    <ConfirmDialog
      v-model:open="confirmOpen"
      :title="`Delete ${provider.name}?`"
      :description="DELETE_PROVIDER_WARNING"
      confirm-label="Delete provider"
      destructive
      @confirm="remove"
    />
  </template>
  <Skeleton v-else-if="workspace.loading.value" class="h-64 w-full rounded-xl" />
  <EmptyState v-else :icon="Globe">
    This DNS provider doesn't exist, or it was deleted.
    <template #action>
      <Button as-child size="sm" variant="outline">
        <RouterLink to="/providers">Back to DNS providers</RouterLink>
      </Button>
    </template>
  </EmptyState>
</template>
