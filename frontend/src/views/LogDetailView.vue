<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { useClipboard } from "@vueuse/core";
import { Check, Copy, ScrollText, TriangleAlert } from "@lucide/vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, errorMessage, useSession } from "@/composables/useSession";
import { injectWorkspace } from "@/composables/workspace-context";
import { levelLabel, levelTone, logText } from "@/lib/logs";
import type { LogEntry } from "@/lib/types";

const session = useSession();
const workspace = injectWorkspace();
const route = useRoute();
const id = computed(() => String(route.params.id));
// The older clipboard method also works when the app is opened over plain HTTP.
const { copy, copied } = useClipboard({ legacy: true });

const entry = ref<LogEntry | null>(null);
const loading = ref(true);
const missing = ref(false);
const error = ref("");
// Each load gets a number, so a slow answer for an earlier event can't replace a newer one.
let latestLoad = 0;

async function load() {
  const request = ++latestLoad;
  loading.value = true;
  try {
    const found = await session.api<LogEntry>(`/api/logs/${id.value}`);
    if (request !== latestLoad) return;
    entry.value = found;
    missing.value = false;
    error.value = "";
  } catch (reason) {
    if (request !== latestLoad) return;
    entry.value = null;
    missing.value = reason instanceof ApiError && reason.status === 404;
    error.value = missing.value ? "" : errorMessage(reason);
  }
  loading.value = false;
}

onMounted(load);
watch(id, (value) => {
  // Leaving for another page also changes the address; there is nothing to load then.
  if (route.name === "log" && value) void load();
});

const certificateId = computed(
  () => workspace.certificates.value.find((item) => item.name === entry.value?.certificate)?.id,
);
const facts = computed(() =>
  entry.value
    ? [
        { label: "Certificate", value: entry.value.certificate },
        { label: "When", value: new Date(entry.value.created_at).toLocaleString() },
      ]
    : [],
);
</script>

<template>
  <PageBreadcrumb :items="[{ label: 'Logs', to: '/logs' }, { label: `Event ${id}` }]" />

  <Skeleton v-if="loading" class="h-64 w-full rounded-xl" />
  <EmptyState v-else-if="error" :icon="TriangleAlert">
    The log could not be loaded: {{ error }}
    <template #action>
      <Button size="sm" variant="outline" @click="load">Try again</Button>
    </template>
  </EmptyState>
  <EmptyState v-else-if="missing || !entry" :icon="ScrollText">
    This log doesn't exist. Logs are removed after 90 days.
    <template #action>
      <Button as-child size="sm" variant="outline">
        <RouterLink to="/logs">Back to logs</RouterLink>
      </Button>
    </template>
  </EmptyState>
  <template v-else>
    <PageHeader eyebrow="Log event" :title="entry.message">
      <template #actions>
        <StatusBadge :tone="levelTone[entry.level]">{{ levelLabel[entry.level] }}</StatusBadge>
        <Button v-if="certificateId" as-child variant="outline">
          <RouterLink :to="`/certificates/${certificateId}`">View certificate</RouterLink>
        </Button>
        <Button as-child variant="outline">
          <RouterLink :to="{ path: '/logs', query: { certificate: entry.certificate } }">
            <ScrollText aria-hidden="true" />
            All its logs
          </RouterLink>
        </Button>
      </template>
    </PageHeader>

    <SectionCard title="Details">
      <DescriptionList :items="facts" />
    </SectionCard>

    <SectionCard
      title="Log output"
      :description="
        entry.detail
          ? 'What happened, followed by everything that was printed.'
          : 'This event printed no output.'
      "
    >
      <template #actions>
        <Button variant="outline" size="sm" @click="copy(logText(entry))">
          <component :is="copied ? Check : Copy" aria-hidden="true" />
          {{ copied ? "Copied" : "Copy" }}
        </Button>
        <output class="sr-only">{{ copied ? "Log copied to the clipboard" : "" }}</output>
      </template>
      <!-- A read-only text box scrolls with the keyboard and lets a part of it be selected. -->
      <Textarea
        :model-value="logText(entry)"
        :rows="Math.min(logText(entry).split('\n').length, 24)"
        class="bg-muted max-h-[32rem] font-mono text-xs md:text-xs"
        aria-label="Log output"
        readonly
      />
    </SectionCard>
  </template>
</template>
