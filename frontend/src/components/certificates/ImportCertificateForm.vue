<script setup lang="ts">
import { ref } from "vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { FieldDescription } from "@/components/ui/field";
import { Input } from "@/components/ui/input";

const props = defineProps<{ submit: (body: unknown) => Promise<boolean> }>();

const form = ref({ name: "", cert_path: "", key_path: "" });

async function importCertificate() {
  await props.submit({ ...form.value, key_path: form.value.key_path || null });
}
</script>

<template>
  <SectionCard
    title="Add an existing certificate"
    description="Watch a certificate you already have for expiration."
  >
    <form class="grid gap-4" @submit.prevent="importCertificate">
      <FormField v-slot="{ id, label }" label="Label">
        <Input
          :id="id"
          v-model="form.name"
          :aria-label="label"
          placeholder="Internal API"
          required
        />
      </FormField>
      <FormField v-slot="{ id, label }" label="Certificate file path">
        <Input
          :id="id"
          v-model="form.cert_path"
          :aria-label="label"
          placeholder="/certificates/live/example.com/fullchain.pem"
          required
        />
      </FormField>
      <FormField v-slot="{ id, label }" label="Private key file path" optional>
        <Input
          :id="id"
          v-model="form.key_path"
          :aria-label="label"
          placeholder="/certificates/live/example.com/privkey.pem"
        />
      </FormField>
      <Button type="submit" variant="secondary" class="w-full">Add certificate</Button>
      <FieldDescription>
        Imported certificates are monitored only. To renew one with LetsRenew, issue a certificate
        using the same label and set its deployment directory to this certificate's directory.
      </FieldDescription>
    </form>
  </SectionCard>
</template>
