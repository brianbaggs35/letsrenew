<script setup lang="ts">
import { computed, ref } from "vue";
import { Plus, RefreshCw } from "@lucide/vue";
import DestinationWizard from "@/components/certificates/DestinationWizard.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();
const automations = computed(() => workspace.certificates.value.filter((item) => item.managed));
const editingId = ref<number | null>(null);
const editing = computed(() => automations.value.find((item) => item.id === editingId.value));

function saveWorkflow(body: unknown) {
  return editing.value
    ? workspace.changeDestination(editing.value.id, body)
    : Promise.resolve(false);
}
</script>

<template>
  <PageBreadcrumb :items="[{ label: 'Automations' }]" />
  <PageHeader
    eyebrow="Automations"
    title="Automatic renewals and follow-up copies."
    description="Managed certificates renew automatically as they approach expiry. Configure one optional local or remote copy workflow to run after each renewal."
  >
    <template #actions>
      <Button as-child>
        <RouterLink to="/automations/new"><Plus aria-hidden="true" />New automation</RouterLink>
      </Button>
    </template>
  </PageHeader>

  <SectionCard title="Renewal automations">
    <Skeleton
      v-if="workspace.loading.value && !workspace.certificates.value.length"
      class="h-64 w-full rounded-lg"
    />
    <EmptyState v-else-if="!automations.length" :icon="RefreshCw">
      No renewal automations yet. Create one to issue a managed certificate and renew it
      automatically.
      <template #action>
        <Button as-child size="sm">
          <RouterLink to="/automations/new">Create an automation</RouterLink>
        </Button>
      </template>
    </EmptyState>
    <div v-else class="grid gap-5">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Certificate</TableHead>
            <TableHead class="hidden md:table-cell">Renewal</TableHead>
            <TableHead>After renewal</TableHead>
            <TableHead class="text-right"><span class="sr-only">Actions</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow v-for="automation in automations" :key="automation.id">
            <TableCell class="max-w-[14rem] min-w-0">
              <RouterLink
                :to="`/certificates/${automation.id}`"
                class="hover:text-primary block truncate font-medium underline-offset-4 hover:underline"
              >
                {{ automation.name }}
              </RouterLink>
              <p class="text-muted-foreground truncate text-xs">
                {{ automation.domains.join(", ") }}
              </p>
            </TableCell>
            <TableCell class="hidden md:table-cell">
              <StatusBadge tone="success">Automatic</StatusBadge>
              <p class="text-muted-foreground mt-1 text-xs">
                At {{ workspace.settings.value.renew_before_days }} days before expiry
              </p>
            </TableCell>
            <TableCell class="max-w-[16rem] truncate text-sm">
              <template v-if="automation.serves_app">Used for Let's Renew HTTPS</template>
              <template v-else-if="automation.location === 'remote'">
                Remote: {{ automation.remote_connection_name }} ·
                {{ automation.remote_deploy_path }}
              </template>
              <template v-else-if="automation.deploy_path">
                Local: {{ automation.deploy_path }}
              </template>
              <span v-else class="text-muted-foreground">No copy workflow</span>
            </TableCell>
            <TableCell class="text-right">
              <Button
                v-if="!automation.serves_app"
                variant="outline"
                size="sm"
                :aria-label="`Configure workflow for ${automation.name}`"
                @click="editingId = automation.id"
              >
                Configure workflow
              </Button>
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
      <DestinationWizard
        v-if="editing"
        :key="editing.id"
        :certificate="editing"
        :remote-connections="workspace.remoteConnections.value"
        :submit="saveWorkflow"
        @close="editingId = null"
      />
    </div>
  </SectionCard>
</template>
