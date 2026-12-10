<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Pencil, PlugZap, Server, ShieldOff, Trash2 } from "@lucide/vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import FormField from "@/components/shared/FormField.vue";
import ItemRow from "@/components/shared/ItemRow.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import { injectWorkspace } from "@/composables/workspace-context";
import type { HostKeyPrompt, KeyFiles, RemoteConnection } from "@/lib/types";

const workspace = injectWorkspace();

const blank = () => ({
  name: "",
  host: "",
  port: 22,
  username: "",
  auth_method: "key" as "key" | "password",
  password: "",
  private_key: "",
  passphrase: "",
  key_path: "",
});
const form = ref(blank());
const editing = ref<RemoteConnection | null>(null);
const removing = ref<RemoteConnection | null>(null);
const confirmOpen = ref(false);
// A machine's host key has to be confirmed by a person the first time it is seen.
const trusting = ref<{ connection: RemoteConnection; prompt: HostKeyPrompt } | null>(null);
const trustOpen = ref(false);
const testing = ref<number | null>(null);
// The private keys that the container can see; a key file has to be one of them.
const keyFiles = ref<KeyFiles>({ directory: "/ssh-keys", files: [], encrypted: [] });

async function findKeyFiles() {
  try {
    keyFiles.value = await workspace.session.api<KeyFiles>("/api/ssh-keys");
  } catch {
    // The list only helps choosing; without it a key can still be pasted.
    keyFiles.value = { ...keyFiles.value, files: [], encrypted: [] };
  }
}

onMounted(findKeyFiles);

// A path saved earlier stays selectable, so editing a connection never drops it silently.
const keyFileChoices = computed(() => {
  const current = form.value.key_path;
  return current && !keyFiles.value.files.includes(current)
    ? [...keyFiles.value.files, current]
    : keyFiles.value.files;
});
const keyFileHint = computed(() =>
  keyFiles.value.files.length
    ? `Private keys found in ${keyFiles.value.directory}, a folder the container can only read (the host's ~/.ssh unless SSH_KEYS_HOST_PATH says otherwise).`
    : `No private keys found in ${keyFiles.value.directory}. Put one in the host folder set by SSH_KEYS_HOST_PATH in .env (your ~/.ssh by default), make it readable by the user that runs make up, then look again. Keys the container can't read are not listed.`,
);
// A key file that is protected needs its passphrase; one that is not, doesn't.
const passphraseHint = computed(() => {
  if (editing.value?.has_passphrase) return savedHint.value;
  const chosen = form.value.key_path;
  if (!chosen) return undefined;
  return keyFiles.value.encrypted.includes(chosen)
    ? "This key file is protected by a passphrase. Enter it here."
    : "This key file has no passphrase, so leave this empty.";
});

const savedHint = computed(() => (editing.value ? "Saved. Leave empty to keep it." : undefined));

function edit(connection: RemoteConnection) {
  editing.value = connection;
  form.value = {
    ...blank(),
    name: connection.name,
    host: connection.host,
    port: connection.port,
    username: connection.username,
    auth_method: connection.auth_method,
    key_path: connection.key_path ?? "",
  };
}

function reset() {
  editing.value = null;
  form.value = blank();
}

async function save() {
  const saved = await workspace.saveRemoteConnection(editing.value?.id ?? null, {
    ...form.value,
    port: Number(form.value.port),
    key_path: form.value.key_path || null,
  });
  if (saved) reset();
}

function askToRemove(connection: RemoteConnection) {
  removing.value = connection;
  confirmOpen.value = true;
}

async function test(connection: RemoteConnection) {
  testing.value = connection.id;
  try {
    const result = await workspace.testRemoteConnection(connection.id);
    if (typeof result === "object") {
      trusting.value = { connection, prompt: result };
      trustOpen.value = true;
    }
  } finally {
    testing.value = null;
  }
}

async function trustAndConnect() {
  if (trusting.value) {
    await workspace.testRemoteConnection(
      trusting.value.connection.id,
      trusting.value.prompt.fingerprint,
    );
  }
}

function summary(connection: RemoteConnection) {
  return `${connection.username}@${connection.host}:${connection.port}`;
}
</script>

