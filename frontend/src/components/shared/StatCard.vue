<script setup lang="ts">
import type { Component } from "vue";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

/** One headline number with an icon and a label; shows a skeleton while `loading`. */
defineProps<{
  label: string;
  value: number | string;
  icon: Component;
  tone?: string;
  loading?: boolean;
}>();
</script>

<template>
  <Card class="gap-2 py-4">
    <CardContent class="flex items-center gap-3 px-4">
      <component
        :is="icon"
        :class="['size-5 shrink-0', tone ?? 'text-primary']"
        aria-hidden="true"
      />
      <div class="min-w-0">
        <Skeleton v-if="loading" class="h-7 w-10" />
        <p v-else class="text-2xl leading-none font-semibold tabular-nums">{{ value }}</p>
        <p class="text-muted-foreground mt-1 text-xs leading-tight">{{ label }}</p>
      </div>
    </CardContent>
  </Card>
</template>
