<script setup lang="ts">
import { ref, watch } from "vue";
import { ChevronLeft, Folder, File, LoaderCircle, ShieldCheck } from "@lucide/vue";
import { toast } from "vue-sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { errorMessage } from "@/composables/useSession";
import { useSshHold } from "@/composables/useSshHold";
import { formattedDate } from "@/lib/certificate-status";
import { parentDirectory } from "@/lib/destination";
import type { BrowseCertificateDetails, BrowseResult } from "@/lib/types";

const props = defineProps<{
  label: string;
  remoteConnectionId?: number;
  directoriesOnly?: boolean;
  purpose?: "certificate" | "deployment";
  /** Where to open when the field is still empty, such as the folder of the certificate. */
  startPath?: string;
  browse: (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose?: "certificate" | "deployment",
  ) => Promise<BrowseResult>;
}>();

const model = defineModel<string>({ required: true });
const open = ref(false);
const result = ref<BrowseResult | null>(null);
const loading = ref(false);
// What went wrong and where, kept on screen (a toast fades) with a button to try again.
const failure = ref<{ message: string; path: string } | null>(null);

function fetchDirectory(path: string) {
  return props.browse(
    path,
    props.remoteConnectionId ?? null,
    props.directoriesOnly ?? false,
    props.purpose ?? "certificate",
  );
}

async function loadDirectory(path = "") {
  loading.value = true;
  failure.value = null;
  try {
    result.value = await fetchDirectory(path);
  } catch (reason) {
    failure.value = { message: errorMessage(reason), path };
    toast.error(failure.value.message);
  } finally {
    loading.value = false;
  }
}

/** The folder to open in: the one the field already points into, else the suggested one. */
function startingFolder() {
  const current = model.value.trim();
  if (current) return props.directoriesOnly ? current : parentDirectory(current);
  return props.startPath ?? "";
}

// Opens where the field already points, so a key is chosen in the folder of its certificate and
// a folder is not browsed for twice. When that folder cannot be read (it may not exist yet), an
// empty path opens where certificates usually are: the mounted live directory, or the remote
// certificate directory from the settings.
async function openAtStart() {
  const start = startingFolder();
  if (start) {
    loading.value = true;
    failure.value = null;
    try {
      result.value = await fetchDirectory(start);
      return;
    } catch {
      // Fall through to the usual place.
    } finally {
      loading.value = false;
    }
  }
  await loadDirectory("");
}

useSshHold(() => (open.value ? (props.remoteConnectionId ?? null) : null));

watch(open, (isOpen) => {
  if (isOpen) void openAtStart();
});

function isExpired(details: BrowseCertificateDetails) {
  return new Date(details.expires_at).getTime() < Date.now();
}

function otherNames(details: BrowseCertificateDetails) {
  return details.domains.filter((domain) => domain !== details.common_name);
}

function choose(entry?: BrowseResult["entries"][number]) {
  if (entry?.is_directory) {
    void loadDirectory(entry.path);
    return;
  }
  model.value = entry ? entry.path : (result.value?.path ?? model.value);
  open.value = false;
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogTrigger as-child>
      <Button type="button" variant="outline" size="sm">Browse</Button>
    </DialogTrigger>
    <DialogContent class="max-h-[80vh] overflow-hidden sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>Browse {{ label }}</DialogTitle>
        <DialogDescription>
          Choose a folder or certificate file from the available machine.
        </DialogDescription>
      </DialogHeader>
      <div class="border rounded-md">
        <div class="flex items-center gap-2 border-b p-2">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            :disabled="loading || !result?.parent"
            @click="loadDirectory(result?.parent)"
          >
            <ChevronLeft class="size-4" />
            <span class="sr-only">Parent folder</span>
          </Button>
          <code class="min-w-0 flex-1 truncate text-xs">{{ result?.path || "Loading..." }}</code>
        </div>
        <div class="max-h-80 min-h-40 overflow-y-auto p-2">
          <div v-if="loading" class="flex h-36 flex-col items-center justify-center gap-2">
            <LoaderCircle class="size-5 animate-spin" />
            <p v-if="remoteConnectionId" class="text-muted-foreground text-xs">
              Connecting to the remote machine. A slow one can take up to a minute.
            </p>
          </div>
          <div
            v-else-if="failure"
            class="flex flex-col items-center gap-3 py-8 text-center"
            role="alert"
          >
            <p class="text-destructive text-sm break-words">{{ failure.message }}</p>
            <Button type="button" variant="outline" size="sm" @click="loadDirectory(failure.path)">
              Try again
            </Button>
          </div>
          <div v-else-if="result && result.entries.length" class="grid gap-1">
            <button
              v-for="entry in result.entries"
              :key="entry.path"
              type="button"
              class="hover:bg-accent flex w-full items-center gap-2 rounded-md px-3 py-2 text-left"
              @click="choose(entry)"
            >
              <Folder v-if="entry.is_directory" class="size-4 shrink-0" />
              <File v-else class="size-4 shrink-0" />
              <span class="min-w-0 flex-1">
                <span class="block truncate">{{ entry.name }}</span>
                <span
                  v-if="entry.details"
                  class="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs"
                  :title="entry.details.domains.join(', ')"
                >
                  <ShieldCheck class="text-muted-foreground size-3.5 shrink-0" aria-hidden="true" />
                  <span class="text-muted-foreground shrink-0">CN:</span>
                  <span class="min-w-0 truncate font-medium">{{ entry.details.common_name }}</span>
                  <span
                    v-if="otherNames(entry.details).length"
                    class="text-muted-foreground shrink-0"
                  >
                    +{{ otherNames(entry.details).length }} more
                  </span>
                </span>
                <span
                  v-if="entry.details"
                  class="mt-0.5 block truncate text-xs"
                  :class="isExpired(entry.details) ? 'text-destructive' : 'text-muted-foreground'"
                >
                  {{ isExpired(entry.details) ? "Expired" : "Expires" }}
                  {{ formattedDate(entry.details.expires_at) }}
                  <template v-if="entry.details.issuer"> · {{ entry.details.issuer }}</template>
                </span>
              </span>
            </button>
          </div>
          <p v-else class="text-muted-foreground py-12 text-center text-sm">
            This folder has no available items.
          </p>
        </div>
      </div>
      <DialogFooter v-if="directoriesOnly">
        <Button type="button" variant="secondary" :disabled="loading" @click="choose()">
          Choose this folder
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
