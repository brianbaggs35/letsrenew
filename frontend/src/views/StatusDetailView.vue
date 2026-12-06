<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { RefreshCw, ServerOff, TriangleAlert } from "@lucide/vue";
import DescriptionList from "@/components/shared/DescriptionList.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import PageBreadcrumb from "@/components/shared/PageBreadcrumb.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, errorMessage, useSession } from "@/composables/useSession";
import { componentTone } from "@/lib/status";
import type { StatusDetail } from "@/lib/types";

const session = useSession();
const route = useRoute();
const slug = computed(() => String(route.params.slug));

const detail = ref<StatusDetail | null>(null);
const loading = ref(true);
const missing = ref(false);
const error = ref("");
// Each load gets a number, so a slow answer for an earlier component can't replace a newer one.
let latestLoad = 0;

async function load() {
  const request = ++latestLoad;
  loading.value = true;
  try {
    const found = await session.api<StatusDetail>(`/api/status/${encodeURIComponent(slug.value)}`);
    if (request !== latestLoad) return;
    detail.value = found;
    missing.value = false;
    error.value = "";
  } catch (reason) {
    if (request !== latestLoad) return;
    detail.value = null;
    missing.value = reason instanceof ApiError && reason.status === 404;
    error.value = missing.value ? "" : errorMessage(reason);
  }
  loading.value = false;
}

onMounted(load);
watch(slug, load);

const overview = computed(() =>
  detail.value
    ? [
        { label: "Health", value: detail.value.detail },
        { label: "Version", value: detail.value.version ?? "Unavailable" },
        { label: "Last checked", value: new Date(detail.value.checked_at).toLocaleString() },
      ]
    : [],
);
</script>

<template>
  <PageBreadcrumb
    :items="[{ label: 'Status', to: '/status' }, { label: detail?.name ?? 'Component' }]"
  />

  <template v-if="detail">
    <PageHeader eyebrow="Status" :title="detail.name" :description="detail.about">
      <template #actions>
        <StatusBadge :tone="componentTone(detail.status)">{{ detail.status }}</StatusBadge>
        <Button variant="outline" :aria-busy="loading" @click="load">
          <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
          {{ loading ? "Checking…" : "Check again" }}
        </Button>
      </template>
    </PageHeader>

    <div class="grid items-start gap-6 lg:grid-cols-2">
      <SectionCard title="Overview" description="How it is doing right now.">
        <DescriptionList :items="overview" />
      </SectionCard>
      <SectionCard title="Details" description="What it is running with.">
        <DescriptionList :items="detail.facts" />
      </SectionCard>
    </div>
  </template>
  <Skeleton v-else-if="loading" class="h-64 w-full rounded-xl" />
  <EmptyState v-else-if="missing" :icon="ServerOff">
    This component doesn't exist.
    <template #action>
      <Button as-child size="sm" variant="outline">
        <RouterLink to="/status">Back to status</RouterLink>
      </Button>
    </template>
  </EmptyState>
  <EmptyState v-else :icon="TriangleAlert">
    The status could not be loaded: {{ error }}
    <template #action>
      <Button size="sm" variant="outline" @click="load">Try again</Button>
    </template>
  </EmptyState>
</template>
