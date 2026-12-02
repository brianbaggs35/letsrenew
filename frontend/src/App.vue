<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import AppHeader, { type View } from "@/components/layout/AppHeader.vue";
import LoginPanel from "@/components/layout/LoginPanel.vue";
import StatsOverview from "@/components/layout/StatsOverview.vue";
import { Toaster } from "@/components/ui/sonner";
import { useSession } from "@/composables/useSession";
import { useWorkspace } from "@/composables/useWorkspace";
import CertificatesView from "@/views/CertificatesView.vue";
import ProvidersView from "@/views/ProvidersView.vue";

const session = useSession();
const workspace = useWorkspace(session);
const view = ref<View>("certificates");

onMounted(workspace.load);
// Signing in swaps the login panel out, so loading is tied to the session, not to a login event.
watch(session.authenticated, (signedIn) => {
  if (signedIn) void workspace.load();
});
</script>

<template>
  <AppHeader
    :authenticated="session.authenticated.value"
    :view="view"
    @navigate="view = $event"
    @sign-out="session.signOut"
  />
  <LoginPanel v-if="!session.authenticated.value" :session="session" />
  <main v-else class="mx-auto grid max-w-6xl gap-6 px-4 py-8 sm:px-6">
    <div>
      <p class="text-primary text-xs font-semibold tracking-widest uppercase">
        Certificate control center
      </p>
      <h1 class="mt-1 text-3xl font-semibold tracking-tight text-balance sm:text-4xl">
        Keep every certificate ready for renewal.
      </h1>
      <p class="text-muted-foreground mt-2 max-w-2xl text-pretty">
        Monitor expiration, issue Let's Encrypt certificates, and deploy renewed files
        automatically.
      </p>
    </div>
    <StatsOverview
      :certificates="workspace.certificates.value"
      :loading="workspace.loading.value"
    />
    <CertificatesView v-if="view === 'certificates'" :workspace="workspace" />
    <ProvidersView v-else :workspace="workspace" />
    <p class="text-muted-foreground text-sm">
      Files are deployed to the configured directory as
      <code class="font-mono">fullchain.pem</code> and <code class="font-mono">privkey.pem</code>.
    </p>
  </main>
  <Toaster position="top-right" rich-colors close-button />
</template>
