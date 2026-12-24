<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { Check, Circle, CircleX, LoaderCircle } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Progress } from "@/components/ui/progress";
import type { Operation } from "@/composables/useProgress";
import { duration, progressPercent, stepStates, stepsFor } from "@/lib/progress";

/** Shows what an issue or renewal is doing while the person waits for it. */
const props = defineProps<{ operation: Operation | null }>();
const emit = defineEmits<{ dismiss: [] }>();

const open = computed(() => props.operation?.open ?? false);
const running = computed(() => props.operation?.state === "running");
const lines = computed(() => props.operation?.snapshot?.lines ?? []);
const percent = computed(() => (props.operation ? progressPercent(props.operation) : 0));
const steps = computed(() => (props.operation ? stepStates(props.operation) : stepsFor()));
const heading = computed(() => {
  if (props.operation?.state === "done") return "Finished";
  if (props.operation?.state === "failed") return "That did not work";
  return props.operation?.title ?? "";
});
const current = computed(() => {
  const operation = props.operation;
  const name = operation?.snapshot?.certificate;
  if (!operation || operation.total < 2 || !name) return "";
  const number = Math.min(operation.snapshot!.completed + 1, operation.total);
  return `Certificate ${number} of ${operation.total}: ${name}`;
});

const output = ref<HTMLElement | null>(null);
// The newest line stays in view as lines arrive.
watch(
  () => lines.value.length,
  async () => {
    await nextTick();
    if (output.value) output.value.scrollTop = output.value.scrollHeight;
  },
);
</script>

<template>
  <Dialog :open="open" @update:open="(value) => !value && emit('dismiss')">
    <DialogContent
      class="max-h-[90vh] grid-cols-[minmax(0,1fr)] overflow-y-auto sm:max-w-xl"
      :show-close-button="false"
      @interact-outside="(event) => event.preventDefault()"
    >
      <DialogHeader>
        <DialogTitle class="wrap-anywhere">{{ heading }}</DialogTitle>
        <DialogDescription>
          <template v-if="running">
            This can take a few minutes, because Let's Encrypt checks a DNS record that has to
            spread first. You can hide this window; the work carries on.
          </template>
          <template v-else>{{ operation?.title }}</template>
        </DialogDescription>
      </DialogHeader>

      <div class="grid gap-2">
        <Progress :model-value="percent" aria-label="Progress" />
        <p class="text-muted-foreground flex flex-wrap justify-between gap-2 text-xs">
          <span class="wrap-anywhere">{{ current }}</span>
          <span class="ml-auto">{{ duration(operation?.seconds ?? 0) }}</span>
        </p>
      </div>

      <ol class="grid gap-2" aria-label="Steps">
        <li
          v-for="step in steps"
          :key="step.label"
          class="flex items-center gap-2 text-sm"
          :class="{ 'text-muted-foreground': step.state === 'waiting' }"
          :aria-current="step.state === 'active' ? 'step' : undefined"
        >
          <Check v-if="step.state === 'done'" class="text-primary size-4" aria-hidden="true" />
          <LoaderCircle
            v-else-if="step.state === 'active'"
            class="text-primary size-4 animate-spin motion-reduce:animate-none"
            aria-hidden="true"
          />
          <CircleX
            v-else-if="step.state === 'failed'"
            class="text-destructive size-4"
            aria-hidden="true"
          />
          <Circle v-else class="size-4" aria-hidden="true" />
          {{ step.label }}
          <span class="sr-only">({{ step.state }})</span>
        </li>
      </ol>

      <div
        ref="output"
        role="log"
        aria-label="Latest output"
        tabindex="0"
        class="bg-muted text-muted-foreground focus-visible:ring-ring max-h-40 min-h-16 overflow-y-auto rounded-md p-3 font-mono text-xs wrap-anywhere whitespace-pre-wrap outline-none focus-visible:ring-2"
      >
        <p v-for="(line, index) in lines" :key="index">{{ line }}</p>
        <p v-if="!lines.length">
          {{ running ? "Waiting for the first line…" : "Nothing was reported." }}
        </p>
      </div>

      <p
        v-if="operation?.error"
        role="alert"
        class="text-destructive max-h-32 overflow-y-auto text-sm wrap-anywhere whitespace-pre-wrap"
      >
        {{ operation.error }}
      </p>

      <DialogFooter>
        <Button :variant="running ? 'outline' : 'default'" @click="emit('dismiss')">
          {{ running ? "Hide" : "Close" }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
