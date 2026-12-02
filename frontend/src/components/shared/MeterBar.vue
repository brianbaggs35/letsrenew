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
  success: "[&::-webkit-progress-value]:bg-success [&::-moz-progress-bar]:bg-success",
  warning: "[&::-webkit-progress-value]:bg-warning [&::-moz-progress-bar]:bg-warning",
  danger: "[&::-webkit-progress-value]:bg-destructive [&::-moz-progress-bar]:bg-destructive",
  neutral:
    "[&::-webkit-progress-value]:bg-muted-foreground [&::-moz-progress-bar]:bg-muted-foreground",
};
</script>

<template>
  <progress
    :aria-label="label"
    max="100"
    :value="percent"
    :class="[
      'bg-muted [&::-webkit-progress-bar]:bg-muted h-1.5 w-full appearance-none overflow-hidden rounded-full border-0 [&::-webkit-progress-value]:rounded-full [&::-webkit-progress-value]:transition-all',
      colours[tone],
    ]"
  />
</template>
