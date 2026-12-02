<script setup lang="ts">
import { ref, watch } from "vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { FieldDescription } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { injectWorkspace } from "@/composables/workspace-context";
import { useId } from "vue";

const workspace = injectWorkspace();
const form = ref({ ...workspace.settings.value });
const stagingId = useId();
const busy = ref(false);

// Settings arrive after sign-in, so the form follows them until it is edited and saved.
watch(workspace.settings, (saved) => (form.value = { ...saved }));

async function save() {
  busy.value = true;
  try {
    await workspace.saveSettings({
      ...form.value,
      renew_before_days: Number(form.value.renew_before_days),
    });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <SectionCard
    title="Let's Encrypt account"
    description="Used whenever you issue a certificate, and for the automatic renewals."
  >
    <form class="grid max-w-xl gap-5" @submit.prevent="save">
      <FormField
        v-slot="{ id, label }"
        label="Account email"
        description="Let's Encrypt sends expiry warnings and important notices here. Leave empty to enter one each time you issue a certificate."
      >
        <Input
          :id="id"
          v-model="form.acme_email"
          :aria-label="label"
          type="email"
          autocomplete="email"
          placeholder="admin@example.com"
        />
      </FormField>
      <FormField
        v-slot="{ id, label }"
        label="Renew this many days before expiry"
        description="Managed certificates are renewed automatically once they have this many days left. Let's Encrypt certificates last 90 days."
      >
        <Input
          :id="id"
          v-model="form.renew_before_days"
          :aria-label="label"
          type="number"
          min="1"
          max="89"
          required
          class="w-28"
        />
      </FormField>
      <div class="flex items-start gap-3">
        <Switch
          :id="stagingId"
          v-model="form.acme_staging"
          aria-label="Use the staging environment"
        />
        <div class="grid gap-1">
          <label :for="stagingId" class="text-sm leading-none font-medium">
            Use the staging environment
          </label>
          <FieldDescription>
            Issues test certificates that browsers do not trust, without Let's Encrypt's rate
            limits. Turn it off for real certificates.
          </FieldDescription>
        </div>
      </div>
      <Button type="submit" class="w-fit" :disabled="busy">
        {{ busy ? "Saving…" : "Save settings" }}
      </Button>
    </form>
  </SectionCard>
</template>
