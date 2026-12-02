<script setup lang="ts">
import CertificateList from "@/components/certificates/CertificateList.vue";
import ImportCertificateForm from "@/components/certificates/ImportCertificateForm.vue";
import IssueCertificateForm from "@/components/certificates/IssueCertificateForm.vue";
import type { Workspace } from "@/composables/useWorkspace";

defineProps<{ workspace: Workspace }>();
</script>

<template>
  <div class="grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
    <CertificateList
      :certificates="workspace.certificates.value"
      :loading="workspace.loading.value"
      @renew="workspace.renew"
      @remove="workspace.remove"
    />
    <div class="grid gap-6">
      <IssueCertificateForm :providers="workspace.providers.value" :submit="workspace.issue" />
      <ImportCertificateForm :submit="workspace.importCertificate" />
    </div>
  </div>
</template>
