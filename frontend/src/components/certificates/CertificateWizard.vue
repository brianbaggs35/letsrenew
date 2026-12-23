<script setup lang="ts">
import { computed, ref } from "vue";
import { LoaderCircle } from "@lucide/vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import DestinationFields from "@/components/certificates/DestinationFields.vue";
import WizardProgress from "@/components/wizard/WizardProgress.vue";
import { adoptedDestination, destinationProblem } from "@/lib/destination";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import type {
  BrowseResult,
  CertificateAdoption,
  CertificateLocation,
  Provider,
  RemoteConnection,
} from "@/lib/types";

const props = defineProps<{
  providers: Provider[];
  remoteConnections: RemoteConnection[];
  /** The account email saved in Settings, used when this one is left empty. */
  defaultEmail: string;
  submit: (body: unknown) => Promise<boolean>;
  /** Sets up renewal of the adopted certificate without issuing a new one now. */
  submitRenewalOnly?: (body: unknown) => Promise<boolean>;
  /** How many days before expiry certificates are renewed, from the settings. */
  renewBeforeDays?: number;
  mode?: "certificate" | "automation";
  adoption?: CertificateAdoption;
  browseFiles?: (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose?: "certificate" | "deployment",
  ) => Promise<BrowseResult>;
}>();
const emit = defineEmits<{ cancel: [] }>();
const adopting = computed(() => Boolean(props.adoption));
const automationMode = computed(() => props.mode === "automation");
const sectionTitle = computed(() => {
  if (adopting.value) return "Set up automatic renewal";
  return automationMode.value ? "Create an automatic renewal" : "Issue with Let's Encrypt";
});
const sectionDescription = computed(() => {
  if (adopting.value) {
    return "LetsRenew will issue a new certificate for these domains and deploy it to your chosen destination. Your existing certificate and renewal setup stay untouched.";
  }
  return automationMode.value
    ? "Let's Renew issues this certificate, renews it automatically and runs its copy workflow after renewal."
    : "Validated over DNS, so it works for wildcards and private hosts.";
});

const steps = ["Location", "General", "Verification", "Review"] as const;
const current = ref(0);
const problem = ref("");
// The action that is running, so only its button shows a spinner.
const running = ref<"" | "issue" | "renewal-only">("");
const busy = computed(() => running.value !== "");

const adopted = adoptedDestination(props.adoption);
const form = ref({
  name: props.adoption?.name ?? "",
  domains: props.adoption?.domains.join("\n") ?? "",
  email: "",
  provider_id: 0,
  location: (props.adoption?.location ?? "local") as CertificateLocation,
  deploy_path: adopted.deploy_path,
  serve_app: false,
  remote_connection_id: props.adoption?.remote_connection_id ?? 0,
  remote_deploy_path: adopted.remote_deploy_path,
});

// Only enabled providers can verify a new certificate; disabled ones stay saved.
const enabledProviders = computed(() => props.providers.filter((provider) => provider.enabled));
const remote = computed(() => form.value.location === "remote");
const domains = computed(() => form.value.domains.split(/[,\s]+/).filter(Boolean));
// The destination starts in the folder of the existing certificate, so the new files replace the
// ones in it unless another folder is chosen.
const replacesCertificate = computed(() => {
  const source = props.adoption?.source_directory;
  return (
    Boolean(source) &&
    (remote.value ? form.value.remote_deploy_path : form.value.deploy_path) === source
  );
});
const last = computed(() => current.value === steps.length - 1);

