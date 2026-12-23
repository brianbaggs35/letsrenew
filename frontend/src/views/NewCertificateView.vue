<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Info } from "@lucide/vue";
import { toast } from "vue-sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import ImportCertificateForm from "@/components/certificates/ImportCertificateForm.vue";
import CertificateWizard from "@/components/certificates/CertificateWizard.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { injectWorkspace } from "@/composables/workspace-context";
import { parentDirectory } from "@/lib/destination";
import type { CertificateAdoption } from "@/lib/types";

const workspace = injectWorkspace();
const router = useRouter();
const route = useRoute();
const adoption = ref<CertificateAdoption | null>(null);
// The tracked certificate whose renewal is being set up, when the page was opened from it.
const adopted = ref<string | null>(null);
const NAME_PATTERN = /^[a-zA-Z0-9.-]+$/;

/**
 * Starts the wizard for a certificate that is only tracked: it reads the certificate again for
 * its domains and keeps its name, so issuing the new one turns the tracked entry into a managed one.
 */
async function adoptTracked(id: string) {
  const tracked = workspace.certificates.value.find((item) => item.id === id);
  if (!tracked || adopted.value === id) return;
  adopted.value = id;
  const remote = tracked.location === "remote";
  const inspection = await workspace.inspectCertificate({
    cert_path: tracked.cert_path,
    location: tracked.location,
    remote_connection_id: remote ? tracked.remote_connection_id : null,
  });
  if (!inspection) {
    toast.error(`${tracked.name} could not be read, so renewal can't be set up from it.`);
    return;
  }
  adoption.value = {
    ...inspection,
    name: NAME_PATTERN.test(tracked.name) ? tracked.name : inspection.name,
    location: tracked.location,
    remote_connection_id: remote ? tracked.remote_connection_id : null,
    source_directory: parentDirectory(tracked.cert_path),
    cert_path: tracked.cert_path,
    key_path: tracked.key_path,
  };
}

// The certificates load after the page opens, so wait for the one it was opened for.
watch(
  [() => route.query.adopt, workspace.certificates],
  ([id]) => {
    if (typeof id === "string") void adoptTracked(id);
  },
  { immediate: true },
);

const adoptedName = computed(
  () => workspace.certificates.value.find((item) => item.id === adopted.value)?.name ?? null,
);

function cancelAdoption() {
  adoption.value = null;
  adopted.value = null;
  if (route.query.adopt) void router.replace("/certificates/new");
}

/** Keeps the tracked certificate and only has Let's Renew renew it when it is due. */
function setUpRenewalOnly(body: unknown) {
  return adopted.value ? workspace.setupRenewalOnly(adopted.value, body) : Promise.resolve(false);
}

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
    <Alert v-if="adoptedName">
      <Info aria-hidden="true" />
      <AlertDescription v-if="adoption.name === adoptedName">
        {{ adoptedName }} is only being watched now. Setting up renewal makes it a certificate that
        Let's Renew renews, and the existing files are not changed until one is copied over them.
      </AlertDescription>
      <AlertDescription v-else>
        Issuing adds the new certificate as {{ adoption.name }} and leaves {{ adoptedName }} as it
        is; stop tracking it once the new one works. Setting up renewal only renames
        {{ adoptedName }} to {{ adoption.name }} instead.
      </AlertDescription>
    </Alert>
    <CertificateWizard
      :providers="workspace.providers.value"
      :remote-connections="workspace.remoteConnections.value"
      :default-email="workspace.settings.value.acme_email"
      :submit="thenShowList(workspace.issue)"
      :browse-files="workspace.browseFiles"
      :adoption="adoption"
      :submit-renewal-only="thenShowList(setUpRenewalOnly)"
      :renew-before-days="workspace.settings.value.renew_before_days"
      @cancel="cancelAdoption"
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
      :discover-certificates="workspace.discoverCertificates"
      :import-many="workspace.importMany"
      :browse-files="workspace.browseFiles"
      @tracked="router.push('/certificates')"
    />
  </div>
  <p class="text-muted-foreground text-sm">
    Files are copied to the chosen directory, on this machine or over SFTP on a remote one, as
    <code class="font-mono">fullchain.pem</code> and <code class="font-mono">privkey.pem</code>.
  </p>
</template>