<template>
  <div class="grid items-start gap-6 lg:grid-cols-2">
    <SectionCard
      :title="editing ? `Edit ${editing.name}` : 'Add a remote connection'"
      description="Machines that certificates are copied to over SSH. Passwords and keys are encrypted before they are saved."
    >
      <form class="grid gap-4" @submit.prevent="save">
        <FormField v-slot="{ id, label }" label="Name">
          <Input
            :id="id"
            v-model="form.name"
            :aria-label="label"
            placeholder="Web server 1"
            required
          />
        </FormField>
        <div class="grid gap-4 sm:grid-cols-[minmax(0,1fr)_7rem]">
          <FormField v-slot="{ id, label }" label="Host">
            <Input
              :id="id"
              v-model="form.host"
              :aria-label="label"
              placeholder="web1.example.com"
              required
            />
          </FormField>
          <FormField v-slot="{ id, label }" label="SSH port">
            <Input
              :id="id"
              v-model="form.port"
              :aria-label="label"
              type="number"
              min="1"
              max="65535"
              required
            />
          </FormField>
        </div>
        <FormField v-slot="{ id, label }" label="Username">
          <Input
            :id="id"
            v-model="form.username"
            :aria-label="label"
            autocomplete="off"
            placeholder="deploy"
            required
          />
        </FormField>
        <FormField v-slot="{ id, label }" label="Sign in with">
          <NativeSelect :id="id" v-model="form.auth_method" :aria-label="label" class="w-full">
            <NativeSelectOption value="key">A private key (recommended)</NativeSelectOption>
            <NativeSelectOption value="password">A password</NativeSelectOption>
          </NativeSelect>
        </FormField>

        <FormField
          v-if="form.auth_method === 'password'"
          v-slot="{ id, label }"
          label="Password"
          :description="editing?.has_password ? savedHint : undefined"
        >
          <Input
            :id="id"
            v-model="form.password"
            :aria-label="label"
            type="password"
            autocomplete="new-password"
            :required="!editing?.has_password"
          />
        </FormField>
        <template v-else>
          <FormField
            v-slot="{ id, label }"
            label="Private key"
            optional
            :description="
              editing?.has_private_key
                ? savedHint
                : 'Paste the key, or give the path of a key file below.'
            "
          >
            <Textarea
              :id="id"
              v-model="form.private_key"
              :aria-label="label"
              class="font-mono"
              rows="4"
              placeholder="-----BEGIN OPENSSH PRIVATE KEY-----"
              autocomplete="off"
            />
          </FormField>
          <FormField v-slot="{ id, label }" label="Key file" optional :description="keyFileHint">
            <div class="flex flex-wrap gap-2">
              <NativeSelect
                :id="id"
                v-model="form.key_path"
                :aria-label="label"
                class="min-w-0 flex-1 basis-48"
              >
                <NativeSelectOption value="">No key file</NativeSelectOption>
                <NativeSelectOption v-for="file in keyFileChoices" :key="file" :value="file">
                  {{ file }}
                </NativeSelectOption>
              </NativeSelect>
              <Button type="button" variant="outline" @click="findKeyFiles">Look again</Button>
            </div>
          </FormField>
          <FormField
            v-slot="{ id, label }"
            label="Key passphrase"
            optional
            :description="passphraseHint"
          >
            <Input
              :id="id"
              v-model="form.passphrase"
              :aria-label="label"
              type="password"
              autocomplete="new-password"
            />
          </FormField>
        </template>

        <div class="flex flex-wrap gap-2">
          <Button type="submit" class="flex-1">
            {{ editing ? "Save changes" : "Save remote connection" }}
          </Button>
          <Button v-if="editing" type="button" variant="outline" @click="reset">Cancel</Button>
        </div>
      </form>
    </SectionCard>

    <SectionCard
      title="Remote connections"
      description="Choose one of these when a certificate lives on, or is copied to, another machine."
    >
      <div class="grid gap-3">
        <EmptyState v-if="!workspace.remoteConnections.value.length" :icon="Server">
          No remote connections yet.
        </EmptyState>
        <ItemRow
          v-for="connection in workspace.remoteConnections.value"
          :key="connection.id"
          :title="connection.name"
          :subtitle="summary(connection)"
        >
          <template #meta>
            <StatusBadge tone="neutral">
              {{ connection.auth_method === "key" ? "SSH key" : "Password" }}
            </StatusBadge>
            <StatusBadge :tone="connection.host_key_fingerprint ? 'success' : 'warning'">
              {{ connection.host_key_fingerprint ? "Host key trusted" : "Not tested yet" }}
            </StatusBadge>
          </template>
          <template #actions>
            <Button
              type="button"
              size="sm"
              variant="outline"
              :disabled="testing === connection.id"
              @click="test(connection)"
            >
              <PlugZap aria-hidden="true" />
              {{ testing === connection.id ? "Testing…" : "Test connection" }}
            </Button>
            <Button
              v-if="connection.host_key_fingerprint"
              type="button"
              size="icon-sm"
              variant="ghost"
              :title="`Forget the host key of ${connection.name}`"
              :aria-label="`Forget the host key of ${connection.name}`"
              @click="workspace.forgetHostKey(connection.id)"
            >
              <ShieldOff aria-hidden="true" />
            </Button>
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              :aria-label="`Edit ${connection.name}`"
              @click="edit(connection)"
            >
              <Pencil aria-hidden="true" />
            </Button>
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              :aria-label="`Delete ${connection.name}`"
              @click="askToRemove(connection)"
            >
              <Trash2 aria-hidden="true" />
            </Button>
          </template>
        </ItemRow>
      </div>
      <ConfirmDialog
        v-model:open="trustOpen"
        :title="`Trust the host key of ${trusting?.connection.name ?? 'this machine'}?`"
        :description="`${trusting?.prompt.key_type ?? ''} key ${trusting?.prompt.fingerprint ?? ''}. Compare it with the fingerprint on the machine (ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub) before you continue. Let's Renew only connects to a machine that presents this key.`"
        confirm-label="Trust and connect"
        @confirm="trustAndConnect"
      />
      <ConfirmDialog
        v-model:open="confirmOpen"
        :title="`Delete ${removing?.name ?? 'this connection'}?`"
        description="The saved host details and credentials are deleted."
        confirm-label="Delete connection"
        destructive
        @confirm="removing && workspace.removeRemoteConnection(removing.id)"
      />
    </SectionCard>
  </div>
</template>
