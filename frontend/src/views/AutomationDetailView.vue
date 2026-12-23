<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Pause, Play, RefreshCw, ShieldCheck, Trash2, Workflow } from "@lucide/vue";
import RecentActivity from "@/components/automations/RecentActivity.vue";
import DestinationWizard from "@/components/certificates/DestinationWizard.vue";
import DeployHooksSection from "@/components/hooks/DeployHooksSection.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { injectWorkspace } from "@/composables/workspace-context";
import { certificateStatus, formattedDate } from "@/lib/certificate-status";
import { certificateLocation } from "@/lib/certificate-detail";

const workspace = injectWorkspace();
const route = useRoute();
const router = useRouter();

const automation = computed(() =>
  workspace.automations.value.find((item) => item.id === route.params.id),
);
const certificate = computed(() => automation.value?.certificate);
const status = computed(() => (certificate.value ? certificateStatus(certificate.value) : null));
const provider = computed(
  () =>
    workspace.providers.value.find((item) => item.id === certificate.value?.provider_id)?.name ??
    null,
);
const changingDestination = ref(false);
const confirmOpen = ref(false);

function timeLeft(days: number | null) {
  if (days === null) return null;
  const unit = days === 1 ? "day" : "days";
  return `${days} ${unit}`;
}

const schedule = computed(() => {
  if (!automation.value || !certificate.value) return [];
  const days = certificate.value.days_left;
  return [
    {
      label: "Status",
      value: automation.value.enabled ? "Active" : "Paused: no renewal is scheduled",
    },
    {
      label: "Renews when",
      value: automation.value.enabled
        ? `${workspace.settings.value.renew_before_days} days or fewer are left`
        : null,
    },
    { label: "Expires", value: formattedDate(certificate.value.expires_at) },
    {
      label: "Time left",
      value: timeLeft(days),
    },
    { label: "DNS provider", value: provider.value },
    { label: "Automation created", value: formattedDate(automation.value.created_at) },
  ];
});
const destination = computed(() =>
  certificateLocation(certificate.value).filter(
    (item) =>
      item.label === "Type" || item.label === "Connection" || item.label.startsWith("Copied to"),
  ),
);

function saveDestination(body: unknown) {
  return certificate.value
    ? workspace.changeDestination(certificate.value.id, body)
    : Promise.resolve(false);
}

async function remove() {
  if (automation.value && (await workspace.removeAutomation(automation.value.id))) {
    await router.push("/automations");
  }
}
</script>

<template>
  <PageBreadcrumb
    :items="[
      { label: 'Automations', to: '/automations' },
      { label: certificate?.name ?? 'Automation' },
    ]"
  />

  <template v-if="automation && certificate && status">
    <PageHeader
      eyebrow="Automation"
      :title="certificate.name"
      :description="certificate.domains.join(', ') || undefined"
    >
      <template #actions>
        <StatusBadge :tone="automation.enabled ? 'success' : 'neutral'">
          {{ automation.enabled ? "Active" : "Paused" }}
        </StatusBadge>
        <Button variant="outline" @click="workspace.renew(certificate.id)">
          <RefreshCw aria-hidden="true" />
          {{ certificate.pending_issue ? "Issue now" : "Renew now" }}
        </Button>
        <Button
          variant="outline"
          @click="workspace.updateAutomation(automation.id, !automation.enabled)"
        >
          <component :is="automation.enabled ? Pause : Play" aria-hidden="true" />
          {{ automation.enabled ? "Pause automation" : "Resume automation" }}
        </Button>
        <Button as-child variant="outline">
          <RouterLink :to="`/certificates/${certificate.id}`">
            <ShieldCheck aria-hidden="true" />
            Open certificate
          </RouterLink>
        </Button>
        <Button variant="outline" @click="confirmOpen = true">
          <Trash2 aria-hidden="true" />
          Remove automation
        </Button>
      </template>
    </PageHeader>

    <div class="grid items-start gap-6 lg:grid-cols-2">
      <SectionCard
        title="Schedule"
        description="When this certificate renews. Renewals are checked every six hours."
      >
        <DescriptionList :items="schedule" />
      </SectionCard>

      <SectionCard
        title="Copy destination"
        description="Where each renewed certificate is copied before the hooks run."
      >
        <div class="grid gap-5">
          <p v-if="certificate.serves_app" class="text-sm">
            <StatusBadge tone="brand">Serving Let's Renew</StatusBadge>
            This certificate is deployed to Let's Renew's own HTTPS, so its destination is fixed.
          </p>
          <template v-else>
            <DescriptionList :items="destination" />
            <div>
              <Button
                variant="outline"
                size="sm"
                :disabled="changingDestination"
                @click="changingDestination = true"
              >
                <Workflow aria-hidden="true" />
                Change copy destination
              </Button>
            </div>
          </template>
        </div>
      </SectionCard>

      <DestinationWizard
        v-if="changingDestination && !certificate.serves_app"
        class="lg:col-span-2"
        :certificate="certificate"
        :remote-connections="workspace.remoteConnections.value"
        :submit="saveDestination"
        :browse-files="workspace.browseFiles"
        @close="changingDestination = false"
      />

      <DeployHooksSection :certificate-id="certificate.id" />
      <RecentActivity :certificate-name="certificate.name" />
    </div>

    <ConfirmDialog
      v-model:open="confirmOpen"
      :title="`Remove automation for ${certificate.name}?`"
      description="Automatic renewal will stop, but the certificate and its files will remain tracked."
      confirm-label="Remove automation"
      destructive
      @confirm="remove"
    />
  </template>
  <Skeleton v-else-if="workspace.loading.value" class="h-64 w-full rounded-xl" />
  <EmptyState v-else :icon="RefreshCw">
    This automation doesn't exist or was removed.
    <template #action>
      <Button as-child size="sm" variant="outline">
        <RouterLink to="/automations">Back to automations</RouterLink>
      </Button>
    </template>
  </EmptyState>
</template>
