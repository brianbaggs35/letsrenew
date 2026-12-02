<script setup lang="ts">
import { computed, ref } from "vue";
import { ShieldQuestionMark } from "@lucide/vue";
import CertificateRow from "@/components/certificates/CertificateRow.vue";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import EmptyState from "@/components/shared/EmptyState.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Skeleton } from "@/components/ui/skeleton";
import type { Certificate } from "@/lib/types";

const props = defineProps<{ certificates: Certificate[]; loading: boolean }>();
const emit = defineEmits<{ renew: [id: number]; check: [id: number]; remove: [id: number] }>();

const removing = ref<number | null>(null);
const removingName = computed(
  () => props.certificates.find((certificate) => certificate.id === removing.value)?.name ?? "",
);
// The dialog closes itself before `confirm` fires, so the id stays set after it closes.
const confirmOpen = ref(false);

function askToRemove(id: number) {
  removing.value = id;
  confirmOpen.value = true;
}

function confirmRemove() {
  if (removing.value !== null) emit("remove", removing.value);
}
</script>

<template>
  <SectionCard
    title="Your certificates"
    description="Expiration is checked every 6 hours; managed certificates renew themselves."
  >
    <div class="grid gap-3">
      <template v-if="loading && !certificates.length">
        <Skeleton v-for="n in 3" :key="n" class="h-[4.5rem] w-full rounded-lg" />
      </template>
      <EmptyState v-else-if="!certificates.length" :icon="ShieldQuestionMark">
        No certificates tracked yet. Import one to monitor it or issue a new Let's Encrypt
        certificate.
      </EmptyState>
      <CertificateRow
        v-for="certificate in certificates"
        :key="certificate.id"
        :certificate="certificate"
        @renew="$emit('renew', certificate.id)"
        @check="$emit('check', certificate.id)"
        @remove="askToRemove(certificate.id)"
      />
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
