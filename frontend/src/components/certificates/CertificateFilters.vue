<script setup lang="ts">
import { Search, X } from "@lucide/vue";
import FormField from "@/components/shared/FormField.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import {
  isFiltering,
  type CertificateFilter,
  type CertificateSort,
} from "@/lib/certificate-filters";

defineProps<{ shown: number; total: number }>();
const filter = defineModel<CertificateFilter>("filter", { required: true });
const sort = defineModel<CertificateSort>("sort", { required: true });
defineEmits<{ clear: [] }>();
</script>

<template>
  <form role="search" class="grid gap-4" @submit.prevent>
    <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-[minmax(0,2fr)_repeat(4,minmax(0,1fr))]">
      <FormField v-slot="{ id, label }" label="Search">
        <div class="relative">
          <Search
            class="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
            aria-hidden="true"
          />
          <Input
            :id="id"
            v-model="filter.search"
            :aria-label="label"
            type="search"
            class="pl-9"
            placeholder="Name, domain, issuer or machine"
          />
        </div>
      </FormField>
      <FormField v-slot="{ id, label }" label="Type">
        <NativeSelect :id="id" v-model="filter.location" :aria-label="label" class="w-full">
          <NativeSelectOption value="all">All types</NativeSelectOption>
          <NativeSelectOption value="local">Local</NativeSelectOption>
          <NativeSelectOption value="remote">Remote</NativeSelectOption>
        </NativeSelect>
      </FormField>
      <FormField v-slot="{ id, label }" label="Status">
        <NativeSelect :id="id" v-model="filter.status" :aria-label="label" class="w-full">
          <NativeSelectOption value="all">Any status</NativeSelectOption>
          <NativeSelectOption value="valid">Valid</NativeSelectOption>
          <NativeSelectOption value="expiring">Expiring soon</NativeSelectOption>
          <NativeSelectOption value="expired">Expired</NativeSelectOption>
          <NativeSelectOption value="unavailable">Unavailable</NativeSelectOption>
        </NativeSelect>
      </FormField>
      <FormField v-slot="{ id, label }" label="Renewal">
        <NativeSelect :id="id" v-model="filter.renewal" :aria-label="label" class="w-full">
          <NativeSelectOption value="all">Any renewal</NativeSelectOption>
          <NativeSelectOption value="auto">Auto-renew</NativeSelectOption>
          <NativeSelectOption value="monitor">Monitor only</NativeSelectOption>
        </NativeSelect>
      </FormField>
      <FormField v-slot="{ id, label }" label="Sort by">
        <NativeSelect :id="id" v-model="sort" :aria-label="label" class="w-full">
          <NativeSelectOption value="expires">Expiry date</NativeSelectOption>
          <NativeSelectOption value="issued">Issue date</NativeSelectOption>
          <NativeSelectOption value="name">Name</NativeSelectOption>
        </NativeSelect>
      </FormField>
    </div>
    <div class="flex flex-wrap items-center justify-between gap-2">
      <p class="text-muted-foreground text-sm" role="status">
        Showing {{ shown }} of {{ total }} {{ total === 1 ? "certificate" : "certificates" }}
      </p>
      <Button
        v-if="isFiltering(filter)"
        type="button"
        variant="ghost"
        size="sm"
        @click="$emit('clear')"
      >
        <X aria-hidden="true" />
        Clear filters
      </Button>
    </div>
  </form>
</template>
