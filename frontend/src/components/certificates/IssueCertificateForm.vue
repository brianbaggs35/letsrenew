<script setup lang="ts">
import { ref } from "vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import type { Provider } from "@/lib/types";

const props = defineProps<{
  providers: Provider[];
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
      domains: form.value.domains.split(/[,\s]+/).filter(Boolean),
      provider_id: Number(form.value.provider_id),
    });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <Card>
    <CardHeader>
      <CardTitle as="h2">Issue with Let's Encrypt</CardTitle>
      <CardDescription
        >Validated over DNS, so it works for wildcards and private hosts.</CardDescription
      >
    </CardHeader>
    <CardContent>
      <form class="grid gap-4" @submit.prevent="issue">
        <Field>
          <FieldLabel for="issue-name">Certificate name</FieldLabel>
          <Input
            id="issue-name"
            v-model="form.name"
            aria-label="Certificate name"
            placeholder="example.com"
            required
          />
        </Field>
        <Field>
          <FieldLabel for="issue-domains">Domains</FieldLabel>
          <Textarea
            id="issue-domains"
            v-model="form.domains"
            aria-label="Domains"
            placeholder="example.com, www.example.com"
            required
            rows="2"
          />
        </Field>
        <Field>
          <FieldLabel for="issue-email">Account email</FieldLabel>
          <Input
            id="issue-email"
            v-model="form.email"
            aria-label="Account email"
            type="email"
            required
          />
        </Field>
        <Field>
          <FieldLabel for="issue-provider">DNS provider</FieldLabel>
          <NativeSelect
            id="issue-provider"
            v-model="form.provider_id"
            aria-label="DNS provider"
            class="w-full"
            required
          >
            <NativeSelectOption :value="0" disabled>Select provider</NativeSelectOption>
            <NativeSelectOption
              v-for="provider in providers"
              :key="provider.id"
              :value="provider.id"
            >
              {{ provider.name }}
            </NativeSelectOption>
          </NativeSelect>
          <FieldDescription v-if="!providers.length">
            Add DNS credentials in the DNS providers tab first.
          </FieldDescription>
        </Field>
        <Field>
          <FieldLabel for="issue-deploy">Deployment directory</FieldLabel>
          <Input
            id="issue-deploy"
            v-model="form.deploy_path"
            aria-label="Deployment directory"
            :disabled="form.serve_app"
            placeholder="/deploy/example.com"
          />
        </Field>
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
    </CardContent>
  </Card>
</template>
