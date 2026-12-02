<script setup lang="ts">
import { computed, ref } from "vue";
import { LoaderCircle } from "@lucide/vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import WizardProgress from "@/components/wizard/WizardProgress.vue";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldLabel } from "@/components/ui/field";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import type { Certificate, Provider, RenewResult } from "@/lib/types";

/** The server renews at most this many certificates in one request. */
const MAX_AT_ONCE = 50;

const props = defineProps<{
  /** The managed certificates that can be renewed. */
  certificates: Certificate[];
  providers: Provider[];
  submit: (certificateIds: number[], providerId: number) => Promise<RenewResult[] | null>;
}>();

const steps = ["Certificates", "Verification", "Review"] as const;
const current = ref(0);
const problem = ref("");
const busy = ref(false);
const selected = ref<number[]>([]);
const providerId = ref(0);
/** The outcome of the last run, shown in place of the review once it has finished. */
const results = ref<RenewResult[] | null>(null);

const enabledProviders = computed(() => props.providers.filter((provider) => provider.enabled));
const last = computed(() => current.value === steps.length - 1);
const chosen = computed(() =>
  props.certificates.filter((certificate) => selected.value.includes(certificate.id)),
);
const chosenProvider = computed(() =>
  enabledProviders.value.find((provider) => provider.id === Number(providerId.value)),
);
const runLabel = computed(() => {
  if (busy.value) return "Renewing certificates…";
  return chosen.value.length === 1
    ? "Renew 1 certificate"
    : `Renew ${chosen.value.length} certificates`;
});

// Each step's check, run before the wizard moves past it.
const problemAt: Record<number, () => string> = {
  0: () => {
    if (!selected.value.length) return "Choose at least one certificate to renew.";
    return selected.value.length > MAX_AT_ONCE
      ? `Renew at most ${MAX_AT_ONCE} certificates at a time.`
      : "";
  },
  1: () =>
    chosenProvider.value ? "" : "Choose an enabled DNS provider to verify the certificates.",
};

function toggle(id: number, checked: boolean | "indeterminate") {
  const others = selected.value.filter((existing) => existing !== id);
  selected.value = checked === true ? [...others, id] : others;
}

function next() {
  // Only the first two steps have a check: the last step runs the renewals instead of calling next.
  problem.value = problemAt[current.value]();
  if (!problem.value) current.value += 1;
}

function back() {
  problem.value = "";
  current.value -= 1;
}

async function run() {
  busy.value = true;
  try {
    const outcome = await props.submit(selected.value, Number(providerId.value));
    if (outcome) results.value = outcome;
  } finally {
    busy.value = false;
  }
}

// Enter on any step moves forward; the last step runs the renewals.
function onSubmit() {
  if (last.value) void run();
  else next();
}

function startAgain() {
  results.value = null;
  selected.value = [];
  providerId.value = 0;
  problem.value = "";
  current.value = 0;
}

function nameOf(result: RenewResult) {
  return result.name ?? props.certificates.find((item) => item.id === result.id)?.name ?? "";
}

const summary = computed(() => [
  { label: "Certificates", value: chosen.value.map((certificate) => certificate.name).join(", ") },
  { label: "DNS provider", value: chosenProvider.value?.name },
]);
</script>

<template>
  <SectionCard
    title="Renew several certificates"
    description="Each certificate is verified over DNS and deployed to its copy destination. One failure does not stop the others."
  >
    <form class="grid gap-6" novalidate @submit.prevent="onSubmit">
      <WizardProgress :steps="steps" :current="current" />

      <div v-if="current === 0" class="grid gap-3">
        <p class="text-muted-foreground text-sm">
          Tick the certificates to renew. Up to {{ MAX_AT_ONCE }} can be renewed at a time.
        </p>
        <Field v-for="certificate in certificates" :key="certificate.id" orientation="horizontal">
          <Checkbox
            :id="`renew-${certificate.id}`"
            :model-value="selected.includes(certificate.id)"
            @update:model-value="(checked) => toggle(certificate.id, checked)"
          />
          <FieldLabel :for="`renew-${certificate.id}`" class="font-normal">
            {{ certificate.name }}
            <span class="text-muted-foreground block text-xs">
              {{ certificate.domains.join(", ") }}
            </span>
          </FieldLabel>
        </Field>
      </div>

      <div v-else-if="current === 1" class="grid gap-4">
        <Field>
          <FieldLabel for="renew-provider">DNS provider</FieldLabel>
          <NativeSelect id="renew-provider" v-model="providerId" class="w-full" required>
            <NativeSelectOption :value="0" disabled>Select provider</NativeSelectOption>
            <NativeSelectOption
              v-for="provider in enabledProviders"
              :key="provider.id"
              :value="provider.id"
            >
              {{ provider.name }}
            </NativeSelectOption>
          </NativeSelect>
          <p class="text-muted-foreground text-xs">
            {{
              enabledProviders.length
                ? "Only enabled providers are listed. Change them under DNS providers in Settings."
                : "Add and enable a DNS provider in the DNS providers tab first."
            }}
          </p>
        </Field>
      </div>

      <div v-else-if="results === null" class="grid gap-4">
        <p class="text-muted-foreground text-sm">
          Let's Renew requests each certificate, verifies it over DNS and deploys it. This can take
          a minute per certificate.
        </p>
        <DescriptionList :items="summary" />
      </div>

      <section v-else aria-label="Renewal results" aria-live="polite" class="grid gap-3">
        <h3 class="font-medium">Results</h3>
        <ul class="grid gap-2">
          <li
            v-for="result in results"
            :key="result.id"
            class="flex flex-wrap items-baseline justify-between gap-2 rounded-md border p-3 text-sm"
          >
            <span class="font-medium">{{ nameOf(result) }}</span>
            <span :class="result.status === 'renewed' ? '' : 'text-destructive'">
              {{ result.status === "renewed" ? "Renewed" : `Failed: ${result.detail}` }}
            </span>
          </li>
        </ul>
      </section>

      <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>

      <div class="flex flex-wrap items-center justify-between gap-3">
        <Button
          v-if="results === null && current > 0"
          type="button"
          variant="outline"
          :disabled="busy"
          @click="back"
        >
          Back
        </Button>
        <span v-else />
        <Button v-if="results !== null" type="button" variant="outline" @click="startAgain">
          Renew more
        </Button>
        <Button v-else-if="!last" type="submit">Next</Button>
        <Button v-else type="submit" :disabled="busy">
          <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
          {{ runLabel }}
        </Button>
      </div>
    </form>
  </SectionCard>
</template>
