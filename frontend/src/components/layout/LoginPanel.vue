<script setup lang="ts">
import { ref } from "vue";
import { LockKeyhole } from "@lucide/vue";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { errorMessage, type Session } from "@/composables/useSession";

const props = defineProps<{ session: Session }>();

const password = ref("");
const error = ref("");
const busy = ref(false);

async function submit() {
  error.value = "";
  busy.value = true;
  try {
    await props.session.signIn(password.value);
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
          Enter the admin password printed when you first ran
          <code class="font-mono">make up</code>.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form class="grid gap-4" @submit.prevent="submit">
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
      </CardContent>
    </Card>
  </main>
</template>
