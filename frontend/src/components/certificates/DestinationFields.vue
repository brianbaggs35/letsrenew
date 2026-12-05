<script setup lang="ts">
import FormField from "@/components/shared/FormField.vue";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import type { DestinationForm, RemoteConnection } from "@/lib/types";
import FilePicker from "@/components/certificates/FilePicker.vue";
import type { BrowseResult } from "@/lib/types";

/** Where a certificate is copied: a local directory, or a directory on a remote machine. */
const destination = defineModel<DestinationForm>({ required: true });

defineProps<{
  remoteConnections: RemoteConnection[];
  /** Only a certificate that is being issued can be used for LetsRenew's own HTTPS. */
  allowServeApp?: boolean;
  browseFiles?: (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose?: "certificate" | "deployment",
  ) => Promise<BrowseResult>;
}>();
</script>

<template>
  <div class="grid gap-4">
    <FormField
      v-slot="{ id, label }"
      label="Certificate type"
      description="Where the certificate is used. Let's Renew always issues and renews it; a remote certificate is also copied to the other machine each time."
    >
      <NativeSelect :id="id" v-model="destination.location" :aria-label="label" class="w-full">
        <NativeSelectOption value="local">Local: this machine</NativeSelectOption>
        <NativeSelectOption value="remote">Remote: another machine over SSH</NativeSelectOption>
      </NativeSelect>
    </FormField>
    <template v-if="destination.location !== 'remote'">
      <FormField
        v-slot="{ id, label }"
        label="Copy to directory"
        optional
        description="Copied here after every issue and renewal. Leave empty to skip."
      >
        <div class="flex gap-2">
          <Input
            :id="id"
            v-model="destination.deploy_path"
            :aria-label="label"
            :disabled="destination.serve_app"
            placeholder="/deploy/example.com"
            class="min-w-0 flex-1"
          />
          <FilePicker
            v-if="browseFiles"
            v-model="destination.deploy_path"
            label="destination directory"
            directories-only
            purpose="deployment"
            :browse="browseFiles"
          />
        </div>
      </FormField>
      <Field v-if="allowServeApp" orientation="horizontal">
        <Checkbox v-if="allowServeApp" id="issue-serve-app" v-model="destination.serve_app" />
        <FieldLabel v-if="allowServeApp" for="issue-serve-app" class="font-normal">
          Use this certificate for Let's Renew's own HTTPS
        </FieldLabel>
      </Field>
    </template>
    <template v-else>
      <FormField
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
          v-model="destination.remote_connection_id"
          :aria-label="label"
          class="w-full"
          required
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
        label="Directory on the remote machine"
        description="Receives fullchain.pem and privkey.pem over SFTP; it is created if it does not exist."
      >
        <div class="flex gap-2">
          <Input
            :id="id"
            v-model="destination.remote_deploy_path"
            :aria-label="label"
            placeholder="/etc/ssl/example.com"
            required
            class="min-w-0 flex-1"
          />
          <FilePicker
            v-if="browseFiles"
            v-model="destination.remote_deploy_path"
            label="remote destination directory"
            :remote-connection-id="destination.remote_connection_id || undefined"
            directories-only
            :browse="browseFiles"
          />
        </div>
      </FormField>
    </template>
  </div>
</template>
