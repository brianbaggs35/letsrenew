<script setup lang="ts">
import { ref } from "vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";

const props = defineProps<{ submit: (body: unknown) => Promise<boolean> }>();

const form = ref({ name: "", cert_path: "", key_path: "" });

async function importCertificate() {
  await props.submit({ ...form.value, key_path: form.value.key_path || null });
}
</script>

<template>
  <Card>
    <CardHeader>
      <CardTitle as="h2">Add an existing certificate</CardTitle>
      <CardDescription>Watch a certificate you already have for expiration.</CardDescription>
    </CardHeader>
    <CardContent>
      <form class="grid gap-4" @submit.prevent="importCertificate">
        <Field>
          <FieldLabel for="import-name">Label</FieldLabel>
          <Input
            id="import-name"
            aria-label="Label"
            v-model="form.name"
            placeholder="Internal API"
            required
          />
        </Field>
        <Field>
          <FieldLabel for="import-cert">Certificate file path</FieldLabel>
          <Input
            id="import-cert"
            aria-label="Certificate file path"
            v-model="form.cert_path"
            placeholder="/certificates/live/example.com/fullchain.pem"
            required
          />
        </Field>
        <Field>
          <FieldLabel for="import-key">
            Private key file path
            <span class="text-muted-foreground font-normal">(optional for monitoring)</span>
          </FieldLabel>
          <Input
            id="import-key"
            aria-label="Private key file path"
            v-model="form.key_path"
            placeholder="/certificates/live/example.com/privkey.pem"
          />
        </Field>
        <Button type="submit" variant="secondary" class="w-full">Add certificate</Button>
        <FieldDescription>
          Imported certificates are monitored only. To renew one with LetsRenew, issue a certificate
          using the same label and set its deployment directory to this certificate's directory.
        </FieldDescription>
      </form>
    </CardContent>
  </Card>
</template>
