<script setup lang="ts">
import { computed, ref, useId } from "vue";
import { FolderSearch, LoaderCircle } from "@lucide/vue";
import FilePicker from "@/components/certificates/FilePicker.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import FormField from "@/components/shared/FormField.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { formattedDate } from "@/lib/certificate-status";
import type {
  BrowseResult,
  CertificateAdoption,
  CertificateLocation,
  DiscoveredCertificate,
  DiscoveryResult,
  ImportOutcome,
  RemoteConnection,
} from "@/lib/types";

const props = defineProps<{
  remoteConnections: RemoteConnection[];
  discover: (body: unknown) => Promise<DiscoveryResult | null>;
  importMany: (certificates: unknown[]) => Promise<ImportOutcome[] | null>;
  browseFiles: (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose?: "certificate" | "deployment",
  ) => Promise<BrowseResult>;
}>();
const emit = defineEmits<{ adopt: [certificate: CertificateAdoption]; tracked: [] }>();

const open = ref(false);
const location = ref<CertificateLocation>("local");
const connectionId = ref(0);
const path = ref("");
const scanning = ref(false);
const tracking = ref(false);
const result = ref<DiscoveryResult | null>(null);
const selected = ref<string[]>([]);
const selectAllId = useId();
// Each scan gets a number, so a slow answer can't replace the result of a newer scan.
let latestScan = 0;

const remote = computed(() => location.value === "remote");
const allSelected = computed(
  () =>
    !!result.value?.certificates.length &&
    selected.value.length === result.value.certificates.length,
);

function forgetResult() {
  latestScan += 1;
  result.value = null;
  selected.value = [];
  scanning.value = false;
}

async function scan() {
  if (remote.value && !connectionId.value) return;
  const scanNumber = ++latestScan;
  scanning.value = true;
  const found = await props.discover({
    path: path.value.trim(),
    location: location.value,
    remote_connection_id: remote.value ? connectionId.value : null,
  });
  if (scanNumber !== latestScan) return;
  scanning.value = false;
  result.value = found;
  selected.value = found ? found.certificates.map((item) => item.cert_path) : [];
}

function toggle(certPath: string, checked: boolean) {
  selected.value = checked
    ? [...selected.value, certPath]
    : selected.value.filter((item) => item !== certPath);
}

function toggleAll(checked: boolean) {
  selected.value = checked && result.value ? result.value.certificates.map((i) => i.cert_path) : [];
}

const safeName = (name: string) => name.replace(/[^a-zA-Z0-9.-]/g, "-");

async function trackSelected() {
  if (!result.value) return;
  tracking.value = true;
  try {
    const chosen = result.value.certificates.filter((item) =>
      selected.value.includes(item.cert_path),
    );
    const outcomes = await props.importMany(
      chosen.map((item) => ({
        name: item.name,
        cert_path: item.cert_path,
        key_path: remote.value ? null : item.key_path,
        location: location.value,
        remote_connection_id: remote.value ? connectionId.value : null,
      })),
    );
    if (outcomes?.every((outcome) => outcome.status === "imported")) {
      open.value = false;
      emit("tracked");
    }
  } finally {
    tracking.value = false;
  }
}

