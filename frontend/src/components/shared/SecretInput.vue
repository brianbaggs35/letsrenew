<script setup lang="ts">
import { Input } from "@/components/ui/input";

/**
 * A box for a key, token or other secret: hidden as it is typed, and kept away from password
 * managers, which would offer to save it as a login.
 */
const model = defineModel<string>({ default: "" });
defineProps<{ id?: string; ariaLabel?: string }>();
</script>

<template>
  <Input
    :id="id"
    :aria-label="ariaLabel"
    :model-value="model"
    type="password"
    autocomplete="new-password"
    autocapitalize="off"
    spellcheck="false"
    data-1p-ignore
    data-lpignore="true"
    @update:model-value="model = String($event)"
  />
</template>
