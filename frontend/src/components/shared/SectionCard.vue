<script setup lang="ts">
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** A titled panel: the building block of every page. The `actions` slot sits beside the title. */
defineProps<{ title: string; description?: string }>();
</script>

<template>
  <Card>
    <CardHeader>
      <CardTitle as="h2">{{ title }}</CardTitle>
      <CardDescription v-if="description">{{ description }}</CardDescription>
      <div
        v-if="$slots.actions"
        class="col-start-2 row-span-2 row-start-1 self-start justify-self-end"
      >
        <slot name="actions" />
      </div>
    </CardHeader>
    <CardContent>
      <slot />
    </CardContent>
  </Card>
</template>
