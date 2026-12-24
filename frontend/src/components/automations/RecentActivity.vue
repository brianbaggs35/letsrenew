<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { ScrollText, TriangleAlert } from "@lucide/vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, useSession } from "@/composables/useSession";
import { levelLabel, levelTone, logsUrl } from "@/lib/logs";
import type { LogEntry, LogPage } from "@/lib/types";

/** How many of the latest events one certificate's page shows; the Logs page has the rest. */
const SHOWN = 5;

const props = defineProps<{ certificateName: string }>();

const session = useSession();
const entries = ref<LogEntry[]>([]);
const loading = ref(true);
const error = ref("");
// Each load gets a number, so a slow answer for an earlier certificate can't replace a newer one.
let latestLoad = 0;

async function load() {
  const request = ++latestLoad;
  loading.value = true;
  try {
    const page = await session.api<LogPage>(
      logsUrl({ certificate: props.certificateName, level: "" }, undefined, SHOWN),
    );
    if (request !== latestLoad) return;
    entries.value = page.logs;
    error.value = "";
  } catch (reason) {
    if (request !== latestLoad) return;
    error.value = errorMessage(reason);
  }
  loading.value = false;
}

onMounted(load);
watch(() => props.certificateName, load);

const time = (entry: LogEntry) => new Date(entry.created_at).toLocaleString();
</script>

<template>
  <SectionCard title="Recent activity" description="The latest renewals, copies and hooks.">
    <template #actions>
      <Button as-child variant="outline" size="sm">
        <RouterLink :to="{ path: '/logs', query: { certificate: certificateName } }">
          <ScrollText aria-hidden="true" />
          All logs
        </RouterLink>
      </Button>
    </template>
    <EmptyState v-if="error" :icon="TriangleAlert">
      The activity could not be loaded: {{ error }}
      <template #action>
        <Button size="sm" variant="outline" @click="load">Try again</Button>
      </template>
    </EmptyState>
    <Skeleton v-else-if="loading" class="h-32 w-full rounded-lg" />
    <EmptyState v-else-if="!entries.length" :icon="ScrollText">
      Nothing has happened yet. Renewals and copies will show up here.
    </EmptyState>
    <ol v-else class="grid gap-3" aria-label="Recent events">
      <li
        v-for="entry in entries"
        :key="entry.id"
        class="hover:bg-muted/40 focus-within:ring-ring/50 relative min-w-0 rounded-lg border p-3 transition-colors focus-within:ring-3"
      >
        <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
          <StatusBadge :tone="levelTone[entry.level]">{{ levelLabel[entry.level] }}</StatusBadge>
          <time :datetime="entry.created_at" class="text-muted-foreground text-xs">
            {{ time(entry) }}
          </time>
        </div>
        <p class="mt-2 text-sm wrap-anywhere">
          <RouterLink
            :to="`/logs/${entry.id}`"
            class="underline-offset-4 outline-none after:absolute after:inset-0 hover:underline"
          >
            {{ entry.message }}
          </RouterLink>
        </p>
      </li>
    </ol>
  </SectionCard>
</template>
