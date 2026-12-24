<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import AppSidebar from "@/components/layout/AppSidebar.vue";
import ThemeToggle from "@/components/layout/ThemeToggle.vue";
import { Separator } from "@/components/ui/separator";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { isCurrent, navigation } from "@/navigation";

defineEmits<{ signOut: [] }>();

const route = useRoute();
const title = computed(
  () => navigation.find((item) => isCurrent(item, route.path))?.label ?? "LetsRenew",
);
</script>

<template>
  <SidebarProvider>
    <AppSidebar @sign-out="$emit('signOut')" />
    <SidebarInset class="min-w-0">
      <header
        class="bg-background/80 sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b px-4 backdrop-blur"
      >
        <SidebarTrigger class="-ml-1" aria-label="Collapse or expand the menu" />
        <Separator orientation="vertical" class="mr-1 data-[orientation=vertical]:h-4" />
        <p class="font-medium">{{ title }}</p>
        <div class="ml-auto"><ThemeToggle /></div>
      </header>
      <!-- The column can shrink below its content, so long names wrap or truncate on a phone. -->
      <div class="mx-auto grid w-full max-w-6xl grid-cols-[minmax(0,1fr)] gap-6 px-4 py-8 sm:px-6">
        <slot />
      </div>
    </SidebarInset>
  </SidebarProvider>
</template>
