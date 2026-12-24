<script setup lang="ts">
/** The title block at the top of a page: a small label, the heading, a description and optional actions. */
defineProps<{ eyebrow?: string; title: string; description?: string }>();
</script>

<template>
  <div class="flex flex-wrap items-end justify-between gap-4">
    <div class="min-w-0">
      <p v-if="eyebrow" class="text-primary text-xs font-semibold tracking-widest uppercase">
        {{ eyebrow }}
      </p>
      <h1 class="mt-1 text-3xl font-semibold tracking-tight text-balance wrap-anywhere sm:text-4xl">
        {{ title }}
      </h1>
      <p v-if="description" class="text-muted-foreground mt-2 max-w-2xl text-pretty">
        {{ description }}
      </p>
    </div>
    <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2">
      <slot name="actions" />
    </div>
  </div>
</template>
