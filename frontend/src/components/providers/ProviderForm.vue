<script setup lang="ts">
import { computed, ref, watch } from "vue";
import PluginStatus from "@/components/providers/PluginStatus.vue";
import FormField from "@/components/shared/FormField.vue";
import SecretInput from "@/components/shared/SecretInput.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import type { InstalledPlugins } from "@/lib/plugins";
import type { CatalogItem } from "@/lib/types";

const props = defineProps<{
  catalog: CatalogItem[];
  submit: (body: unknown) => Promise<boolean>;
  installed: InstalledPlugins | null;
  install: (packageName: string) => Promise<void>;
}>();

const CUSTOM = "";
const plugin = ref(CUSTOM);
const entry = computed<CatalogItem | undefined>(() =>
  props.catalog.find((item) => item.plugin === plugin.value),
);
const name = ref("");
const chosen = ref(false);

// The catalog arrives after sign-in; until a provider is picked, the first one is selected.
watch(
  () => props.catalog,
  (items) => {
    if (chosen.value || !items.length) return;
    plugin.value = items[0].plugin;
    name.value = items[0].name;
  },
  { immediate: true },
);
const values = ref<Record<string, string>>({});
// The package of the provider being added: the catalog's, or the one typed for another plugin.
const packageName = computed(() => entry.value?.package ?? custom.value.package);
const custom = ref({ plugin: "", package: "", credentials: "" });
const options = ref("{}");
const credentialsError = ref("");
const optionsError = ref("");

function choose(event: Event) {
  chosen.value = true;
  plugin.value = (event.target as HTMLSelectElement).value;
  name.value = entry.value?.name ?? "";
  values.value = {};
  credentialsError.value = optionsError.value = "";
}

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
  const parsedOptions = parseJson(options.value, (message) => (optionsError.value = message));
  let body: Record<string, unknown>;
  if (entry.value) {
    const credentials = Object.fromEntries(
      Object.entries(values.value).filter(([, value]) => value !== ""),
    );
    body = {
      name: name.value,
      plugin: entry.value.plugin,
      package: entry.value.package,
      credentials,
    };
  } else {
    const parsedCredentials = parseJson(
      custom.value.credentials.trim() || "{}",
      (message) => (credentialsError.value = message),
    );
    if (!parsedCredentials.valid || !parsedOptions.valid) return;
    body = {
      name: name.value,
      plugin: custom.value.plugin,
      package: custom.value.package,
      credentials: parsedCredentials.value,
    };
  }
  if (!parsedOptions.valid) return;
  body.options = parsedOptions.value;
  if (await props.submit(body)) values.value = {};
}
</script>

<template>
  <SectionCard
    title="Add a DNS provider"
    description="Let's Renew proves you own a domain by adding a DNS record through your provider's API. Keys are encrypted before they are saved."
  >
    <form class="grid gap-4" @submit.prevent="save">
      <FormField v-slot="{ id, label }" label="Provider">
        <NativeSelect
          :id="id"
          :model-value="plugin"
          :aria-label="label"
          class="w-full"
          @change="choose"
        >
          <NativeSelectOption v-for="item in catalog" :key="item.plugin" :value="item.plugin">
            {{ item.name }}
          </NativeSelectOption>
          <NativeSelectOption :value="CUSTOM">Another Certbot DNS plugin…</NativeSelectOption>
        </NativeSelect>
      </FormField>
      <FormField v-slot="{ id, label }" label="Configuration name">
        <Input :id="id" v-model="name" :aria-label="label" required />
      </FormField>

      <template v-if="entry">
        <FormField
          v-for="field in entry.fields"
          :key="`${entry.plugin}-${field.key}`"
          v-slot="{ id, label }"
          :label="field.label"
          :optional="field.optional"
        >
          <SecretInput
            v-if="field.secret"
            :id="id"
            v-model="values[field.key]"
            :aria-label="label"
            :required="!field.optional"
          />
          <Input
            v-else
            :id="id"
            v-model="values[field.key]"
            :aria-label="label"
            autocomplete="off"
            :required="!field.optional"
          />
        </FormField>
      </template>
      <template v-else>
        <div class="grid gap-4 sm:grid-cols-2">
          <FormField v-slot="{ id, label }" label="Plugin identifier">
            <Input
              :id="id"
              v-model="custom.plugin"
              :aria-label="label"
              placeholder="ionos"
              required
            />
          </FormField>
          <FormField v-slot="{ id, label }" label="Python package">
            <Input
              :id="id"
              v-model="custom.package"
              :aria-label="label"
              placeholder="certbot-dns-ionos"
              required
            />
          </FormField>
        </div>
        <FormField
          v-slot="{ id, label }"
          label="Credentials JSON"
          description='Hidden as you type, like every credential, for example {"dns_ionos_prefix":"…","dns_ionos_secret":"…"}.'
          :error="credentialsError"
        >
          <SecretInput
            :id="id"
            v-model="custom.credentials"
            :aria-label="label"
            :aria-invalid="credentialsError ? true : undefined"
            class="font-mono"
          />
        </FormField>
      </template>

      <FormField v-slot="{ id, label }" label="Plugin options JSON" optional :error="optionsError">
        <Textarea
          :id="id"
          v-model="options"
          :aria-label="label"
          :aria-invalid="optionsError ? true : undefined"
          class="font-mono"
          rows="2"
          placeholder='{"propagation-seconds":"60"}'
        />
      </FormField>
      <div v-if="packageName" class="grid gap-2">
        <PluginStatus :package-name="packageName" :installed="installed" :install="install" />
        <p v-if="installed" class="text-muted-foreground text-xs">
          The plugin is installed the first time a certificate needs it. Install it now to check
          that it can be downloaded.
        </p>
      </div>
      <Button type="submit" class="w-full">Save encrypted credentials</Button>
    </form>
  </SectionCard>
</template>
