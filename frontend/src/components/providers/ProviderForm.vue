<script setup lang="ts">
import { ref } from "vue";
import { toast } from "vue-sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import { errorMessage } from "@/composables/useSession";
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

async function save() {
  let credentials: unknown;
  let options: unknown;
  try {
    credentials = JSON.parse(form.value.credentials);
    options = JSON.parse(form.value.options);
  } catch (reason) {
    toast.error(errorMessage(reason));
    return;
  }
  await props.submit({ ...form.value, credentials, options });
}
</script>

<template>
  <Card>
    <CardHeader>
      <CardTitle as="h2">Configure a DNS provider</CardTitle>
      <CardDescription>
        Provider plugins are installed from PyPI into the container when you install or issue a
        certificate.
      </CardDescription>
    </CardHeader>
    <CardContent>
      <form class="grid gap-4" @submit.prevent="save">
        <Field>
          <FieldLabel for="provider-preset">Provider preset</FieldLabel>
          <NativeSelect
            id="provider-preset"
            v-model="preset"
            aria-label="Provider preset"
            class="w-full"
            @change="choosePreset"
          >
            <NativeSelectOption value="">Custom plugin…</NativeSelectOption>
            <NativeSelectOption v-for="item in catalog" :key="item.plugin" :value="item.plugin">
              {{ item.name }}
            </NativeSelectOption>
          </NativeSelect>
        </Field>
        <Field>
          <FieldLabel for="provider-name">Configuration name</FieldLabel>
          <Input id="provider-name" v-model="form.name" aria-label="Configuration name" required />
        </Field>
        <div class="grid gap-4 sm:grid-cols-2">
          <Field>
            <FieldLabel for="provider-plugin">Plugin identifier</FieldLabel>
            <Input
              id="provider-plugin"
              v-model="form.plugin"
              aria-label="Plugin identifier"
              placeholder="ionos"
              required
            />
          </Field>
          <Field>
            <FieldLabel for="provider-package">Python package</FieldLabel>
            <Input
              id="provider-package"
              v-model="form.package"
              aria-label="Python package"
              placeholder="certbot-dns-ionos"
              required
            />
          </Field>
        </div>
        <Field>
          <FieldLabel for="provider-credentials">Credentials JSON</FieldLabel>
          <Textarea
            id="provider-credentials"
            v-model="form.credentials"
            aria-label="Credentials JSON"
            class="font-mono"
            rows="4"
            placeholder='{"dns_ionos_prefix":"…","dns_ionos_secret":"…"}'
          />
        </Field>
        <Field>
          <FieldLabel for="provider-options">
            Plugin options JSON <span class="text-muted-foreground font-normal">(optional)</span>
          </FieldLabel>
          <Textarea
            id="provider-options"
            v-model="form.options"
            aria-label="Plugin options JSON"
            class="font-mono"
            rows="3"
            placeholder='{"propagation-seconds":"60"}'
          />
        </Field>
        <Button type="submit" class="w-full">Save encrypted credentials</Button>
      </form>
    </CardContent>
  </Card>
</template>
