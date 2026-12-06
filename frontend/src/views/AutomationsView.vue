<script setup lang="ts">
import { computed, ref } from "vue";
import { Pause, Play, Plus, RefreshCw, Trash2 } from "@lucide/vue";
import DestinationWizard from "@/components/certificates/DestinationWizard.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHeader, TableRow } from "@/components/ui/table";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();
const automations = computed(() => workspace.automations.value);
const editingId = ref<string | null>(null);
const deletingId = ref<string | null>(null);
const deleteOpen = ref(false);
const editing = computed(
  () => automations.value.find((item) => item.id === editingId.value)?.certificate,
);
const deleting = computed(() => automations.value.find((item) => item.id === deletingId.value));

function saveWorkflow(body: unknown) {
  return editing.value
    ? workspace.changeDestination(editing.value.id, body)
    : Promise.resolve(false);
}

async function removeAutomation() {
  if (deleting.value) await workspace.removeAutomation(deleting.value.id);
  deletingId.value = null;
  deleteOpen.value = false;
}
</script>

<template>
  <PageBreadcrumb :items="[{ label: 'Automations' }]" />
  <PageHeader
    eyebrow="Automations"
    title="Automatic renewals and follow-up copies."
    description="Manage the renewal schedule and optional local or remote copy workflow for each certificate."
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
            <th
              scope="col"
              class="text-foreground h-10 px-2 text-left align-middle font-medium whitespace-nowrap"
            >
              Certificate
            </th>
            <th
              scope="col"
              class="text-foreground hidden h-10 px-2 text-left align-middle font-medium whitespace-nowrap md:table-cell"
            >
              Renewal
            </th>
            <th
              scope="col"
              class="text-foreground h-10 px-2 text-left align-middle font-medium whitespace-nowrap"
            >
              After renewal
            </th>
            <th
              scope="col"
              class="text-foreground h-10 px-2 text-right align-middle font-medium whitespace-nowrap"
            >
              <span class="sr-only">Actions</span>
            </th>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow v-for="automation in automations" :key="automation.id">
            <TableCell class="max-w-[14rem] min-w-0">
              <RouterLink
                :to="`/certificates/${automation.certificate_id}`"
                class="hover:text-primary block truncate font-medium underline-offset-4 hover:underline"
              >
                {{ automation.certificate.name }}
              </RouterLink>
              <p class="text-muted-foreground truncate text-xs">
                {{ automation.certificate.domains.join(", ") }}
              </p>
            </TableCell>
            <TableCell class="hidden md:table-cell">
              <StatusBadge :tone="automation.enabled ? 'success' : 'neutral'">
                {{ automation.enabled ? "Active" : "Paused" }}
              </StatusBadge>
              <p v-if="automation.enabled" class="text-muted-foreground mt-1 text-xs">
                At {{ workspace.settings.value.renew_before_days }} days before expiry
              </p>
            </TableCell>
            <TableCell class="max-w-[16rem] truncate text-sm">
              <template v-if="automation.certificate.serves_app"
                >Used for Let's Renew HTTPS</template
              >
              <template v-else-if="automation.certificate.location === 'remote'">
                Remote: {{ automation.certificate.remote_connection_name }} ·
                {{ automation.certificate.remote_deploy_path }}
              </template>
              <template v-else-if="automation.certificate.deploy_path">
                Local: {{ automation.certificate.deploy_path }}
              </template>
              <span v-else class="text-muted-foreground">No copy workflow</span>
            </TableCell>
            <TableCell class="text-right">
              <div class="flex flex-wrap justify-end gap-2">
                <Button as-child variant="outline" size="sm">
                  <RouterLink
                    :to="`/automations/${automation.id}`"
                    :aria-label="`Manage automation for ${automation.certificate.name}`"
                  >
                    Manage
                  </RouterLink>
                </Button>
                <Button
                  v-if="!automation.certificate.serves_app"
                  variant="outline"
                  size="sm"
                  :aria-label="`Configure workflow for ${automation.certificate.name}`"
                  @click="editingId = automation.id"
                >
                  Configure workflow
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  :aria-label="`${automation.enabled ? 'Pause' : 'Resume'} ${automation.certificate.name}`"
                  @click="workspace.updateAutomation(automation.id, !automation.enabled)"
                >
                  <component :is="automation.enabled ? Pause : Play" aria-hidden="true" />
                  {{ automation.enabled ? "Pause" : "Resume" }}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  :aria-label="`Remove automation for ${automation.certificate.name}`"
                  @click="
                    deletingId = automation.id;
                    deleteOpen = true;
                  "
                >
                  <Trash2 aria-hidden="true" />
                  Remove
                </Button>
              </div>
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
        :browse-files="workspace.browseFiles"
        @close="editingId = null"
      />
    </div>
  </SectionCard>
  <ConfirmDialog
    v-model:open="deleteOpen"
    :title="`Remove automation for ${deleting?.certificate.name ?? 'this certificate'}?`"
    description="Automatic renewal will stop, but the certificate and its files will remain tracked."
    confirm-label="Remove automation"
    destructive
    @confirm="removeAutomation"
  />
</template>
