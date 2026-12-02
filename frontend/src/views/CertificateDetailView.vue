<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { RefreshCw, ShieldQuestionMark, Trash2 } from "@lucide/vue";
import DestinationWizard from "@/components/certificates/DestinationWizard.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import MeterBar from "@/components/shared/MeterBar.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { certificateStatus, formattedDate } from "@/lib/certificate-status";
import { injectWorkspace } from "@/composables/workspace-context";

/** Let's Encrypt certificates last 90 days, so a full bar is a fresh one. */
const LIFETIME_DAYS = 90;

const workspace = injectWorkspace();
const route = useRoute();
const router = useRouter();

const certificate = computed(() =>
  workspace.certificates.value.find((item) => item.id === Number(route.params.id)),
);
const status = computed(() => (certificate.value ? certificateStatus(certificate.value) : null));
const provider = computed(
  () =>
    workspace.providers.value.find((item) => item.id === certificate.value?.provider_id)?.name ??
    null,
);
const confirmOpen = ref(false);
const changingDestination = ref(false);

function saveDestination(body: unknown) {
  return certificate.value
    ? workspace.changeDestination(certificate.value.id, body)
    : Promise.resolve(false);
}

const validity = computed(() => [
  { label: "Issued", value: formattedDate(certificate.value?.issued_at ?? null) },
  { label: "Expires", value: formattedDate(certificate.value?.expires_at ?? null) },
  { label: "Issuer", value: certificate.value?.issuer },
  {
    label: "Tracked since",
    value: certificate.value ? formattedDate(certificate.value.created_at) : null,
  },
]);

const location = computed(() => {
  const item = certificate.value;
  if (!item) return [];
  const remote = item.location === "remote";
  return [
    { label: "Type", value: remote ? "Remote: on another machine" : "Local: on this machine" },
    { label: "Connection", value: remote ? item.remote_connection_name : null },
    {
      label:
        remote && !item.managed ? "Certificate file (on the remote machine)" : "Certificate file",
      value: item.cert_path,
    },
    { label: "Private key file", value: item.key_path },
    {
      label: remote ? "Copied to (on the remote machine)" : "Copied to",
      value: remote ? item.remote_deploy_path : item.deploy_path,
    },
  ];
});

const renewal = computed(() => {
  const item = certificate.value;
  if (!item) return [];
  if (!item.managed)
    return [{ label: "Renewal", value: "Monitored only: Let's Renew does not renew it" }];
  return [
    { label: "Renewal", value: "Renewed automatically" },
    { label: "DNS provider", value: provider.value },
    {
      label: "Renews when",
      value: `${workspace.settings.value.renew_before_days} days or fewer are left`,
    },
  ];
});

async function remove() {
  if (certificate.value && (await workspace.remove(certificate.value.id))) {
    await router.push("/certificates");
  }
}
</script>

<template>
  <PageBreadcrumb
    :items="[
      { label: 'Certificates', to: '/certificates' },
      { label: certificate?.name ?? 'Certificate' },
    ]"
  />

  <template v-if="certificate && status">
    <PageHeader
      eyebrow="Certificate"
      :title="certificate.name"
      :description="certificate.domains.join(', ') || undefined"
    >
      <template #actions>
        <StatusBadge :tone="status.tone">{{ status.label }}</StatusBadge>
        <Button
          v-if="certificate.managed"
          variant="outline"
          @click="workspace.renew(certificate.id)"
        >
          <RefreshCw aria-hidden="true" />
          Renew now
        </Button>
        <Button
          v-else-if="certificate.location === 'remote'"
          variant="outline"
          @click="workspace.checkCertificate(certificate.id)"
        >
          <RefreshCw aria-hidden="true" />
          Check now
        </Button>
        <Button variant="outline" @click="confirmOpen = true">
          <Trash2 aria-hidden="true" />
          Stop tracking
        </Button>
      </template>
    </PageHeader>

    <div class="grid items-start gap-6 lg:grid-cols-2">
      <SectionCard
        title="Validity"
        description="When the certificate was issued and when it expires."
      >
        <div class="grid gap-5">
          <div v-if="certificate.days_left !== null" class="grid gap-2">
            <p class="text-sm">
              <span class="text-2xl font-semibold">{{ certificate.days_left }}</span>
              {{ certificate.days_left === 1 ? "day" : "days" }} left
            </p>
            <MeterBar
              :value="(certificate.days_left / LIFETIME_DAYS) * 100"
              :tone="status.tone"
              :label="`Time left on ${certificate.name}`"
            />
          </div>
          <p v-else class="text-muted-foreground text-sm">
            The certificate could not be read, so its dates are unknown.
          </p>
          <DescriptionList :items="validity" />
        </div>
      </SectionCard>

      <SectionCard title="Where it lives" description="The files, and where renewed copies go.">
        <DescriptionList :items="location" />
      </SectionCard>
      <template v-if="certificate.managed && !certificate.serves_app">
        <Button v-if="!changingDestination" variant="outline" @click="changingDestination = true">
          Change copy destination
        </Button>
        <DestinationWizard
          v-else
          :certificate="certificate"
          :remote-connections="workspace.remoteConnections.value"
          :submit="saveDestination"
          @close="changingDestination = false"
        />
      </template>

      <SectionCard title="Renewal">
        <div class="grid gap-5">
          <DescriptionList :items="renewal" />
          <div v-if="certificate.serves_app">
            <StatusBadge tone="brand">Serving Let's Renew</StatusBadge>
          </div>
        </div>
      </SectionCard>

      <SectionCard title="Domains" description="The names this certificate covers.">
        <ul v-if="certificate.domains.length" class="flex flex-wrap gap-2">
          <li v-for="domain in certificate.domains" :key="domain">
            <StatusBadge tone="neutral">{{ domain }}</StatusBadge>
          </li>
        </ul>
        <p v-else class="text-muted-foreground text-sm">
          Not recorded for certificates that were added to be watched.
        </p>
      </SectionCard>
    </div>

    <ConfirmDialog
      v-model:open="confirmOpen"
      :title="`Stop tracking ${certificate.name}?`"
      description="Let's Renew will no longer monitor or renew this certificate. The certificate files are not deleted."
      confirm-label="Stop tracking"
      destructive
      @confirm="remove"
    />
  </template>
  <Skeleton v-else-if="workspace.loading.value" class="h-64 w-full rounded-xl" />
  <EmptyState v-else :icon="ShieldQuestionMark">
    This certificate is not tracked, or it was removed.
    <template #action>
      <Button as-child size="sm" variant="outline">
        <RouterLink to="/certificates">Back to certificates</RouterLink>
      </Button>
    </template>
  </EmptyState>
</template>
