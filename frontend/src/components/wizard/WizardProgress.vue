<script setup lang="ts">
import { computed } from "vue";
import { Progress } from "@/components/ui/progress";

/** Shows where a multi-step wizard is: a progress bar, the current step and the list of steps. */
const props = defineProps<{ steps: readonly string[]; current: number }>();

const percent = computed(() => ((props.current + 1) / props.steps.length) * 100);
</script>

<template>
  <div class="grid gap-3">
    <div class="flex items-baseline justify-between gap-3 text-sm">
      <p class="font-medium">Step {{ current + 1 }} of {{ steps.length }}: {{ steps[current] }}</p>
      <p class="text-muted-foreground tabular-nums">{{ Math.round(percent) }}%</p>
    </div>
    <Progress :model-value="percent" aria-label="Progress through the steps" />
    <ol class="grid gap-2 text-xs sm:grid-cols-4">
      <li
        v-for="(step, index) in steps"
        :key="step"
        :aria-current="index === current ? 'step' : undefined"
        :class="index <= current ? 'text-foreground font-medium' : 'text-muted-foreground'"
      >
        {{ index + 1 }}. {{ step }}
      </li>
    </ol>
  </div>
</template>
