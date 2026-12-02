<script setup lang="ts">
import { ref } from "vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import type { Provider } from "@/lib/types";

const props = defineProps<{
  providers: Provider[];
  /** The account email saved in Settings, used when this one is left empty. */
  defaultEmail: string;
  submit: (body: unknown) => Promise<boolean>;
}>();

const form = ref({
  name: "",
  domains: "",
  email: "",
  provider_id: 0,
  deploy_path: "/deploy",
  serve_app: false,
});
const busy = ref(false);

async function issue() {
  busy.value = true;
  try {
    await props.submit({
      ...form.value,
      email: form.value.email || undefined,
      domains: form.value.domains.split(/[,\s]+/).filter(Boolean),
      provider_id: Number(form.value.provider_id),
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
          providers.length ? undefined : 'Add DNS credentials in the DNS providers tab first.'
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
          <NativeSelectOption v-for="provider in providers" :key="provider.id" :value="provider.id">
            {{ provider.name }}
          </NativeSelectOption>
        </NativeSelect>
      </FormField>
      <FormField v-slot="{ id, label }" label="Deployment directory">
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
      <Button type="submit" class="w-full" :disabled="busy || !providers.length">
        {{ busy ? "Issuing certificate…" : "Issue certificate" }}
      </Button>
    </form>
  </SectionCard>
</template>
