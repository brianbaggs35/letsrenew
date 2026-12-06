<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Activity, RefreshCw } from "@lucide/vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import StatusBadge, { type Tone } from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { errorMessage, useSession } from "@/composables/useSession";
import { componentTone } from "@/lib/status";
import type { StatusReport } from "@/lib/types";

const session = useSession();
const report = ref<StatusReport | null>(null);
const loading = ref(false);
const error = ref("");

const overallTone = computed<Tone>(() =>
  report.value?.overall_status === "operational" ? "success" : "warning",
);

// Each check gets a number, so a slow answer can't replace a newer one.
let latestCheck = 0;

async function refreshStatus() {
  const check = ++latestCheck;
  loading.value = true;
  error.value = "";
  try {
    const answer = await session.api<StatusReport>("/api/status");
    if (check === latestCheck) report.value = answer;
  } catch (reason) {
    if (check === latestCheck) error.value = errorMessage(reason);
  } finally {
    if (check === latestCheck) loading.value = false;
  }
}

onMounted(refreshStatus);
</script>

<template>
  <PageHeader
    eyebrow="System"
    title="Status"
    description="Live health and runtime versions for the services that power LetsRenew."
  >
    <template #actions>
      <Button variant="outline" :aria-busy="loading" @click="refreshStatus">
        <RefreshCw :class="{ 'animate-spin': loading }" aria-hidden="true" />
        {{ loading ? "Checking…" : "Refresh" }}
      </Button>
    </template>
  </PageHeader>

  <Card aria-live="polite">
    <CardHeader class="flex flex-row items-center justify-between gap-4">
      <div>
        <CardTitle as="h2">System health</CardTitle>
        <p v-if="report" class="text-muted-foreground mt-1 text-sm">
          Last checked {{ new Date(report.checked_at).toLocaleString() }}
        </p>
        <p v-else class="text-muted-foreground mt-1 text-sm">
          {{ loading ? "Checking system health…" : "System health has not been checked." }}
        </p>
      </div>
      <StatusBadge v-if="report" :tone="overallTone">
        {{ report.overall_status === "operational" ? "All systems operational" : "Degraded" }}
      </StatusBadge>
      <Activity v-else class="text-muted-foreground size-5" aria-hidden="true" />
    </CardHeader>
    <CardContent>
      <p v-if="error" role="alert" class="text-destructive text-sm">{{ error }}</p>
      <div v-else-if="report" class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Card v-for="component in report.components" :key="component.name" class="bg-muted/30">
          <CardHeader class="flex flex-row items-start justify-between gap-3">
            <CardTitle as="h3" class="text-base">{{ component.name }}</CardTitle>
            <StatusBadge :tone="componentTone(component.status)">
              {{ component.status }}
            </StatusBadge>
          </CardHeader>
          <CardContent class="space-y-1">
            <p class="text-muted-foreground text-sm">{{ component.detail }}</p>
            <p class="text-sm">
              <span class="font-medium">Version:</span>{{ " "
              }}<span class="font-mono">{{ component.version ?? "Unavailable" }}</span>
            </p>
            <Button as-child variant="outline" size="sm" class="mt-3">
              <RouterLink
                :to="`/status/${component.slug}`"
                :aria-label="`Details for ${component.name}`"
              >
                Details
              </RouterLink>
            </Button>
          </CardContent>
        </Card>
      </div>
    </CardContent>
  </Card>
</template>
