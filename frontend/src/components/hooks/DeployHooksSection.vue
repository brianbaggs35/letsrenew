<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { Link2, Pencil, Play, Plus, Unlink, TriangleAlert, Workflow } from "@lucide/vue";
import HookDialog from "@/components/hooks/HookDialog.vue";
import UseHookDialog from "@/components/hooks/UseHookDialog.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import ItemRow from "@/components/shared/ItemRow.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/composables/useSession";
import { injectWorkspace } from "@/composables/workspace-context";
import { formattedDate } from "@/lib/certificate-status";
import { hookSummary } from "@/lib/hooks";
import type { DeployHook, SharedHook } from "@/lib/types";

const props = defineProps<{ certificateId: string }>();

const workspace = injectWorkspace();
const hooks = ref<DeployHook[]>([]);
const loading = ref(true);
const loadError = ref("");
const editing = ref<DeployHook | null>(null);
const dialogOpen = ref(false);
const useOpen = ref(false);
const removing = ref<DeployHook | null>(null);
const confirmOpen = ref(false);
const running = ref<number | null>(null);
// Each load gets a number, so a slow answer for an earlier certificate can't replace a newer one.
let latestLoad = 0;

async function load() {
  const request = ++latestLoad;
  loading.value = true;
  try {
    const found = await workspace.listHooks(props.certificateId);
    if (request !== latestLoad) return;
    hooks.value = found;
    loadError.value = "";
  } catch (reason) {
    if (request !== latestLoad) return;
    hooks.value = [];
    loadError.value = errorMessage(reason);
  }
  loading.value = false;
}

onMounted(load);
watch(() => props.certificateId, load);

function statusTone(hook: DeployHook) {
  if (hook.last_status === "ok") return "success";
  return hook.last_status === "failed" ? "danger" : "neutral";
}

function statusLabel(hook: DeployHook) {
  if (!hook.enabled) return "Paused";
  if (hook.last_status === "ok") return "Worked";
  return hook.last_status === "failed" ? "Failed" : "Not run yet";
}
const lastRun = (hook: DeployHook) =>
  hook.last_run_at
    ? `Last run ${formattedDate(hook.last_run_at)}: ${hook.last_detail ?? ""}`
    : hookSummary(hook);
const sharing = (hook: DeployHook) =>
  hook.other_certificates === 1
    ? "Shared with 1 other certificate"
    : `Shared with ${hook.other_certificates} other certificates`;

function add() {
  editing.value = null;
  dialogOpen.value = true;
}

function edit(hook: DeployHook) {
  editing.value = hook;
  dialogOpen.value = true;
}

async function save(body: unknown) {
  const saved = await workspace.saveHook(props.certificateId, editing.value?.id ?? null, body);
  if (saved) await load();
  return saved;
}

async function useExisting(hook: SharedHook) {
  const used = await workspace.useHook(props.certificateId, hook.id);
  if (used) await load();
  return used;
}

async function run(hook: DeployHook) {
  running.value = hook.id;
  try {
    await workspace.runHook(props.certificateId, hook.id);
    await load();
  } finally {
    running.value = null;
  }
}

function askToRemove(hook: DeployHook) {
  removing.value = hook;
  confirmOpen.value = true;
}

async function remove() {
  if (removing.value && (await workspace.stopUsingHook(props.certificateId, removing.value.id))) {
    await load();
  }
}
</script>

<template>
  <SectionCard
    title="After renewal"
    description="Hooks run, in order, after every issue and renewal: copy the files to another place, link to them, or reload a service over SSH. A hook can be used by several certificates."
  >
    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button size="sm" variant="outline" @click="useOpen = true">
          <Link2 aria-hidden="true" />
          Use a hook
        </Button>
        <Button size="sm" variant="outline" @click="add">
          <Plus aria-hidden="true" />
          Add hook
        </Button>
      </div>
    </template>
    <Skeleton v-if="loading" class="h-20 w-full rounded-lg" />
    <ul v-else-if="hooks.length" class="grid gap-3">
      <li v-for="hook in hooks" :key="hook.id">
        <ItemRow :title="hook.name" :subtitle="lastRun(hook)">
          <template #meta>
            <Badge v-if="hook.other_certificates > 0" variant="secondary">
              {{ sharing(hook) }}
            </Badge>
            <StatusBadge :tone="statusTone(hook)">{{ statusLabel(hook) }}</StatusBadge>
          </template>
          <template #actions>
            <Button
              size="icon"
              variant="ghost"
              :disabled="running === hook.id"
              :aria-label="`Run ${hook.name} now`"
              @click="run(hook)"
            >
              <Play aria-hidden="true" />
            </Button>
            <Button
              size="icon"
              variant="ghost"
              :aria-label="`Change ${hook.name}`"
              @click="edit(hook)"
            >
              <Pencil aria-hidden="true" />
            </Button>
            <Button
              size="icon"
              variant="ghost"
              :aria-label="`Stop using ${hook.name}`"
              @click="askToRemove(hook)"
            >
              <Unlink aria-hidden="true" />
            </Button>
          </template>
        </ItemRow>
      </li>
    </ul>
    <EmptyState v-else-if="loadError" :icon="TriangleAlert">
      The hooks could not be loaded: {{ loadError }}
      <template #action>
        <Button size="sm" variant="outline" @click="load">Try again</Button>
      </template>
    </EmptyState>
    <EmptyState v-else :icon="Workflow">
      No hooks yet. Add one to copy renewed files somewhere else, link them into place, or reload a
      service after each renewal, or use one you already made.
    </EmptyState>
  </SectionCard>

  <HookDialog
    v-model:open="dialogOpen"
    :hook="editing"
    :remote-connections="workspace.remoteConnections.value"
    :allow-commands="workspace.settings.value.allow_remote_commands"
    :submit="save"
    :browse-files="workspace.browseFiles"
  />
  <UseHookDialog
    v-model:open="useOpen"
    :used-ids="hooks.map((hook) => hook.id)"
    :load="workspace.listAllHooks"
    :use="useExisting"
  />
  <ConfirmDialog
    v-model:open="confirmOpen"
    :title="`Stop using ${removing?.name ?? 'this hook'}?`"
    description="It will no longer run for this certificate after renewals. The hook stays for any other certificate that uses it (delete it on the Hooks page), and files it already delivered stay where they are."
    confirm-label="Stop using hook"
    destructive
    @confirm="remove"
  />
</template>
