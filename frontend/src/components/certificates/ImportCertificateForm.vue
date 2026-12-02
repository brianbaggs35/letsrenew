<script setup lang="ts">
import { ref } from "vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { FieldDescription } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import type { CertificateLocation, RemoteConnection } from "@/lib/types";

const props = defineProps<{
  remoteConnections: RemoteConnection[];
  submit: (body: unknown) => Promise<boolean>;
}>();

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
    key_path: remote ? null : form.value.key_path || null,
    remote_connection_id: remote ? Number(form.value.remote_connection_id) : null,
  });
}
</script>

<template>
  <SectionCard
    title="Add an existing certificate"
    description="Watch a certificate you already have for expiration."
  >
    <form class="grid gap-4" @submit.prevent="importCertificate">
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
        />
      </FormField>
      <FormField
        v-if="form.location === 'local'"
        v-slot="{ id, label }"
        label="Private key file path"
        optional
      >
        <Input
          :id="id"
          v-model="form.key_path"
          :aria-label="label"
          placeholder="/certificates/live/example.com/privkey.pem"
        />
      </FormField>
      <Button type="submit" variant="secondary" class="w-full">Add certificate</Button>
      <FieldDescription>
        Imported certificates are monitored only. To renew one with LetsRenew, issue a certificate
        using the same label and set its deployment directory to this certificate's directory.
      </FieldDescription>
    </form>
  </SectionCard>
</template>
