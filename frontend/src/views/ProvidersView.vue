<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import ProviderEditDialog from "@/components/providers/ProviderEditDialog.vue";
import ProviderForm from "@/components/providers/ProviderForm.vue";
import ProviderList from "@/components/providers/ProviderList.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { injectWorkspace } from "@/composables/workspace-context";
import type { InstalledPlugins } from "@/lib/plugins";

const workspace = injectWorkspace();
const editingId = ref<number | null>(null);
const editOpen = ref(false);
const editing = computed(
  () => workspace.providers.value.find((provider) => provider.id === editingId.value) ?? null,
);
const installed = ref<InstalledPlugins | null>(null);

async function loadPlugins() {
  installed.value = (await workspace.listPlugins()) ?? installed.value;
}

async function install(packageName: string) {
  if (await workspace.installPlugin(packageName)) await loadPlugins();
}

function edit(id: number) {
  editingId.value = id;
  editOpen.value = true;
}

onMounted(loadPlugins);
</script>

<template>
  <PageBreadcrumb :items="[{ label: 'DNS Providers' }]" />
  <PageHeader
    eyebrow="DNS Providers"
    title="The DNS providers that prove you own your domains."
    description="Let's Renew adds a DNS record through your provider to verify a domain. Set providers up here and install the plugin each one needs."
  />
  <div class="grid items-start gap-6 lg:grid-cols-2">
    <ProviderForm
      :catalog="workspace.catalog.value"
      :submit="workspace.saveProvider"
      :installed="installed"
      :install="install"
    />
    <ProviderList
      :providers="workspace.providers.value"
      :installed="installed"
      :install="install"
      @edit="edit"
      @remove="workspace.removeProvider"
      @toggle="workspace.setProviderEnabled"
    />
  </div>
  <ProviderEditDialog
    v-model:open="editOpen"
    :provider="editing"
    :catalog="workspace.catalog.value"
    :submit="workspace.updateProvider"
  />
</template>
