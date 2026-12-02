<script setup lang="ts">
/** A bordered row for one item in a list. Put the main text in the default slot, the rest in `meta` and `actions`. */
defineProps<{ title: string; subtitle?: string }>();
</script>

<template>
  <article class="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-lg border p-4">
    <div class="min-w-0 flex-1 basis-48">
      <p class="truncate font-medium">{{ title }}</p>
      <p v-if="subtitle" class="text-muted-foreground truncate text-sm">{{ subtitle }}</p>
    </div>
    <div v-if="$slots.meta" class="flex flex-wrap items-center gap-2">
      <slot name="meta" />
    </div>
    <div v-if="$slots.actions" class="ml-auto flex items-center gap-1">
      <slot name="actions" />
    </div>
  </article>
</template>
