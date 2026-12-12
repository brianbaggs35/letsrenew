<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Pencil, Plus, TriangleAlert, Trash2, Users, Workflow } from "@lucide/vue";
import HookCertificatesDialog from "@/components/hooks/HookCertificatesDialog.vue";
import HookDialog from "@/components/hooks/HookDialog.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/composables/useSession";
import { injectWorkspace } from "@/composables/workspace-context";
import { hookKindLabels, hookSummary } from "@/lib/hooks";
import type { SharedHook } from "@/lib/types";

const workspace = injectWorkspace();
const hooks = ref<SharedHook[]>([]);
const loading = ref(true);
const loadError = ref("");
const editing = ref<SharedHook | null>(null);
const dialogOpen = ref(false);
const choosing = ref<SharedHook | null>(null);
const certificatesOpen = ref(false);
const removing = ref<SharedHook | null>(null);
const confirmOpen = ref(false);

async function load() {
  try {
    hooks.value = await workspace.listAllHooks();
    loadError.value = "";
  } catch (reason) {
    hooks.value = [];
    loadError.value = errorMessage(reason);
  }
  loading.value = false;
}

onMounted(load);

function add() {
  editing.value = null;
  dialogOpen.value = true;
}

function edit(hook: SharedHook) {
  editing.value = hook;
  dialogOpen.value = true;
}

function chooseCertificates(hook: SharedHook) {
  choosing.value = hook;
  certificatesOpen.value = true;
}

async function save(body: unknown) {
  if (editing.value) {
    const saved = await workspace.saveHook("", editing.value.id, body);
    if (saved) await load();
    return saved;
  }
  const created = await workspace.createHook(body);
  if (!created) return false;
  await load();
  // A new hook does nothing until a certificate uses it, so ask which ones straight away.
  chooseCertificates(hooks.value.find((hook) => hook.id === created.id) ?? created);
  return true;
}

async function saveCertificates(certificateIds: string[]) {
  const saved = choosing.value
    ? await workspace.setHookCertificates(choosing.value.id, certificateIds)
    : false;
  if (saved) await load();
  return saved;
}

function askToRemove(hook: SharedHook) {
  removing.value = hook;
  confirmOpen.value = true;
}

async function remove() {
  if (removing.value && (await workspace.removeHook(removing.value.id))) await load();
}
</script>

<template>
  <PageBreadcrumb :items="[{ label: 'Hooks' }]" />
  <PageHeader
    eyebrow="Hooks"
    title="Steps that run after a certificate renews."
    description="Make a hook once, then use it on as many certificates as you like: copy the renewed files to another place, link to them, or reload a service over SSH."
  >
    <template #actions>
      <Button @click="add">
        <Plus aria-hidden="true" />
        New hook
      </Button>
    </template>
  </PageHeader>

  <SectionCard title="Your hooks">
    <Skeleton v-if="loading" class="h-40 w-full rounded-lg" />
    <ul v-else-if="hooks.length" class="grid gap-3">
      <li v-for="hook in hooks" :key="hook.id">
        <article class="grid gap-3 rounded-lg border p-4">
          <div class="flex flex-wrap items-start gap-x-4 gap-y-3">
            <div class="min-w-0 flex-1 basis-56">
              <div class="flex flex-wrap items-center gap-2">
                <p class="truncate font-medium">{{ hook.name }}</p>
                <Badge variant="secondary">{{ hookKindLabels[hook.kind] }}</Badge>
                <StatusBadge :tone="hook.enabled ? 'success' : 'neutral'">
                  {{ hook.enabled ? "Runs after renewals" : "Paused" }}
                </StatusBadge>
              </div>
              <p class="text-muted-foreground mt-1 text-sm break-words">{{ hookSummary(hook) }}</p>
            </div>
            <div class="ml-auto flex items-center gap-1">
              <Button
                size="icon"
                variant="ghost"
                :aria-label="`Choose the certificates that use ${hook.name}`"
                @click="chooseCertificates(hook)"
              >
                <Users aria-hidden="true" />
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
                :aria-label="`Delete ${hook.name}`"
                @click="askToRemove(hook)"
              >
                <Trash2 aria-hidden="true" />
              </Button>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2 text-sm">
            <span class="text-muted-foreground">Used by</span>
            <template v-if="hook.certificates.length">
              <RouterLink
                v-for="certificate in hook.certificates"
                :key="certificate.id"
                :to="`/certificates/${certificate.id}`"
                class="hover:bg-accent rounded-md border px-2 py-0.5 text-xs font-medium"
              >
                {{ certificate.name }}
              </RouterLink>
            </template>
            <button
              v-else
              type="button"
              class="text-primary text-xs font-medium underline-offset-4 hover:underline"
              @click="chooseCertificates(hook)"
            >
              No certificate yet. Choose some
            </button>
          </div>
        </article>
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
      service after each renewal, then use it on any of your certificates.
      <template #action>
        <Button size="sm" @click="add">Add a hook</Button>
      </template>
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
  <HookCertificatesDialog
    v-model:open="certificatesOpen"
    :hook="choosing"
    :certificates="workspace.certificates.value"
    :submit="saveCertificates"
  />
  <ConfirmDialog
    v-model:open="confirmOpen"
    :title="`Delete ${removing?.name ?? 'this hook'}?`"
    :description="
      removing?.certificates.length
        ? `It will stop running for ${removing.certificates.length === 1 ? '1 certificate' : `${removing.certificates.length} certificates`}. Files it already delivered stay where they are.`
        : 'Files it already delivered stay where they are.'
    "
    confirm-label="Delete hook"
    destructive
    @confirm="remove"
  />
</template>
