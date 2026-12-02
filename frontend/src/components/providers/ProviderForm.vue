<script setup lang="ts">
import { ref } from "vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import type { CatalogItem } from "@/lib/types";

const props = defineProps<{
  catalog: CatalogItem[];
  submit: (body: unknown) => Promise<boolean>;
}>();

const preset = ref("");
const form = ref({
  name: "IONOS",
  plugin: "ionos",
  package: "certbot-dns-ionos",
  credentials: "{}",
  options: "{}",
});

function choosePreset(event: Event) {
  const plugin = (event.target as HTMLSelectElement).value;
  const item = props.catalog.find((candidate) => candidate.plugin === plugin);
  if (item) Object.assign(form.value, item);
}

const credentialsError = ref("");
const optionsError = ref("");

function parseJson(text: string, setError: (message: string) => void) {
  try {
    setError("");
    return { value: JSON.parse(text) as unknown, valid: true };
  } catch {
    setError("Enter valid JSON, for example {}.");
    return { value: null, valid: false };
  }
}

async function save() {
  const credentials = parseJson(
    form.value.credentials,
    (message) => (credentialsError.value = message),
  );
  const options = parseJson(form.value.options, (message) => (optionsError.value = message));
  if (!credentials.valid || !options.valid) return;
  await props.submit({ ...form.value, credentials: credentials.value, options: options.value });
}
</script>

<template>
  <SectionCard
    title="Configure a DNS provider"
    description="Provider plugins are installed from PyPI into the container when you install or issue a certificate."
  >
    <form class="grid gap-4" @submit.prevent="save">
      <FormField v-slot="{ id, label }" label="Provider preset">
        <NativeSelect
          :id="id"
          v-model="preset"
          :aria-label="label"
          class="w-full"
          @change="choosePreset"
        >
          <NativeSelectOption value="">Custom plugin…</NativeSelectOption>
          <NativeSelectOption v-for="item in catalog" :key="item.plugin" :value="item.plugin">
            {{ item.name }}
          </NativeSelectOption>
        </NativeSelect>
      </FormField>
      <FormField v-slot="{ id, label }" label="Configuration name">
        <Input :id="id" v-model="form.name" :aria-label="label" required />
      </FormField>
      <div class="grid gap-4 sm:grid-cols-2">
        <FormField v-slot="{ id, label }" label="Plugin identifier">
          <Input :id="id" v-model="form.plugin" :aria-label="label" placeholder="ionos" required />
        </FormField>
        <FormField v-slot="{ id, label }" label="Python package">
          <Input
            :id="id"
            v-model="form.package"
            :aria-label="label"
            placeholder="certbot-dns-ionos"
            required
          />
        </FormField>
      </div>
      <FormField v-slot="{ id, label }" label="Credentials JSON" :error="credentialsError">
        <Textarea
          :id="id"
          v-model="form.credentials"
          :aria-label="label"
          :aria-invalid="credentialsError ? true : undefined"
          class="font-mono"
          rows="4"
          placeholder='{"dns_ionos_prefix":"…","dns_ionos_secret":"…"}'
        />
      </FormField>
      <FormField v-slot="{ id, label }" label="Plugin options JSON" optional :error="optionsError">
        <Textarea
          :id="id"
          v-model="form.options"
          :aria-label="label"
          :aria-invalid="optionsError ? true : undefined"
          class="font-mono"
          rows="3"
          placeholder='{"propagation-seconds":"60"}'
        />
      </FormField>
      <Button type="submit" class="w-full">Save encrypted credentials</Button>
    </form>
  </SectionCard>
</template>
