<script setup lang="ts">
import { onMounted, ref } from "vue";
import { toast } from "vue-sonner";
import ConfirmDialog from "@/components/shared/ConfirmDialog.vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { errorMessage } from "@/composables/useSession";
import { injectWorkspace } from "@/composables/workspace-context";
import { supportsPasskeys } from "@/lib/passkeys";

type Passkey = { id: string; name: string; created_at: string };

const workspace = injectWorkspace();
const passkeys = ref<Passkey[]>([]);
const username = ref("");
const newUsername = ref("");
const usernamePassword = ref("");
const usernameError = ref("");
const savingUsername = ref(false);
const currentPassword = ref("");
const newPassword = ref("");
const confirmPassword = ref("");
const passkeyName = ref("This device");
const error = ref("");
const busy = ref(false);
const loading = ref(true);
const addingPasskey = ref(false);
const pendingRemoval = ref<Passkey | null>(null);
const removalOpen = ref(false);
const passkeysAvailable = supportsPasskeys();

async function loadProfile() {
  try {
    const profile = await workspace.session.api<{ username: string; passkeys: Passkey[] }>(
      "/api/profile",
    );
    username.value = profile.username;
    newUsername.value = profile.username;
    passkeys.value = profile.passkeys;
  } catch (reason) {
    toast.error(errorMessage(reason));
  } finally {
    loading.value = false;
  }
}

async function saveUsername() {
  usernameError.value = "";
  savingUsername.value = true;
  try {
    const result = await workspace.session.api<{ username: string }>("/api/profile/username", {
      method: "PUT",
      body: JSON.stringify({
        username: newUsername.value.trim(),
        current_password: usernamePassword.value,
      }),
    });
    username.value = result.username;
    usernamePassword.value = "";
    toast.success("Username changed.");
  } catch (reason) {
    usernameError.value = errorMessage(reason);
  } finally {
    savingUsername.value = false;
  }
}

async function savePassword() {
  error.value = "";
  if (newPassword.value !== confirmPassword.value) {
    error.value = "The new passwords do not match.";
    return;
  }
  busy.value = true;
  try {
    await workspace.session.changePassword(currentPassword.value, newPassword.value);
    currentPassword.value = "";
    newPassword.value = "";
    confirmPassword.value = "";
    toast.success("Password changed. Your other sessions have been signed out.");
  } catch (reason) {
    error.value = errorMessage(reason);
  } finally {
    busy.value = false;
  }
}

async function addPasskey() {
  addingPasskey.value = true;
  try {
    await workspace.session.registerPasskey(passkeyName.value.trim());
    passkeyName.value = "";
    toast.success("Passkey added.");
    await loadProfile();
  } catch (reason) {
    toast.error(errorMessage(reason));
  } finally {
    addingPasskey.value = false;
  }
}

async function removePasskey() {
  const target = pendingRemoval.value;
  if (!target) return;
  try {
    await workspace.session.api(`/api/profile/passkeys/${encodeURIComponent(target.id)}`, {
      method: "DELETE",
    });
    toast.success("Passkey removed.");
    pendingRemoval.value = null;
    await loadProfile();
  } catch (reason) {
    toast.error(errorMessage(reason));
  }
}

onMounted(loadProfile);
</script>

