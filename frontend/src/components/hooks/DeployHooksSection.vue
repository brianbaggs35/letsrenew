<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { Pencil, Play, Plus, Trash2, TriangleAlert, Workflow } from "@lucide/vue";
import HookDialog from "@/components/hooks/HookDialog.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import ItemRow from "@/components/shared/ItemRow.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/composables/useSession";
import { injectWorkspace } from "@/composables/workspace-context";
import { formattedDate } from "@/lib/certificate-status";
import { hookSummary } from "@/lib/hooks";
import type { DeployHook } from "@/lib/types";

const props = defineProps<{ certificateId: string }>();

const workspace = injectWorkspace();
const hooks = ref<DeployHook[]>([]);
const loading = ref(true);
const loadError = ref("");
const editing = ref<DeployHook | null>(null);
const dialogOpen = ref(false);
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

async function run(hook: DeployHook) {
  running.value = hook.id;
  try {
    await workspace.runHook(hook.id);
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
  if (removing.value && (await workspace.removeHook(removing.value.id))) await load();
}
</script>

<template>
  <SectionCard
    title="After renewal"
    description="Hooks run, in order, after every issue and renewal: copy the files to another place, link to them, or reload a service over SSH."
  >
    <template #actions>
      <Button size="sm" variant="outline" @click="add">
        <Plus aria-hidden="true" />
        Add hook
      </Button>
    </template>
    <Skeleton v-if="loading" class="h-20 w-full rounded-lg" />
    <ul v-else-if="hooks.length" class="grid gap-3">
      <li v-for="hook in hooks" :key="hook.id">
        <ItemRow :title="hook.name" :subtitle="lastRun(hook)">
          <template #meta>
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
              :aria-label="`Remove ${hook.name}`"
              @click="askToRemove(hook)"
            >
              <Trash2 aria-hidden="true" />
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
      service after each renewal.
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
  <ConfirmDialog
    v-model:open="confirmOpen"
    :title="`Remove ${removing?.name ?? 'this hook'}?`"
    description="It will no longer run after renewals. Files it already delivered stay where they are."
    confirm-label="Remove hook"
    destructive
    @confirm="remove"
  />
</template>
