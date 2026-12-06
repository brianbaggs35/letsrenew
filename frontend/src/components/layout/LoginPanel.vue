<script setup lang="ts">
import { ref } from "vue";
import { LockKeyhole } from "@lucide/vue";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { errorMessage, type Session } from "@/composables/useSession";
import { supportsPasskeys } from "@/lib/passkeys";

const props = defineProps<{ session: Session }>();

const username = ref("");
const password = ref("");
const error = ref("");
const busy = ref(false);
const passkeysAvailable = supportsPasskeys();

async function submit() {
  error.value = "";
  busy.value = true;
  try {
    await props.session.signIn(username.value.trim(), password.value);
  } catch (reason) {
    error.value = errorMessage(reason);
  } finally {
    busy.value = false;
  }
}

async function submitPasskey() {
  error.value = "";
  busy.value = true;
  try {
    await props.session.signInWithPasskey();
  } catch (reason) {
    error.value = errorMessage(reason);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <main class="mx-auto flex min-h-[calc(100vh-4rem)] max-w-md items-center px-4 py-10">
    <Card class="w-full shadow-lg">
      <CardHeader>
        <div
          class="bg-accent text-accent-foreground mb-2 grid size-11 place-items-center rounded-xl"
        >
          <LockKeyhole class="size-5" aria-hidden="true" />
        </div>
        <h1 class="text-2xl leading-none font-semibold">Welcome back</h1>
        <CardDescription>
          Sign in with your username and password, or a passkey registered under Settings → Profile.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form class="grid gap-4" @submit.prevent="submit">
          <Field>
            <FieldLabel for="admin-username">Username</FieldLabel>
            <Input
              id="admin-username"
              v-model="username"
              aria-label="Username"
              autocomplete="username"
              autocapitalize="off"
              spellcheck="false"
              required
            />
          </Field>
          <Field>
            <FieldLabel for="admin-password">Admin password</FieldLabel>
            <Input
              id="admin-password"
              v-model="password"
              aria-label="Admin password"
              type="password"
              autocomplete="current-password"
              required
            />
          </Field>
          <Alert v-if="error" variant="destructive" role="alert">
            <AlertDescription>{{ error }}</AlertDescription>
          </Alert>
          <Button type="submit" class="w-full" :disabled="busy">
            {{ busy ? "Signing in…" : "Sign in" }}
          </Button>
        </form>
        <Button
          v-if="passkeysAvailable"
          type="button"
          variant="outline"
          class="mt-3 w-full"
          aria-label="Sign in with a passkey"
          :disabled="busy"
          @click="submitPasskey"
        >
          Sign in with a passkey
        </Button>
      </CardContent>
    </Card>
  </main>
</template>
