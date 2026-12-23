<script setup lang="ts">
import { computed, ref } from "vue";
import { LoaderCircle } from "@lucide/vue";
import DestinationFields from "@/components/certificates/DestinationFields.vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import WizardProgress from "@/components/wizard/WizardProgress.vue";
import { Button } from "@/components/ui/button";
import { destinationProblem } from "@/lib/destination";
import type { BrowseResult, Certificate, DestinationForm, RemoteConnection } from "@/lib/types";

const props = defineProps<{
  certificate: Certificate;
  remoteConnections: RemoteConnection[];
  submit: (body: unknown) => Promise<boolean>;
  browseFiles?: (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose?: "certificate" | "deployment",
  ) => Promise<BrowseResult>;
}>();
const emit = defineEmits<{ close: [] }>();

const steps = ["Destination", "Review"] as const;
const current = ref(0);
const problem = ref("");
const busy = ref(false);

const form = ref<DestinationForm>({
  location: props.certificate.location,
  deploy_path: props.certificate.deploy_path ?? "",
  serve_app: false,
  remote_connection_id: props.certificate.remote_connection_id ?? 0,
  remote_deploy_path: props.certificate.remote_deploy_path ?? "",
});
const remote = computed(() => form.value.location === "remote");
const last = computed(() => current.value === steps.length - 1);

function next() {
  problem.value = destinationProblem(form.value);
  if (!problem.value) current.value += 1;
}

function back() {
  problem.value = "";
  current.value -= 1;
}

async function save() {
  busy.value = true;
  try {
    const saved = await props.submit({
      location: form.value.location,
      deploy_path: remote.value ? null : form.value.deploy_path || null,
      remote_connection_id: remote.value ? form.value.remote_connection_id : null,
      remote_deploy_path: remote.value ? form.value.remote_deploy_path : null,
    });
    if (saved) emit("close");
  } finally {
    busy.value = false;
  }
}

function onSubmit() {
  if (last.value) void save();
  else next();
}

const saveLabel = computed(() => {
  if (props.certificate.pending_issue) return busy.value ? "Saving…" : "Save destination";
  return busy.value ? "Copying certificate…" : "Save and copy";
});

const summary = computed(() => [
  { label: "Certificate type", value: remote.value ? "Remote" : "Local" },
  {
    label: remote.value ? "Remote connection" : "Copy to directory",
    value: remote.value
      ? props.remoteConnections.find(
          (connection) => connection.id === form.value.remote_connection_id,
        )?.name
      : form.value.deploy_path,
  },
  ...(remote.value
    ? [{ label: "Directory on the remote machine", value: form.value.remote_deploy_path }]
    : []),
]);
</script>

<template>
  <SectionCard
    title="Change copy destination"
    :description="
      certificate.pending_issue
        ? 'Let\'s Renew has not issued this certificate yet, so nothing is copied now. It is copied there once it is issued.'
        : 'Saving copies the current certificate and key to the new destination. Renewals copy there from now on.'
    "
  >
    <form class="grid gap-6" novalidate @submit.prevent="onSubmit">
      <WizardProgress :steps="steps" :current="current" />

      <DestinationFields
        v-if="current === 0"
        v-model="form"
        :remote-connections="remoteConnections"
        :browse-files="browseFiles"
      />
      <div v-else class="grid gap-4">
        <DescriptionList :items="summary" />
      </div>

      <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>

      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex flex-wrap gap-2">
          <Button type="button" variant="outline" :disabled="current === 0 || busy" @click="back">
            Back
          </Button>
          <Button type="button" variant="ghost" :disabled="busy" @click="emit('close')">
            Cancel
          </Button>
        </div>
        <Button v-if="!last" type="submit">Next</Button>
        <Button v-else type="submit" :disabled="busy">
          <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
          {{ saveLabel }}
        </Button>
      </div>
    </form>
  </SectionCard>
</template>
