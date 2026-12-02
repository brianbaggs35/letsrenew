<script setup lang="ts">
import { computed } from "vue";
import { ShieldQuestionMark } from "@lucide/vue";
import RenewWizard from "@/components/certificates/RenewWizard.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();

// Only managed certificates renew themselves through Let's Renew, so only they can be renewed here.
const managed = computed(() => workspace.certificates.value.filter((item) => item.managed));
</script>

<template>
  <PageBreadcrumb
    :items="[{ label: 'Certificates', to: '/certificates' }, { label: 'Renew several' }]"
  />
  <PageHeader
    eyebrow="Renew"
    title="Renew several certificates at once."
    description="Pick managed certificates and the DNS provider that verifies them. Each one is renewed on its own, so a failure does not stop the rest."
  />
  <Skeleton v-if="workspace.loading.value && !managed.length" class="h-64 w-full rounded-lg" />
  <RenewWizard
    v-else-if="managed.length"
    :certificates="managed"
    :providers="workspace.providers.value"
    :submit="workspace.renewMany"
  />
  <EmptyState v-else :icon="ShieldQuestionMark">
    No managed certificates yet. Issue one with Let's Encrypt and Let's Renew keeps renewing it.
    <template #action>
      <Button as-child variant="outline" class="mt-3">
        <RouterLink to="/certificates/new">Issue a certificate</RouterLink>
      </Button>
    </template>
  </EmptyState>
</template>
