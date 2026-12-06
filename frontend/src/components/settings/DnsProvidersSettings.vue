<script setup lang="ts">
import { computed, ref } from "vue";
import ProviderEditDialog from "@/components/providers/ProviderEditDialog.vue";
import ProviderForm from "@/components/providers/ProviderForm.vue";
import ProviderList from "@/components/providers/ProviderList.vue";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();
const editingId = ref<number | null>(null);
const editOpen = ref(false);
const editing = computed(
  () => workspace.providers.value.find((provider) => provider.id === editingId.value) ?? null,
);

function edit(id: number) {
  editingId.value = id;
  editOpen.value = true;
}
</script>

<template>
  <div class="grid items-start gap-6 lg:grid-cols-2">
    <ProviderForm :catalog="workspace.catalog.value" :submit="workspace.saveProvider" />
    <ProviderList
      :providers="workspace.providers.value"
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
