<script setup lang="ts">
import { useRouter } from "vue-router";
import CertificateWizard from "@/components/certificates/CertificateWizard.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();
const router = useRouter();

async function createAutomation(body: unknown) {
  const created = await workspace.createAutomation(body);
  if (created) await router.push("/automations");
  return created;
}
</script>

<template>
  <PageBreadcrumb
    :items="[{ label: 'Automations', to: '/automations' }, { label: 'New automation' }]"
  />
  <PageHeader
    eyebrow="New automation"
    title="Set up an automatic renewal."
    description="Let's Renew issues the certificate, renews it as it approaches expiry and runs the selected copy workflow."
  />
  <div class="grid max-w-3xl items-start gap-6">
    <CertificateWizard
      mode="automation"
      :providers="workspace.providers.value"
      :remote-connections="workspace.remoteConnections.value"
      :default-email="workspace.settings.value.acme_email"
      :submit="createAutomation"
      :browse-files="workspace.browseFiles"
    />
  </div>
</template>
