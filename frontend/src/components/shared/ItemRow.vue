<script setup lang="ts">
/** A bordered row for one item in a list. With `to`, the title links to a page. Badges go in `meta`, buttons in `actions`. */
defineProps<{ title: string; subtitle?: string; to?: string }>();
</script>

<template>
  <article class="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-3 rounded-lg border p-4">
    <div class="min-w-0 flex-1 basis-48">
      <p class="truncate font-medium">
        <RouterLink
          v-if="to"
          :to="to"
          class="hover:text-primary focus-visible:ring-ring rounded-sm underline underline-offset-4 outline-none focus-visible:ring-2"
        >
          {{ title }}
        </RouterLink>
        <template v-else>{{ title }}</template>
      </p>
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
