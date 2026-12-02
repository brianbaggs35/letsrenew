<script setup lang="ts">
import { computed } from "vue";

/** A thin horizontal bar showing how full something is. `tone` picks the colour. */
const props = defineProps<{
  value: number;
  label: string;
  tone: "success" | "warning" | "danger" | "neutral";
}>();

const percent = computed(() => Math.min(100, Math.max(0, Math.round(props.value))));
const colours = {
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-destructive",
  neutral: "bg-muted-foreground",
};
</script>

<template>
  <div
    role="progressbar"
    :aria-label="label"
    aria-valuemin="0"
    aria-valuemax="100"
    :aria-valuenow="percent"
    class="bg-muted h-1.5 w-full overflow-hidden rounded-full"
  >
    <div
      :class="['h-full rounded-full transition-all', colours[tone]]"
      :style="{ width: `${percent}%` }"
    />
  </div>
</template>
