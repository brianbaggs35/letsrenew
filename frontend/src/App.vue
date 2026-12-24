<script setup lang="ts">
import { computed, onMounted, watch } from "vue";
import AppShell from "@/components/layout/AppShell.vue";
import LoginLayout from "@/components/layout/LoginLayout.vue";
import LoginPanel from "@/components/layout/LoginPanel.vue";
import SetupWizard from "@/components/setup/SetupWizard.vue";
import ProgressDialog from "@/components/shared/ProgressDialog.vue";
import { Toaster } from "@/components/ui/sonner";
import { useSession } from "@/composables/useSession";
import { useWorkspace } from "@/composables/useWorkspace";
import { provideWorkspace } from "@/composables/workspace-context";

const session = useSession();
const workspace = useWorkspace(session);
provideWorkspace(workspace);

onMounted(() => {
  void session.loadSetupState();
  void workspace.load();
});
// The wizard runs until the account is made and the last step is done; after that it is closed.
const settingUp = computed(
  () =>
    session.setupState.value === "needs_account" ||
    (session.setupState.value === "in_progress" && session.authenticated.value),
);
// Signing in swaps the login panel out, so loading is tied to the session, not to a login event.
watch(session.authenticated, (signedIn) => {
  if (signedIn) void workspace.load();
  else workspace.resetProgress();
});
</script>

<template>
  <LoginLayout v-if="session.setupState.value === 'loading'" />
  <LoginLayout v-else-if="settingUp">
    <SetupWizard :session="session" />
  </LoginLayout>
  <AppShell v-else-if="session.authenticated.value" @sign-out="session.signOut">
    <RouterView />
    <ProgressDialog :operation="workspace.progress.value" @dismiss="workspace.dismissProgress" />
  </AppShell>
  <LoginLayout v-else>
    <LoginPanel :session="session" />
  </LoginLayout>
  <Toaster position="top-right" rich-colors close-button />
</template>
