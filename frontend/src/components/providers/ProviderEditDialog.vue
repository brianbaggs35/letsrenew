<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { LoaderCircle } from "@lucide/vue";
import FormField from "@/components/shared/FormField.vue";
import SecretInput from "@/components/shared/SecretInput.vue";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import type { CatalogItem, Provider } from "@/lib/types";

const props = defineProps<{
  provider: Provider | null;
  catalog: CatalogItem[];
  submit: (id: number, body: unknown) => Promise<boolean>;
}>();
const open = defineModel<boolean>("open", { default: false });

const entry = computed(() => props.catalog.find((item) => item.plugin === props.provider?.plugin));
const name = ref("");
const values = ref<Record<string, string>>({});
const customCredentials = ref("");
const options = ref("{}");
const problem = ref("");
const busy = ref(false);

// Each time the dialog opens it starts from what is saved. Secrets are never sent back, so their
// boxes start empty and stay as they are unless something is typed.
watch(open, (isOpen) => {
  if (!isOpen || !props.provider) return;
  name.value = props.provider.name;
  values.value = { ...props.provider.values };
  customCredentials.value = "";
  options.value = JSON.stringify(props.provider.options);
  problem.value = "";
});

const saved = (key: string) => props.provider?.configured_fields.includes(key) ?? false;

function parseObject(text: string, what: string) {
  try {
    const value: unknown = JSON.parse(text);
    if (value && typeof value === "object" && !Array.isArray(value)) {
      return value as Record<string, string>;
    }
  } catch {
    // Reported below, with everything else that is wrong with the text.
  }
  problem.value = `${what} must be valid JSON, such as {}.`;
  return null;
}

function credentialsBody() {
  if (!entry.value) {
    const text = customCredentials.value.trim();
    return text ? parseObject(text, "The credentials") : {};
  }
  // A secret that was left empty stays as it is; a setting that was emptied is cleared.
  return Object.fromEntries(
    entry.value.fields
      .filter((field) => !field.secret || values.value[field.key])
      .map((field) => [field.key, values.value[field.key] ?? ""]),
  );
}

async function save() {
  if (!props.provider) return;
  problem.value = "";
  const credentials = credentialsBody();
  const parsedOptions = parseObject(options.value, "The plugin options");
  if (!credentials || !parsedOptions) return;
  busy.value = true;
  try {
    const body = { name: name.value, credentials, options: parsedOptions };
    if (await props.submit(props.provider.id, body)) open.value = false;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>Edit {{ provider?.name }}</DialogTitle>
        <DialogDescription>
          Keys are never shown again. Fill in only what you want to replace, such as a key that
          expired; anything left empty keeps its saved value.
        </DialogDescription>
      </DialogHeader>
      <form class="grid gap-4" novalidate @submit.prevent="save">
        <FormField v-slot="{ id, label }" label="Configuration name">
          <Input :id="id" v-model="name" :aria-label="label" maxlength="80" required />
        </FormField>

        <template v-if="entry">
          <FormField
            v-for="field in entry.fields"
            :key="field.key"
            v-slot="{ id, label }"
            :label="field.label"
            :optional="field.optional"
            :description="
              field.secret && saved(field.key) ? 'Saved. Leave empty to keep it.' : undefined
            "
          >
            <SecretInput
              v-if="field.secret"
              :id="id"
              v-model="values[field.key]"
              :aria-label="label"
              :placeholder="saved(field.key) ? '••••••••' : undefined"
            />
            <Input
              v-else
              :id="id"
              v-model="values[field.key]"
              :aria-label="label"
              autocomplete="off"
            />
          </FormField>
        </template>
        <FormField
          v-else
          v-slot="{ id, label }"
          label="Credentials JSON"
          :description="
            provider?.has_credentials
              ? 'Saved. Leave empty to keep them, or paste new ones to add or replace.'
              : 'Hidden as you type.'
          "
        >
          <SecretInput :id="id" v-model="customCredentials" :aria-label="label" class="font-mono" />
        </FormField>

        <FormField v-slot="{ id, label }" label="Plugin options JSON" optional>
          <Textarea :id="id" v-model="options" :aria-label="label" class="font-mono" rows="2" />
        </FormField>

        <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>
        <DialogFooter>
          <Button type="button" variant="outline" :disabled="busy" @click="open = false">
            Cancel
          </Button>
          <Button type="submit" :disabled="busy">
            <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
            {{ busy ? "Saving…" : "Save changes" }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
