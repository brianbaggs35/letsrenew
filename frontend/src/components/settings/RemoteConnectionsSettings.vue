<script setup lang="ts">
import { computed, ref } from "vue";
import { Pencil, Server, Trash2 } from "@lucide/vue";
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
import type { RemoteConnection } from "@/lib/types";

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
          <FormField
            v-slot="{ id, label }"
            label="Key file path"
            optional
            description="A key file on the machine running Let's Renew, such as a mounted volume."
          >
            <Input
              :id="id"
              v-model="form.key_path"
              :aria-label="label"
              placeholder="/keys/id_ed25519"
            />
          </FormField>
          <FormField
            v-slot="{ id, label }"
            label="Key passphrase"
            optional
            :description="editing?.has_passphrase ? savedHint : undefined"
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
          </template>
          <template #actions>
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