function adopt(item: DiscoveredCertificate) {
  open.value = false;
  emit("adopt", {
    name: safeName(item.name),
    domains: item.domains,
    issued_at: item.issued_at,
    expires_at: item.expires_at,
    issuer: item.issuer,
    location: location.value,
    remote_connection_id: remote.value ? connectionId.value : null,
  });
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogTrigger as-child>
      <Button type="button" variant="outline" class="w-full">
        <FolderSearch aria-hidden="true" />
        Scan a folder for certificates
      </Button>
    </DialogTrigger>
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle>Find existing certificates</DialogTitle>
        <DialogDescription>
          Scan a folder, such as Certbot's <code class="font-mono">/etc/letsencrypt/live</code>, on
          this machine or a remote one. Every certificate found can be tracked or adopted at once.
        </DialogDescription>
      </DialogHeader>
      <form class="grid gap-4" @submit.prevent="scan">
        <FormField v-slot="{ id, label }" label="Where the certificates are">
          <NativeSelect
            :id="id"
            v-model="location"
            :aria-label="label"
            class="w-full"
            @change="forgetResult"
          >
            <NativeSelectOption value="local">
              This machine: the folder mounted at /certificates
            </NativeSelectOption>
            <NativeSelectOption value="remote">Another machine over SSH</NativeSelectOption>
          </NativeSelect>
        </FormField>
        <FormField
          v-if="remote"
          v-slot="{ id, label }"
          label="Remote connection"
          :description="
            remoteConnections.length
              ? 'Test the connection under Settings first so its host key is trusted.'
              : 'Add a remote connection under Settings first.'
          "
        >
          <NativeSelect
            :id="id"
            v-model="connectionId"
            :aria-label="label"
            class="w-full"
            @change="forgetResult"
          >
            <NativeSelectOption :value="0" disabled>Select connection</NativeSelectOption>
            <NativeSelectOption
              v-for="connection in remoteConnections"
              :key="connection.id"
              :value="connection.id"
              :disabled="!connection.host_key_fingerprint"
            >
              {{ connection.name }}{{ connection.host_key_fingerprint ? "" : " (not tested yet)" }}
            </NativeSelectOption>
          </NativeSelect>
        </FormField>
        <FormField
          v-slot="{ id, label }"
          label="Folder"
          optional
          description="Leave empty to start where certificates usually are. Pointing at a Certbot folder (one with a live directory) scans its live directory."
        >
          <div class="flex gap-2">
            <Input
              :id="id"
              v-model="path"
              :aria-label="label"
              placeholder="/etc/letsencrypt/live"
              class="min-w-0 flex-1"
              @input="forgetResult"
            />
            <FilePicker
              v-model="path"
              label="folder to scan"
              directories-only
              :remote-connection-id="remote ? connectionId || undefined : undefined"
              :browse="browseFiles"
            />
          </div>
        </FormField>
        <Button type="submit" :disabled="scanning || (remote && !connectionId)" class="w-fit">
          <LoaderCircle v-if="scanning" class="animate-spin" aria-hidden="true" />
          {{ scanning ? "Scanning…" : "Scan" }}
        </Button>
      </form>

      <section v-if="result" class="grid gap-3" aria-label="Certificates found">
        <p class="text-muted-foreground text-sm">
          Scanned <code class="font-mono">{{ result.path }}</code>
        </p>
        <EmptyState v-if="!result.certificates.length" :icon="FolderSearch">
          No certificates found there. Try a different folder.
        </EmptyState>
        <template v-else>
          <div class="flex items-center gap-2 text-sm font-medium">
            <Checkbox
              :id="selectAllId"
              :model-value="allSelected"
              @update:model-value="toggleAll(Boolean($event))"
            />
            <Label :for="selectAllId"> Select all, {{ result.certificates.length }} found </Label>
          </div>
          <ul class="grid gap-2">
            <li
              v-for="item in result.certificates"
              :key="item.cert_path"
              class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border p-3"
            >
              <Checkbox
                :model-value="selected.includes(item.cert_path)"
                :aria-label="`Track ${item.name}`"
                @update:model-value="toggle(item.cert_path, Boolean($event))"
              />
              <div class="min-w-0 flex-1 basis-48">
                <p class="truncate font-medium">{{ item.name }}</p>
                <p class="text-muted-foreground truncate text-sm">
                  {{ item.domains.join(", ") || "No names recorded" }} · expires
                  {{ formattedDate(item.expires_at) }}
                </p>
              </div>
              <StatusBadge :tone="item.key_path ? 'success' : 'neutral'">
                {{ item.key_path ? "Key found" : "No key" }}
              </StatusBadge>
              <Button type="button" size="sm" variant="outline" @click="adopt(item)">
                Set up renewal
              </Button>
            </li>
          </ul>
        </template>
      </section>
      <DialogFooter v-if="result?.certificates.length">
        <Button type="button" :disabled="!selected.length || tracking" @click="trackSelected">
          <LoaderCircle v-if="tracking" class="animate-spin" aria-hidden="true" />
          Track {{ selected.length }} selected
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
