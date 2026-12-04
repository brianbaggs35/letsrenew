<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Activity, RefreshCw } from "@lucide/vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import StatusBadge, { type Tone } from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { errorMessage, useSession } from "@/composables/useSession";

type ComponentStatus = {
  name: string;
  status: "operational" | "degraded" | "down" | "unavailable";
  version: string | null;
  detail: string;
};

type StatusReport = {
  overall_status: "operational" | "degraded";
  checked_at: string;
  components: ComponentStatus[];
};

const session = useSession();
const report = ref<StatusReport | null>(null);
const loading = ref(false);
const error = ref("");

const overallTone = computed<Tone>(() =>
  report.value?.overall_status === "operational" ? "success" : "warning",
);

function statusTone(status: ComponentStatus["status"]): Tone {
  if (status === "operational") return "success";
  if (status === "down") return "danger";
  return "warning";
}

async function refreshStatus() {
  loading.value = true;
  error.value = "";
  try {
    report.value = await session.api<StatusReport>("/api/status");
  } catch (reason) {
    error.value = errorMessage(reason);
  } finally {
    loading.value = false;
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
      <Button variant="outline" :disabled="loading" @click="refreshStatus">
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
            <StatusBadge :tone="statusTone(component.status)">
              {{ component.status }}
            </StatusBadge>
          </CardHeader>
          <CardContent class="space-y-1">
            <p class="text-muted-foreground text-sm">{{ component.detail }}</p>
            <p class="text-sm">
              <span class="font-medium">Version:</span>
              <span class="font-mono">{{ component.version ?? "Unavailable" }}</span>
            </p>
          </CardContent>
        </Card>
      </div>
    </CardContent>
  </Card>
</template>
