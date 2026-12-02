<script setup lang="ts">
/** Labels and their values, such as the facts about one certificate. An empty value shows a dash. */
defineProps<{ items: { label: string; value?: string | null }[] }>();
</script>

<template>
  <dl class="grid gap-x-6 gap-y-4 sm:grid-cols-2">
    <div v-for="item in items" :key="item.label" class="min-w-0">
      <dt class="text-muted-foreground text-xs font-medium tracking-wide uppercase">
        {{ item.label }}
      </dt>
      <dd class="mt-1 text-sm break-words">
        {{ item.value || "—" }}
      </dd>
    </div>
  </dl>
</template>