// Each step's check, run before the wizard moves past it.
const problemAt: Record<number, () => string> = {
  0: () => destinationProblem(form.value),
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

/** Whole days the adopted certificate has left, or null when there is none to count. */
const existingDaysLeft = computed(() => {
  const expires = props.adoption?.expires_at;
  if (!expires) return null;
  return Math.max(0, Math.floor((new Date(expires).getTime() - Date.now()) / 86_400_000));
});
const offersRenewalOnly = computed(() => adopting.value && Boolean(props.submitRenewalOnly));
const renewalOnlyNote = computed(() => {
  const days = existingDaysLeft.value;
  const unit = days === 1 ? "day" : "days";
  const left = days === null ? "" : ` (${days} ${unit} left)`;
  const when = props.renewBeforeDays ?? 14;
  return `Set up automatic renewal only keeps your existing certificate${left} and issues the first new one when ${when} days or fewer are left.`;
});

async function run(action: "issue" | "renewal-only") {
  const submit = action === "issue" ? props.submit : props.submitRenewalOnly;
  if (!submit) return;
  running.value = action;
  try {
    await submit({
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
    running.value = "";
  }
}

// Enter on any step moves forward; the last step issues the certificate.
function onSubmit() {
  if (last.value) void run("issue");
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

const existingFiles = computed(() =>
  props.adoption?.cert_path
    ? [
        { label: "Existing certificate file", value: props.adoption.cert_path },
        { label: "Existing private key file", value: props.adoption.key_path || "None added" },
      ]
    : [],
);

const summary = computed(() => [
  ...existingFiles.value,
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
  <SectionCard :title="sectionTitle" :description="sectionDescription">
    <form class="grid gap-6" novalidate @submit.prevent="onSubmit">
      <WizardProgress :steps="steps" :current="current" />

      <div v-if="current === 0" class="grid gap-6">
        <fieldset v-if="adoption?.cert_path" class="grid gap-4">
          <legend class="text-sm font-medium">Existing certificate</legend>
          <FormField
            v-slot="{ id, label }"
            label="Existing certificate file"
            description="Added earlier and kept as it is."
          >
            <Input :id="id" :model-value="adoption.cert_path" :aria-label="label" readonly />
          </FormField>
          <FormField
            v-slot="{ id, label }"
            label="Existing private key file"
            description="Kept as it is. The new certificate gets a key of its own."
          >
            <Input
              :id="id"
              :model-value="adoption.key_path ?? ''"
              :aria-label="label"
              placeholder="No private key file was added"
              readonly
            />
          </FormField>
        </fieldset>
        <DestinationFields
          v-model="form"
          :remote-connections="remoteConnections"
          :allow-serve-app="!adopting"
          :browse-files="browseFiles"
        />
        <p v-if="replacesCertificate" class="text-muted-foreground -mt-2 text-sm">
          This is the folder you chose the existing certificate in, so the new
          <code>fullchain.pem</code> and <code>privkey.pem</code> will replace the files in it.
          Choose another folder to keep them.
        </p>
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
        <p v-if="adopting" class="text-muted-foreground text-sm">
          LetsRenew will obtain a new certificate and keep renewing it automatically. After
          confirming it works at the selected destination, update your web server to use these
          files;
          {{
            replacesCertificate
              ? "the files in the folder of the old certificate are replaced."
              : "the old certificate is not modified."
          }}
        </p>
        <p v-else-if="automationMode" class="text-muted-foreground text-sm">
          Check the details. The certificate will renew automatically when it approaches expiry. The
          selected copy destination runs after issue and each renewal.
        </p>
        <p v-else class="text-muted-foreground text-sm">
          Check the details. Let's Renew issues the certificate, verifies it over DNS and deploys
          it.
        </p>
        <DescriptionList :items="summary" />
        <p v-if="offersRenewalOnly" class="text-muted-foreground text-sm">
          {{ renewalOnlyNote }}
        </p>
      </div>

      <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>

      <div class="flex flex-wrap items-center justify-between gap-3">
        <Button
          v-if="adopting && current === 0"
          type="button"
          variant="outline"
          :disabled="busy"
          @click="emit('cancel')"
        >
          Cancel
        </Button>
        <Button
          v-if="!(adopting && current === 0)"
          type="button"
          variant="outline"
          :disabled="current === 0 || busy"
          @click="back"
        >
          Back
        </Button>
        <Button v-if="!last" type="submit">Next</Button>
        <div v-else class="flex flex-wrap justify-end gap-2">
          <Button
            v-if="offersRenewalOnly"
            type="button"
            variant="outline"
            :disabled="busy"
            @click="run('renewal-only')"
          >
            <LoaderCircle
              v-if="running === 'renewal-only'"
              class="animate-spin"
              aria-hidden="true"
            />
            {{
              running === "renewal-only" ? "Setting up renewal…" : "Set up automatic renewal only"
            }}
          </Button>
          <Button type="submit" :disabled="busy">
            <LoaderCircle v-if="running === 'issue'" class="animate-spin" aria-hidden="true" />
            {{
              adopting
                ? running === "issue"
                  ? "Setting up renewal…"
                  : "Issue and set up renewal"
                : automationMode
                  ? busy
                    ? "Creating automation…"
                    : "Create automation"
                  : busy
                    ? "Issuing certificate…"
                    : "Issue certificate"
            }}
          </Button>
        </div>
      </div>
    </form>
  </SectionCard>
</template>
