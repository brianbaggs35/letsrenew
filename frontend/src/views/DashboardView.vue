<script setup lang="ts">
import { computed } from "vue";
import { Plus, TriangleAlert } from "@lucide/vue";
import ExpiryList from "@/components/dashboard/ExpiryList.vue";
import GettingStarted from "@/components/dashboard/GettingStarted.vue";
import HealthSummary from "@/components/dashboard/HealthSummary.vue";
import StatsOverview from "@/components/layout/StatsOverview.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { certificateStatus } from "@/lib/certificate-status";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();

const needAttention = computed(
  () =>
    workspace.certificates.value.filter((certificate) =>
      ["expired", "expiring", "unavailable"].includes(certificateStatus(certificate).key),
    ).length,
);
</script>

<template>
  <PageHeader
    eyebrow="Dashboard"
    title="Your certificates at a glance."
    description="What is about to expire, what needs a look, and what Let's Renew is taking care of."
  >
    <template #actions>
      <Button as-child>
        <RouterLink to="/certificates/new"><Plus aria-hidden="true" />New certificate</RouterLink>
      </Button>
    </template>
  </PageHeader>

  <Alert v-if="needAttention" role="status">
    <TriangleAlert aria-hidden="true" />
    <AlertTitle>
      {{ needAttention }}
      {{ needAttention === 1 ? "certificate needs" : "certificates need" }} attention
    </AlertTitle>
    <AlertDescription>
      Some are expired, expiring within 30 days, or can't be read.
      <RouterLink to="/certificates" class="text-foreground underline underline-offset-4">
        Review them
      </RouterLink>
    </AlertDescription>
  </Alert>

  <StatsOverview :certificates="workspace.certificates.value" :loading="workspace.loading.value" />
  <GettingStarted
    :certificates="workspace.certificates.value"
    :providers="workspace.providers.value"
    :settings="workspace.settings.value"
  />
  <div class="grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
    <ExpiryList :certificates="workspace.certificates.value" />
    <HealthSummary
      :certificates="workspace.certificates.value"
      :settings="workspace.settings.value"
    />
  </div>
</template>
