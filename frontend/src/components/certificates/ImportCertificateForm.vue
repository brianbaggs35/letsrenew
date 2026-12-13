<script setup lang="ts">
import { ref } from "vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { FieldDescription } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import DiscoverDialog from "@/components/certificates/DiscoverDialog.vue";
import type {
  CertificateLocation,
  DiscoveryResult,
  ImportOutcome,
  RemoteConnection,
} from "@/lib/types";
import FilePicker from "@/components/certificates/FilePicker.vue";
import { parentDirectory } from "@/lib/destination";

const props = defineProps<{
  remoteConnections: RemoteConnection[];
  submit: (body: unknown) => Promise<boolean>;
  discoverCertificates: (body: unknown) => Promise<DiscoveryResult | null>;
  importMany: (certificates: unknown[]) => Promise<ImportOutcome[] | null>;
  browseFiles: (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose?: "certificate" | "deployment",
  ) => Promise<import("@/lib/types").BrowseResult>;
}>();
const emit = defineEmits<{ tracked: [] }>();

const form = ref({
  name: "",
  location: "local" as CertificateLocation,
  cert_path: "",
  key_path: "",
  remote_connection_id: 0,
});

async function importCertificate() {
  const remote = form.value.location === "remote";
  await props.submit({
    name: form.value.name,
    location: form.value.location,
    cert_path: form.value.cert_path,
    key_path: form.value.key_path || null,
    remote_connection_id: remote ? Number(form.value.remote_connection_id) : null,
  });
}
</script>

<template>
  <SectionCard
    title="Add an existing certificate"
    description="Add a certificate you already have. It is only watched: nothing is renewed or issued."
  >
    <div class="grid gap-4">
      <DiscoverDialog
        :remote-connections="remoteConnections"
        :discover="discoverCertificates"
        :import-many="importMany"
        :browse-files="browseFiles"
        @tracked="emit('tracked')"
      />
      <p class="text-muted-foreground text-center text-xs">or enter one certificate yourself</p>
    </div>
    <form class="mt-4 grid gap-4" @submit.prevent="importCertificate">
      <FormField v-slot="{ id, label }" label="Label">
        <Input
          :id="id"
          v-model="form.name"
          :aria-label="label"
          placeholder="Internal API"
          required
        />
      </FormField>
      <FormField v-slot="{ id, label }" label="Certificate type">
        <NativeSelect :id="id" v-model="form.location" :aria-label="label" class="w-full">
          <NativeSelectOption value="local">Local: a file on this machine</NativeSelectOption>
          <NativeSelectOption value="remote">Remote: a file on another machine</NativeSelectOption>
        </NativeSelect>
      </FormField>
      <FormField
        v-if="form.location === 'remote'"
        v-slot="{ id, label }"
        label="Remote connection"
        :description="
          remoteConnections.length
            ? 'The certificate is read over SFTP, so its expiry is checked without a copy.'
            : 'Add a remote connection under Settings first.'
        "
      >
        <NativeSelect
          :id="id"
          v-model="form.remote_connection_id"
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
        :label="
          form.location === 'remote'
            ? 'Certificate path on the remote machine'
            : 'Certificate file path'
        "
      >
        <div class="flex gap-2">
          <Input
            :id="id"
            v-model="form.cert_path"
            :aria-label="label"
            :placeholder="
              form.location === 'remote'
                ? '/etc/letsencrypt/live/example.com/fullchain.pem'
                : '/certificates/live/example.com/fullchain.pem'
            "
            required
            class="min-w-0 flex-1"
          />
          <FilePicker
            v-model="form.cert_path"
            label="certificate"
            :remote-connection-id="
              form.location === 'remote' ? form.remote_connection_id || undefined : undefined
            "
            :browse="browseFiles"
          />
        </div>
      </FormField>
      <FormField
        v-slot="{ id, label }"
        :label="
          form.location === 'remote'
            ? 'Private key path on the remote machine'
            : 'Private key file path'
        "
        optional
      >
        <div class="flex gap-2">
          <Input
            :id="id"
            v-model="form.key_path"
            :aria-label="label"
            :placeholder="
              form.location === 'remote'
                ? '/etc/letsencrypt/live/example.com/privkey.pem'
                : '/certificates/live/example.com/privkey.pem'
            "
            class="min-w-0 flex-1"
          />
          <FilePicker
            v-model="form.key_path"
            label="private key"
            :start-path="parentDirectory(form.cert_path)"
            :remote-connection-id="
              form.location === 'remote' ? form.remote_connection_id || undefined : undefined
            "
            :browse="browseFiles"
          />
        </div>
      </FormField>
      <Button type="submit">Add certificate</Button>
      <FieldDescription>
        Adding a certificate only watches it, with its private key file if you give one: nothing is
        renewed or issued, and its files are not changed. To renew it or have Let's Renew issue a
        replacement, open the certificate afterwards and choose
        <strong>Set up automatic renewal</strong>.
      </FieldDescription>
    </form>
  </SectionCard>
</template>
