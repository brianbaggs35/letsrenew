<script setup lang="ts">
import CertificateList from "@/components/certificates/CertificateList.vue";
import ImportCertificateForm from "@/components/certificates/ImportCertificateForm.vue";
import IssueCertificateForm from "@/components/certificates/IssueCertificateForm.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import StatsOverview from "@/components/layout/StatsOverview.vue";
import { useWorkspace } from "@/composables/useWorkspace";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace: ReturnType<typeof useWorkspace> = injectWorkspace();
</script>

<template>
  <PageHeader
    eyebrow="Certificate control center"
    title="Keep every certificate ready for renewal."
    description="Monitor expiration, issue Let's Encrypt certificates, and deploy renewed files automatically."
  />
  <StatsOverview :certificates="workspace.certificates.value" :loading="workspace.loading.value" />
  <div class="grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
    <CertificateList
      :certificates="workspace.certificates.value"
      :loading="workspace.loading.value"
      @renew="workspace.renew"
      @remove="workspace.remove"
    />
    <div class="grid gap-6">
      <IssueCertificateForm
        :providers="workspace.providers.value"
        :default-email="workspace.settings.value.acme_email"
        :submit="workspace.issue"
      />
      <ImportCertificateForm :submit="workspace.importCertificate" />
    </div>
  </div>
  <p class="text-muted-foreground text-sm">
    Files are deployed to the configured directory as
    <code class="font-mono">fullchain.pem</code> and <code class="font-mono">privkey.pem</code>.
  </p>
</template>