<template>
  <div class="grid gap-6">
    <SectionCard
      title="Change password"
      description="Your password is stored as a salted, one-way hash. Changing it signs out other active sessions."
    >
      <form class="grid max-w-xl gap-5" @submit.prevent="savePassword">
        <FormField v-slot="{ id, label }" label="Current password">
          <Input
            :id="id"
            v-model="currentPassword"
            :aria-label="label"
            type="password"
            autocomplete="current-password"
            required
          />
        </FormField>
        <FormField
          v-slot="{ id, label }"
          label="New password"
          description="Use at least 12 characters."
        >
          <Input
            :id="id"
            v-model="newPassword"
            :aria-label="label"
            type="password"
            autocomplete="new-password"
            minlength="12"
            required
          />
        </FormField>
        <FormField v-slot="{ id, label }" label="Confirm new password">
          <Input
            :id="id"
            v-model="confirmPassword"
            :aria-label="label"
            type="password"
            autocomplete="new-password"
            minlength="12"
            required
          />
        </FormField>
        <Alert v-if="error" variant="destructive" role="alert">
          <AlertDescription>{{ error }}</AlertDescription>
        </Alert>
        <Button type="submit" class="w-fit" :disabled="busy">
          {{ busy ? "Saving…" : "Change password" }}
        </Button>
      </form>
    </SectionCard>

    <SectionCard
      title="Username"
      :description="`You sign in as ${username || 'the administrator'}. Changing it needs your password.`"
    >
      <form class="grid max-w-xl gap-5" @submit.prevent="saveUsername">
        <FormField
          v-slot="{ id, label }"
          label="Username"
          description="Letters, numbers, dots, dashes and underscores, 3 to 32 characters."
        >
          <Input
            :id="id"
            v-model="newUsername"
            :aria-label="label"
            autocomplete="username"
            autocapitalize="off"
            spellcheck="false"
            minlength="3"
            maxlength="32"
            pattern="[A-Za-z0-9._\-]+"
            required
          />
        </FormField>
        <FormField v-slot="{ id, label }" label="Password to confirm">
          <Input
            :id="id"
            v-model="usernamePassword"
            :aria-label="label"
            type="password"
            autocomplete="current-password"
            required
          />
        </FormField>
        <Alert v-if="usernameError" variant="destructive" role="alert">
          <AlertDescription>{{ usernameError }}</AlertDescription>
        </Alert>
        <Button
          type="submit"
          class="w-fit"
          :disabled="savingUsername || newUsername.trim() === username"
        >
          {{ savingUsername ? "Saving…" : "Change username" }}
        </Button>
      </form>
    </SectionCard>

    <SectionCard
      title="Passkeys"
      description="Passkeys let you sign in with a device or security key. They are protected by your device's screen lock or biometric verification."
    >
      <div class="grid max-w-xl gap-5">
        <p v-if="!passkeysAvailable" class="text-muted-foreground text-sm">
          This browser does not support passkeys.
        </p>
        <form v-else class="grid gap-4 sm:grid-cols-[1fr_auto]" @submit.prevent="addPasskey">
          <FormField v-slot="{ id, label }" label="Passkey name">
            <Input :id="id" v-model="passkeyName" :aria-label="label" required maxlength="80" />
          </FormField>
          <Button type="submit" class="self-end" :disabled="addingPasskey || !passkeyName.trim()">
            {{ addingPasskey ? "Adding…" : "Add passkey" }}
          </Button>
        </form>
        <p v-if="loading" class="text-muted-foreground text-sm">Loading passkeys…</p>
        <p v-else-if="!passkeys.length" class="text-muted-foreground text-sm">
          No passkeys registered.
        </p>
        <ul v-else class="grid gap-3">
          <li
            v-for="passkey in passkeys"
            :key="passkey.id"
            class="flex items-center justify-between gap-4 rounded-lg border p-3"
          >
            <div class="grid gap-1">
              <span class="font-medium">{{ passkey.name }}</span>
              <span class="text-muted-foreground text-sm">
                Added {{ new Date(passkey.created_at).toLocaleDateString() }}
              </span>
            </div>
            <Button
              variant="outline"
              size="sm"
              :aria-label="`Remove ${passkey.name}`"
              @click="
                pendingRemoval = passkey;
                removalOpen = true;
              "
            >
              Remove
            </Button>
          </li>
        </ul>
      </div>
    </SectionCard>

    <ConfirmDialog
      v-model:open="removalOpen"
      title="Remove this passkey?"
      :description="`You will no longer be able to sign in with ${pendingRemoval?.name ?? 'this passkey'}.`"
      confirm-label="Remove passkey"
      destructive
      @confirm="removePasskey"
    />
  </div>
</template>
