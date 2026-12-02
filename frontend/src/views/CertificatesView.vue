<script setup lang="ts">
import { computed, ref } from "vue";
import { Plus, RefreshCw, SearchX, ShieldQuestionMark } from "@lucide/vue";
import CertificateFilters from "@/components/certificates/CertificateFilters.vue";
import CertificateTable from "@/components/certificates/CertificateTable.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import PageHeader from "@/components/shared/PageHeader.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  filterCertificates,
  noFilter,
  sortCertificates,
  type CertificateFilter,
  type CertificateSort,
} from "@/lib/certificate-filters";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();

const filter = ref<CertificateFilter>(noFilter());
const sort = ref<CertificateSort>("expires");
const shown = computed(() =>
  sortCertificates(filterCertificates(workspace.certificates.value, filter.value), sort.value),
);

const removing = ref<number | null>(null);
const removingName = computed(
  () => workspace.certificates.value.find((item) => item.id === removing.value)?.name ?? "",
);
// The dialog closes itself before `confirm` fires, so the id stays set after it closes.
const confirmOpen = ref(false);

function askToRemove(id: number) {
  removing.value = id;
  confirmOpen.value = true;
}

function confirmRemove() {
  if (removing.value !== null) void workspace.remove(removing.value);
}
</script>

<template>
  <PageHeader
    eyebrow="Certificates"
    title="Every certificate, in one place."
    description="Local and remote certificates with when they were issued and when they expire. Expiry is checked every 6 hours, and managed certificates renew themselves."
  >
    <template #actions>
      <Button as-child>
        <RouterLink to="/certificates/new"><Plus aria-hidden="true" />New certificate</RouterLink>
      </Button>
      <Button as-child variant="outline">
        <RouterLink to="/certificates/renew"
          ><RefreshCw aria-hidden="true" />Renew several</RouterLink
        >
      </Button>
    </template>
  </PageHeader>

  <SectionCard title="Your certificates">
    <div class="grid gap-5">
      <template v-if="workspace.loading.value && !workspace.certificates.value.length">
        <Skeleton v-for="n in 3" :key="n" class="h-14 w-full rounded-lg" />
      </template>
      <EmptyState v-else-if="!workspace.certificates.value.length" :icon="ShieldQuestionMark">
        No certificates tracked yet. Issue a Let's Encrypt certificate, or add one you already have
        to watch its expiry.
        <template #action>
          <Button as-child size="sm">
            <RouterLink to="/certificates/new">Add your first certificate</RouterLink>
          </Button>
        </template>
      </EmptyState>
      <template v-else>
        <CertificateFilters
          v-model:filter="filter"
          v-model:sort="sort"
          :shown="shown.length"
          :total="workspace.certificates.value.length"
          @clear="filter = noFilter()"
        />
        <EmptyState v-if="!shown.length" :icon="SearchX">
          No certificates match these filters.
          <template #action>
            <Button size="sm" variant="outline" @click="filter = noFilter()">Clear filters</Button>
          </template>
        </EmptyState>
        <CertificateTable
          v-else
          :certificates="shown"
          @renew="workspace.renew"
          @check="workspace.checkCertificate"
          @remove="askToRemove"
        />
      </template>
    </div>
    <ConfirmDialog
      v-model:open="confirmOpen"
      :title="`Stop tracking ${removingName}?`"
      description="Let's Renew will no longer monitor or renew this certificate. The certificate files are not deleted."
      confirm-label="Stop tracking"
      destructive
      @confirm="confirmRemove"
    />
  </SectionCard>
</template>
