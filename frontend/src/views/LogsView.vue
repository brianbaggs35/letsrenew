<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { RefreshCw, ScrollText, TriangleAlert } from "@lucide/vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import FormField from "@/components/shared/FormField.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, useSession } from "@/composables/useSession";
import { injectWorkspace } from "@/composables/workspace-context";
import { isLogLevel, levelLabel, levelTone, logsUrl } from "@/lib/logs";
import type { LogEntry, LogPage } from "@/lib/types";

const session = useSession();
const workspace = injectWorkspace();
const route = useRoute();
const router = useRouter();

// The filters live in the address, so a certificate page can link to its own logs.
const certificate = computed(() =>
  typeof route.query.certificate === "string" ? route.query.certificate : "",
);
const level = computed(() => (isLogLevel(route.query.level) ? route.query.level : ""));

const entries = ref<LogEntry[]>([]);
const hasMore = ref(false);
const loading = ref(true);
const loadingMore = ref(false);
const error = ref("");
// Each load gets a number, so a slow answer for an earlier filter can't replace a newer one.
let latestLoad = 0;

const certificateNames = computed(() => {
  const names = workspace.certificates.value.map((item) => item.name);
  return certificate.value && !names.includes(certificate.value)
    ? [...names, certificate.value]
    : names;
});
const trackedIds = computed(
  () => new Map(workspace.certificates.value.map((item) => [item.name, item.id])),
);

async function load(more = false) {
  const request = ++latestLoad;
  const filter = { certificate: certificate.value, level: level.value };
  if (more) loadingMore.value = true;
  else loading.value = true;
  try {
    const page = await session.api<LogPage>(
      logsUrl(filter, more ? entries.value.at(-1)?.id : undefined),
    );
    if (request !== latestLoad) return;
    entries.value = more ? [...entries.value, ...page.logs] : page.logs;
    hasMore.value = page.has_more;
    error.value = "";
  } catch (reason) {
    if (request !== latestLoad) return;
    error.value = errorMessage(reason);
  }
  loading.value = false;
  loadingMore.value = false;
}

function filterBy(name: "certificate" | "level", value: string) {
  void router.replace({ query: { ...route.query, [name]: value || undefined } });
}

onMounted(() => load());
watch([certificate, level], () => load());

const time = (entry: LogEntry) => new Date(entry.created_at).toLocaleString();
</script>

<template>
  <PageHeader
    eyebrow="System"
    title="Logs"
    description="What happened to each certificate: issues, renewals, copies and hooks, newest first."
  >
    <template #actions>
      <Button variant="outline" :aria-busy="loading" @click="load()">
        <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
        Refresh
      </Button>
    </template>
  </PageHeader>

  <SectionCard title="Events">
    <div class="grid gap-5">
      <form role="search" class="grid gap-4 sm:grid-cols-2" @submit.prevent>
        <FormField v-slot="{ id, label }" label="Certificate">
          <NativeSelect
            :id="id"
            :model-value="certificate"
            :aria-label="label"
            class="w-full"
            @update:model-value="filterBy('certificate', String($event))"
          >
            <NativeSelectOption value="">All certificates</NativeSelectOption>
            <NativeSelectOption v-for="name in certificateNames" :key="name" :value="name">
              {{ name }}
            </NativeSelectOption>
          </NativeSelect>
        </FormField>
        <FormField v-slot="{ id, label }" label="Level">
          <NativeSelect
            :id="id"
            :model-value="level"
            :aria-label="label"
            class="w-full"
            @update:model-value="filterBy('level', String($event))"
          >
            <NativeSelectOption value="">All levels</NativeSelectOption>
            <NativeSelectOption value="error">Errors</NativeSelectOption>
            <NativeSelectOption value="warning">Warnings</NativeSelectOption>
            <NativeSelectOption value="info">Info</NativeSelectOption>
          </NativeSelect>
        </FormField>
      </form>

      <EmptyState v-if="error" :icon="TriangleAlert">
        The logs could not be loaded: {{ error }}
        <template #action>
          <Button size="sm" variant="outline" @click="load()">Try again</Button>
        </template>
      </EmptyState>
      <Skeleton v-else-if="loading" class="h-48 w-full rounded-lg" />
      <EmptyState v-else-if="!entries.length" :icon="ScrollText">
        {{
          certificate || level
            ? "Nothing matches these filters."
            : "Nothing has happened yet. Issues, renewals and copies will show up here."
        }}
      </EmptyState>
      <ol v-else class="grid gap-3" aria-label="Log events">
        <li v-for="entry in entries" :key="entry.id" class="min-w-0 rounded-lg border p-4">
          <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
            <StatusBadge :tone="levelTone[entry.level]">{{ levelLabel[entry.level] }}</StatusBadge>
            <RouterLink
              v-if="trackedIds.has(entry.certificate)"
              :to="`/certificates/${trackedIds.get(entry.certificate)}`"
              class="hover:text-primary min-w-0 font-medium wrap-anywhere underline-offset-4 hover:underline"
            >
              {{ entry.certificate }}
            </RouterLink>
            <span v-else class="min-w-0 font-medium wrap-anywhere">{{ entry.certificate }}</span>
            <time :datetime="entry.created_at" class="text-muted-foreground ml-auto text-xs">
              {{ time(entry) }}
            </time>
          </div>
          <p class="mt-2 text-sm wrap-anywhere">{{ entry.message }}</p>
          <pre
            v-if="entry.detail"
            tabindex="0"
            :aria-label="`Details for ${entry.message}`"
            class="bg-muted text-muted-foreground focus-visible:ring-ring mt-2 max-h-40 overflow-auto rounded-md p-3 text-xs wrap-anywhere whitespace-pre-wrap focus-visible:ring-2 focus-visible:outline-none"
            >{{ entry.detail }}</pre>
        </li>
      </ol>
      <div v-if="hasMore && !error" class="flex justify-center">
        <Button variant="outline" :disabled="loadingMore" @click="load(true)">
          {{ loadingMore ? "Loading…" : "Show older events" }}
        </Button>
      </div>
    </div>
  </SectionCard>
</template>
