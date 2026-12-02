<script setup lang="ts">
import { computed, ref } from "vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import type { CertificateLocation, Provider, RemoteConnection } from "@/lib/types";

const props = defineProps<{
  providers: Provider[];
  remoteConnections: RemoteConnection[];
  /** The account email saved in Settings, used when this one is left empty. */
  defaultEmail: string;
  submit: (body: unknown) => Promise<boolean>;
}>();

// Only enabled providers can verify a new certificate; disabled ones stay saved.
const enabledProviders = computed(() => props.providers.filter((provider) => provider.enabled));

const form = ref({
  name: "",
  domains: "",
  email: "",
  provider_id: 0,
  location: "local" as CertificateLocation,
  deploy_path: "/deploy",
  serve_app: false,
  remote_connection_id: 0,
  remote_deploy_path: "",
});
const busy = ref(false);

async function issue() {
  busy.value = true;
  try {
    const remote = form.value.location === "remote";
    await props.submit({
      name: form.value.name,
      email: form.value.email || undefined,
      domains: form.value.domains.split(/[,\s]+/).filter(Boolean),
      provider_id: Number(form.value.provider_id),
      location: form.value.location,
      deploy_path: remote ? null : form.value.deploy_path || null,
      serve_app: remote ? false : form.value.serve_app,
      remote_connection_id: remote ? Number(form.value.remote_connection_id) : null,
      remote_deploy_path: remote ? form.value.remote_deploy_path : null,
    });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <SectionCard
    title="Issue with Let's Encrypt"
    description="Validated over DNS, so it works for wildcards and private hosts."
  >
    <form class="grid gap-4" @submit.prevent="issue">
      <FormField v-slot="{ id, label }" label="Certificate name">
        <Input
          :id="id"
          v-model="form.name"
          :aria-label="label"
          placeholder="example.com"
          required
        />
      </FormField>
      <FormField v-slot="{ id, label }" label="Domains">
        <Textarea
          :id="id"
          v-model="form.domains"
          :aria-label="label"
          placeholder="example.com, www.example.com"
          required
          rows="2"
        />
      </FormField>
      <FormField
        v-slot="{ id, label }"
        label="Account email"
        :optional="Boolean(defaultEmail)"
        :description="
          defaultEmail ? `Leave empty to use ${defaultEmail} from Settings.` : undefined
        "
      >
        <Input
          :id="id"
          v-model="form.email"
          :aria-label="label"
          type="email"
          :required="!defaultEmail"
        />
      </FormField>
      <FormField
        v-slot="{ id, label }"
        label="DNS provider"
        :description="
          enabledProviders.length
            ? undefined
            : 'Add and enable a DNS provider in the DNS providers tab first.'
        "
      >
        <NativeSelect
          :id="id"
          v-model="form.provider_id"
          :aria-label="label"
          class="w-full"
          required
        >
          <NativeSelectOption :value="0" disabled>Select provider</NativeSelectOption>
          <NativeSelectOption
            v-for="provider in enabledProviders"
            :key="provider.id"
            :value="provider.id"
          >
            {{ provider.name }}
          </NativeSelectOption>
        </NativeSelect>
      </FormField>
      <FormField
        v-slot="{ id, label }"
        label="Certificate type"
        description="Where the certificate is used. Let's Renew always issues and renews it; a remote certificate is also copied to the other machine each time."
      >
        <NativeSelect :id="id" v-model="form.location" :aria-label="label" class="w-full">
          <NativeSelectOption value="local">Local: this machine</NativeSelectOption>
          <NativeSelectOption value="remote">Remote: another machine over SSH</NativeSelectOption>
        </NativeSelect>
      </FormField>
      <template v-if="form.location === 'local'">
        <FormField
          v-slot="{ id, label }"
          label="Copy to directory"
          optional
          description="Copied here after every issue and renewal. Leave empty to skip."
        >
          <Input
            :id="id"
            v-model="form.deploy_path"
            :aria-label="label"
            :disabled="form.serve_app"
            placeholder="/deploy/example.com"
          />
        </FormField>
        <Field orientation="horizontal">
          <Checkbox id="issue-serve-app" v-model="form.serve_app" />
          <FieldLabel for="issue-serve-app" class="font-normal">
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
          label="Directory on the remote machine"
          description="Receives fullchain.pem and privkey.pem over SFTP; it is created if it does not exist."
        >
          <Input
            :id="id"
            v-model="form.remote_deploy_path"
            :aria-label="label"
            placeholder="/etc/ssl/example.com"
            required
          />
        </FormField>
      </template>
      <Button type="submit" class="w-full" :disabled="busy || !enabledProviders.length">
        {{ busy ? "Issuing certificate…" : "Issue certificate" }}
      </Button>
    </form>
  </SectionCard>
</template>
