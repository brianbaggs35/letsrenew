<script setup lang="ts">
import { RefreshCw, Trash2 } from "@lucide/vue";
import StatusBadge from "@/components/shared/StatusBadge.vue";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { certificateStatus, formattedDate } from "@/lib/certificate-status";
import type { Certificate } from "@/lib/types";

defineProps<{ certificates: Certificate[] }>();
defineEmits<{ renew: [id: number]; check: [id: number]; remove: [id: number] }>();

const subtitle = (certificate: Certificate) =>
  certificate.domains.join(", ") || certificate.cert_path;
</script>

<template>
  <Table>
    <TableHeader>
      <TableRow>
        <TableHead>Certificate</TableHead>
        <TableHead class="hidden sm:table-cell">Type</TableHead>
        <TableHead class="hidden lg:table-cell">Issued</TableHead>
        <TableHead>Expires</TableHead>
        <TableHead class="hidden md:table-cell">Renewal</TableHead>
        <TableHead class="hidden text-right sm:table-cell">
          <span class="sr-only">Actions</span>
        </TableHead>
      </TableRow>
    </TableHeader>
    <TableBody>
      <TableRow
        v-for="certificate in certificates"
        :key="certificate.id"
        :data-status="certificateStatus(certificate).key"
      >
        <TableCell class="max-w-[12rem] min-w-0 sm:max-w-[16rem]">
          <RouterLink
            :to="`/certificates/${certificate.id}`"
            class="hover:text-primary block truncate font-medium underline-offset-4 hover:underline"
          >
            {{ certificate.name }}
          </RouterLink>
          <p class="text-muted-foreground truncate text-xs">{{ subtitle(certificate) }}</p>
        </TableCell>
        <TableCell class="hidden sm:table-cell">
          <StatusBadge :tone="certificate.location === 'remote' ? 'brand' : 'neutral'">
            {{ certificate.location === "remote" ? "Remote" : "Local" }}
          </StatusBadge>
          <p
            v-if="certificate.remote_connection_name"
            class="text-muted-foreground mt-1 truncate text-xs"
          >
            {{ certificate.remote_connection_name }}
          </p>
        </TableCell>
        <TableCell class="hidden lg:table-cell">{{
          formattedDate(certificate.issued_at)
        }}</TableCell>
        <TableCell>
          <StatusBadge :tone="certificateStatus(certificate).tone">
            {{ certificateStatus(certificate).label }}
          </StatusBadge>
          <p class="text-muted-foreground mt-1 text-xs">
            {{ formattedDate(certificate.expires_at) }}
          </p>
        </TableCell>
        <TableCell class="hidden md:table-cell">
          <StatusBadge :tone="certificate.managed ? 'success' : 'neutral'">
            {{ certificate.managed ? "Auto-renew" : "Monitor only" }}
          </StatusBadge>
          <StatusBadge v-if="certificate.serves_app" tone="brand" class="mt-1">
            Serving Let's Renew
          </StatusBadge>
        </TableCell>
        <TableCell class="hidden text-right whitespace-nowrap sm:table-cell">
          <Button
            v-if="certificate.managed"
            type="button"
            size="sm"
            variant="outline"
            :aria-label="`Renew ${certificate.name}`"
            @click="$emit('renew', certificate.id)"
          >
            <RefreshCw aria-hidden="true" />
            Renew
          </Button>
          <Button
            v-else-if="certificate.location === 'remote'"
            type="button"
            size="sm"
            variant="outline"
            :aria-label="`Check ${certificate.name}`"
            @click="$emit('check', certificate.id)"
          >
            <RefreshCw aria-hidden="true" />
            Check
          </Button>
          <Button
            type="button"
            size="icon-sm"
            variant="ghost"
            :title="`Stop tracking ${certificate.name}`"
            :aria-label="`Stop tracking ${certificate.name}`"
            @click="$emit('remove', certificate.id)"
          >
            <Trash2 aria-hidden="true" />
          </Button>
        </TableCell>
      </TableRow>
    </TableBody>
  </Table>
</template>
