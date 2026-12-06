<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import PageHeader from "@/components/shared/PageHeader.vue";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";

const route = useRoute();
const router = useRouter();

const sections = [
  { key: "letsencrypt", label: "Let's Encrypt" },
  { key: "profile", label: "Profile" },
  { key: "dns-providers", label: "DNS providers" },
  { key: "remote-connections", label: "Remote connections" },
  { key: "deployment", label: "Deployment" },
];
const current = computed(() => String(route.path.split("/").at(-1)));

function open(section: string | number) {
  void router.push(`/settings/${section}`);
}
</script>

<template>
  <PageHeader
    eyebrow="Settings"
    title="Set up how certificates are issued and delivered."
    description="Your Let's Encrypt account, the DNS providers used to prove you own a domain, the remote machines certificates are copied to, and what happens after a renewal."
  />
  <Tabs :model-value="current" class="gap-6" @update:model-value="open">
    <TabsList class="h-auto w-full flex-wrap justify-start gap-1 p-1 sm:w-fit">
      <TabsTrigger
        v-for="section in sections"
        :key="section.key"
        :value="section.key"
        class="h-8 flex-none px-3"
      >
        {{ section.label }}
      </TabsTrigger>
    </TabsList>
    <RouterView />
  </Tabs>
</template>
