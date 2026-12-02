<script setup lang="ts">
import ProviderForm from "@/components/providers/ProviderForm.vue";
import ProviderList from "@/components/providers/ProviderList.vue";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();
</script>

<template>
  <div class="grid items-start gap-6 lg:grid-cols-2">
    <ProviderForm :catalog="workspace.catalog.value" :submit="workspace.saveProvider" />
    <ProviderList
      :providers="workspace.providers.value"
      @remove="workspace.removeProvider"
      @toggle="workspace.setProviderEnabled"
    />
  </div>
</template>
