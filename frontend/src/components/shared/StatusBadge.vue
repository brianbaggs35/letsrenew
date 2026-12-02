<script setup lang="ts">
import { Badge } from "@/components/ui/badge";
import type { BadgeVariants } from "@/components/ui/badge";

/** A short coloured status label. `tone` picks the colour: success, warning, danger or neutral. */
export type Tone = "success" | "warning" | "danger" | "neutral" | "brand";

defineProps<{ tone: Tone }>();

const variants: Record<Tone, BadgeVariants["variant"]> = {
  success: "success",
  warning: "warning",
  danger: "danger",
  neutral: "secondary",
  brand: "default",
};
</script>

<template>
  <Badge :variant="variants[tone]"><slot /></Badge>
</template>
