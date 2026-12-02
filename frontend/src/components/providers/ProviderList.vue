<script setup lang="ts">
import { KeyRound, Trash2, TriangleAlert } from "@lucide/vue";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Provider } from "@/lib/types";

defineProps<{ providers: Provider[] }>();
defineEmits<{ remove: [id: number] }>();
</script>

<template>
  <Card>
    <CardHeader>
      <CardTitle as="h2">DNS providers</CardTitle>
      <CardDescription>Saved configurations used to prove you own a domain.</CardDescription>
    </CardHeader>
    <CardContent class="grid gap-3">
      <div
        v-if="!providers.length"
        class="text-muted-foreground flex flex-col items-center gap-2 rounded-lg border border-dashed px-6 py-10 text-center text-sm"
      >
        <KeyRound class="size-8 opacity-60" aria-hidden="true" />
        <p>No DNS providers configured.</p>
      </div>
      <article
        v-for="provider in providers"
        :key="provider.id"
        class="flex flex-wrap items-center gap-3 rounded-lg border p-4"
      >
        <div class="min-w-0 flex-1 basis-48">
          <p class="truncate font-medium">{{ provider.name }}</p>
          <p class="text-muted-foreground truncate text-sm">
            {{ provider.package }} · dns-{{ provider.plugin }}
          </p>
        </div>
        <Badge :variant="provider.has_credentials ? 'success' : 'secondary'">
          {{ provider.has_credentials ? "Credentials encrypted" : "No credentials" }}
        </Badge>
        <Button
          type="button"
          size="icon-sm"
          variant="ghost"
          title="Delete provider"
          aria-label="Delete provider"
          @click="$emit('remove', provider.id)"
        >
          <Trash2 aria-hidden="true" />
        </Button>
      </article>
      <Alert>
        <TriangleAlert aria-hidden="true" />
        <AlertTitle>Plugin security</AlertTitle>
        <AlertDescription>
          DNS plugins are third-party Python packages and execute inside this container. Only
          configure packages you trust. Secret values are encrypted in the database; keep your
          encryption key safe.
        </AlertDescription>
      </Alert>
    </CardContent>
  </Card>
</template>
