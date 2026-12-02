<script setup lang="ts">
import { ShieldQuestionMark } from "@lucide/vue";
import CertificateRow from "@/components/certificates/CertificateRow.vue";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import type { Certificate } from "@/lib/types";

defineProps<{ certificates: Certificate[]; loading: boolean }>();
defineEmits<{ renew: [id: number]; remove: [id: number] }>();
</script>

<template>
  <Card>
    <CardHeader>
      <CardTitle as="h2">Your certificates</CardTitle>
      <CardDescription
        >Expiration is checked every 6 hours; managed certificates renew
        themselves.</CardDescription
      >
    </CardHeader>
    <CardContent class="grid gap-3">
      <template v-if="loading && !certificates.length">
        <Skeleton v-for="n in 3" :key="n" class="h-[4.5rem] w-full rounded-lg" />
      </template>
      <div
        v-else-if="!certificates.length"
        class="text-muted-foreground flex flex-col items-center gap-2 rounded-lg border border-dashed px-6 py-10 text-center text-sm"
      >
        <ShieldQuestionMark class="size-8 opacity-60" aria-hidden="true" />
        <p>
          No certificates tracked yet. Import one to monitor it or issue a new Let's Encrypt
          certificate.
        </p>
      </div>
      <CertificateRow
        v-for="certificate in certificates"
        :key="certificate.id"
        :certificate="certificate"
        @renew="$emit('renew', certificate.id)"
        @remove="$emit('remove', certificate.id)"
      />
    </CardContent>
  </Card>
</template>
