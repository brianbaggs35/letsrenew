<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import ImportCertificateForm from "@/components/certificates/ImportCertificateForm.vue";
import CertificateWizard from "@/components/certificates/CertificateWizard.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { injectWorkspace } from "@/composables/workspace-context";
import type { CertificateAdoption } from "@/lib/types";

const workspace = injectWorkspace();
const router = useRouter();
const adoption = ref<CertificateAdoption | null>(null);

/** Runs a form's action and, when it worked, goes back to the list that now holds the result. */
function thenShowList(action: (body: unknown) => Promise<boolean>) {
  return async (body: unknown) => {
    const worked = await action(body);
    if (worked) await router.push("/certificates");
    return worked;
  };
}
</script>

<template>
  <PageBreadcrumb
    :items="[{ label: 'Certificates', to: '/certificates' }, { label: 'New certificate' }]"
  />
  <PageHeader
    eyebrow="New certificate"
    title="Add a certificate."
    description="Issue a certificate, track one you already have, or set up LetsRenew to issue and automatically renew its replacement."
  />
  <div v-if="adoption" class="grid max-w-3xl items-start gap-6">
    <CertificateWizard
      :providers="workspace.providers.value"
      :remote-connections="workspace.remoteConnections.value"
      :default-email="workspace.settings.value.acme_email"
      :submit="thenShowList(workspace.issue)"
      :browse-files="workspace.browseFiles"
      :adoption="adoption"
      @cancel="adoption = null"
    />
  </div>
  <div v-else class="grid items-start gap-6 lg:grid-cols-2">
    <CertificateWizard
      :providers="workspace.providers.value"
      :remote-connections="workspace.remoteConnections.value"
      :default-email="workspace.settings.value.acme_email"
      :submit="thenShowList(workspace.issue)"
      :browse-files="workspace.browseFiles"
    />
    <ImportCertificateForm
      :remote-connections="workspace.remoteConnections.value"
      :submit="thenShowList(workspace.importCertificate)"
      :inspect-certificate="workspace.inspectCertificate"
      :discover-certificates="workspace.discoverCertificates"
      :import-many="workspace.importMany"
      :browse-files="workspace.browseFiles"
      @adopt="adoption = $event"
      @tracked="router.push('/certificates')"
    />
  </div>
  <p class="text-muted-foreground text-sm">
    Files are copied to the chosen directory, on this machine or over SFTP on a remote one, as
    <code class="font-mono">fullchain.pem</code> and <code class="font-mono">privkey.pem</code>.
  </p>
</template>
