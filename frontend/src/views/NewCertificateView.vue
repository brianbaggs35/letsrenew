<script setup lang="ts">
import { useRouter } from "vue-router";
import ImportCertificateForm from "@/components/certificates/ImportCertificateForm.vue";
import IssueCertificateForm from "@/components/certificates/IssueCertificateForm.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();
const router = useRouter();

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
    description="Issue a Let's Encrypt certificate that Let's Renew keeps renewing, or add one you already have to watch its expiry. Either can be local or remote."
  />
  <div class="grid items-start gap-6 lg:grid-cols-2">
    <IssueCertificateForm
      :providers="workspace.providers.value"
      :remote-connections="workspace.remoteConnections.value"
      :default-email="workspace.settings.value.acme_email"
      :submit="thenShowList(workspace.issue)"
    />
    <ImportCertificateForm
      :remote-connections="workspace.remoteConnections.value"
      :submit="thenShowList(workspace.importCertificate)"
    />
  </div>
  <p class="text-muted-foreground text-sm">
    Files are copied to the chosen directory, on this machine or over SFTP on a remote one, as
    <code class="font-mono">fullchain.pem</code> and <code class="font-mono">privkey.pem</code>.
  </p>
</template>
