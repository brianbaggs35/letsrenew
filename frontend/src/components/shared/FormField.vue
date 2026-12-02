<script setup lang="ts">
import { useId } from "vue";
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field";

/**
 * A labelled form control. The control goes in the default slot and must use the `id` it is given,
 * so the label, hint and error are tied to it for screen readers.
 */
defineProps<{ label: string; optional?: boolean; description?: string; error?: string }>();

const id = useId();
</script>

<template>
  <Field :data-invalid="error ? true : undefined">
    <FieldLabel :for="id">
      {{ label }}
      <span v-if="optional" class="text-muted-foreground font-normal">(optional)</span>
    </FieldLabel>
    <slot :id="id" :label="label" :described-by="`${id}-hint`" :invalid="Boolean(error)" />
    <FieldDescription v-if="description" :id="`${id}-hint`">{{ description }}</FieldDescription>
    <FieldError v-if="error" role="alert">{{ error }}</FieldError>
  </Field>
</template>
