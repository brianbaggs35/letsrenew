<script setup lang="ts">
import { computed, ref } from "vue";
import { LoaderCircle } from "@lucide/vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import WizardProgress from "@/components/wizard/WizardProgress.vue";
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

const steps = ["Location", "General", "Verification", "Review"] as const;
const current = ref(0);
const problem = ref("");
const busy = ref(false);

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

// Only enabled providers can verify a new certificate; disabled ones stay saved.
const enabledProviders = computed(() => props.providers.filter((provider) => provider.enabled));
const remote = computed(() => form.value.location === "remote");
const domains = computed(() => form.value.domains.split(/[,\s]+/).filter(Boolean));
const last = computed(() => current.value === steps.length - 1);

// Each step's check, run before the wizard moves past it.
const problemAt: Record<number, () => string> = {
  0: () =>
    remote.value && (!form.value.remote_connection_id || !form.value.remote_deploy_path.trim())
      ? "Choose a remote connection and a directory on that machine."
      : "",
  1: () => {
    if (!/^[a-zA-Z0-9.-]+$/.test(form.value.name.trim())) {
      return "Enter the certificate name, such as example.com.";
    }
    return domains.value.length ? "" : "Enter at least one domain.";
  },
  2: () =>
    enabledProviders.value.some((provider) => provider.id === Number(form.value.provider_id))
      ? ""
      : "Choose an enabled DNS provider to verify the domains.",
};

function next() {
  problem.value = problemAt[current.value]?.() ?? "";
  if (!problem.value) current.value += 1;
}

function back() {
  problem.value = "";
  current.value -= 1;
}

async function issue() {
  busy.value = true;
  try {
    await props.submit({
      name: form.value.name.trim(),
      email: form.value.email || undefined,
      domains: domains.value,
      provider_id: Number(form.value.provider_id),
      location: form.value.location,
      deploy_path: remote.value ? null : form.value.deploy_path || null,
      serve_app: remote.value ? false : form.value.serve_app,
      remote_connection_id: remote.value ? Number(form.value.remote_connection_id) : null,
      remote_deploy_path: remote.value ? form.value.remote_deploy_path : null,
    });
  } finally {
    busy.value = false;
  }
}

// Enter on any step moves forward; the last step issues the certificate.
function onSubmit() {
  if (last.value) void issue();
  else next();
}

const copyTarget = computed(() => {
  if (remote.value) {
    return props.remoteConnections.find(
      (connection) => connection.id === Number(form.value.remote_connection_id),
    )?.name;
  }
  return form.value.serve_app ? "Used for Let's Renew's own HTTPS" : form.value.deploy_path;
});

const summary = computed(() => [
  { label: "Certificate type", value: remote.value ? "Remote" : "Local" },
  { label: remote.value ? "Remote connection" : "Copy to directory", value: copyTarget.value },
  {
    label: remote.value ? "Directory on the remote machine" : "Certificate name",
    value: remote.value ? form.value.remote_deploy_path : form.value.name,
  },
  { label: "Domains", value: domains.value.join(", ") },
  { label: "Account email", value: form.value.email || props.defaultEmail },
  {
    label: "DNS provider",
    value: enabledProviders.value.find((provider) => provider.id === Number(form.value.provider_id))
      ?.name,
  },
]);
</script>

<template>
  <SectionCard
    title="Issue with Let's Encrypt"
    description="Validated over DNS, so it works for wildcards and private hosts."
  >
    <form class="grid gap-6" novalidate @submit.prevent="onSubmit">
      <WizardProgress :steps="steps" :current="current" />

      <div v-if="current === 0" class="grid gap-4">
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
        <template v-if="!remote">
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
                {{ connection.name
                }}{{ connection.host_key_fingerprint ? "" : " (not tested yet)" }}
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
      </div>

      <div v-else-if="current === 1" class="grid gap-4">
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
            :placeholder="defaultEmail || 'admin@example.com'"
          />
        </FormField>
      </div>

      <div v-else-if="current === 2" class="grid gap-4">
        <FormField
          v-slot="{ id, label }"
          label="DNS provider"
          :description="
            enabledProviders.length
              ? 'Only enabled providers are listed. Change them under DNS providers in Settings.'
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
      </div>

      <div v-else class="grid gap-4">
        <p class="text-muted-foreground text-sm">
          Check the details. Let's Renew issues the certificate, verifies it over DNS and deploys
          it.
        </p>
        <DescriptionList :items="summary" />
      </div>

      <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>

      <div class="flex flex-wrap items-center justify-between gap-3">
        <Button type="button" variant="outline" :disabled="current === 0 || busy" @click="back">
          Back
        </Button>
        <Button v-if="!last" type="submit">Next</Button>
        <Button v-else type="submit" :disabled="busy">
          <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
          {{ busy ? "Issuing certificate…" : "Issue certificate" }}
        </Button>
      </div>
    </form>
  </SectionCard>
</template>
