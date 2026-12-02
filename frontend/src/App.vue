<script setup lang="ts">
import { onMounted, watch } from "vue";
import AppShell from "@/components/layout/AppShell.vue";
import LoginLayout from "@/components/layout/LoginLayout.vue";
import LoginPanel from "@/components/layout/LoginPanel.vue";
import { Toaster } from "@/components/ui/sonner";
import { useSession } from "@/composables/useSession";
import { useWorkspace } from "@/composables/useWorkspace";
import { provideWorkspace } from "@/composables/workspace-context";

const session = useSession();
const workspace = useWorkspace(session);
provideWorkspace(workspace);

onMounted(workspace.load);
// Signing in swaps the login panel out, so loading is tied to the session, not to a login event.
watch(session.authenticated, (signedIn) => {
  if (signedIn) void workspace.load();
});
</script>

<template>
  <AppShell v-if="session.authenticated.value" @sign-out="session.signOut">
    <RouterView />
  </AppShell>
  <LoginLayout v-else>
    <LoginPanel :session="session" />
  </LoginLayout>
  <Toaster position="top-right" rich-colors close-button />
</template>
