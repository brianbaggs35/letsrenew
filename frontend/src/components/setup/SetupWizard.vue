<script setup lang="ts">
import { computed, ref, useId } from "vue";
import { useRouter } from "vue-router";
import { CircleCheck, LoaderCircle, Rocket } from "@lucide/vue";
import RemoteConnectionsSettings from "@/components/settings/RemoteConnectionsSettings.vue";
import FormField from "@/components/shared/FormField.vue";
import WizardProgress from "@/components/wizard/WizardProgress.vue";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { FieldDescription } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { errorMessage, type Session } from "@/composables/useSession";
import { injectWorkspace } from "@/composables/workspace-context";

const props = defineProps<{ session: Session }>();

const MIN_PASSWORD_LENGTH = 12;
const steps = ["Setup code", "Account", "Let's Encrypt", "Remote machines"] as const;

const workspace = injectWorkspace();
const router = useRouter();
const stagingId = useId();

// Setup resumes where it was left: with the account made, it picks up at Let's Encrypt.
function firstStep() {
  if (props.session.setupState.value === "in_progress") return 2;
  return props.session.setupPass.value ? 1 : 0;
}
const current = ref(firstStep());
const problem = ref("");
const busy = ref(false);

const code = ref("");
const account = ref({ username: "admin", password: "", confirm: "" });
const letsEncrypt = ref({
  email: workspace.settings.value.acme_email,
  staging: workspace.settings.value.acme_staging,
});
const tested = ref<{ server: string; terms: string | null } | null>(null);

const passwordProblem = computed(() => {
  if (!account.value.password) return "";
  if (account.value.password.length < MIN_PASSWORD_LENGTH) {
    return `Use at least ${MIN_PASSWORD_LENGTH} characters.`;
  }
  return account.value.confirm && account.value.confirm !== account.value.password
    ? "The two passwords do not match."
    : "";
});

/** Runs a step's action, shows what went wrong in the step, and says whether it worked. */
async function attempt(action: () => Promise<void>) {
  problem.value = "";
  busy.value = true;
  try {
    await action();
    return true;
  } catch (reason) {
    problem.value = errorMessage(reason);
    return false;
  } finally {
    busy.value = false;
  }
}

async function submitCode() {
  if (await attempt(() => props.session.verifySetupCode(code.value))) current.value = 1;
}

async function submitAccount() {
  if (account.value.password !== account.value.confirm) {
    problem.value = "The two passwords do not match.";
    return;
  }
  const created = await attempt(() =>
    props.session.createAdminAccount(account.value.username.trim(), account.value.password),
  );
  if (!created) {
    // A pass that has run out can't be used again; the code is asked for once more.
    if (!props.session.setupPass.value) current.value = 0;
    return;
  }
  account.value = { username: "", password: "", confirm: "" };
  current.value = 2;
  await workspace.load();
}

async function testLetsEncrypt() {
  tested.value = null;
  await attempt(async () => {
    const result = await props.session.testLetsEncrypt(
      letsEncrypt.value.email.trim(),
      letsEncrypt.value.staging,
    );
    tested.value = { server: result.server, terms: result.terms_of_service };
  });
}

async function saveLetsEncrypt() {
  const saved = await attempt(async () => {
    if (
      !(await workspace.saveSettings({
        ...workspace.settings.value,
        acme_email: letsEncrypt.value.email.trim(),
        acme_staging: letsEncrypt.value.staging,
      }))
    ) {
      throw new Error("The Let's Encrypt settings could not be saved.");
    }
  });
  if (saved) current.value = 3;
}

async function finish() {
  if (await attempt(() => props.session.completeSetup())) await router.replace("/");
}

function startOver() {
  problem.value = "";
  current.value = 0;
}
</script>

<template>
  <main class="mx-auto grid max-w-2xl gap-6 px-4 py-8 sm:py-10">
    <Card class="w-full shadow-lg">
      <CardHeader class="gap-4">
        <div
          class="bg-accent text-accent-foreground grid size-11 place-items-center rounded-xl"
          aria-hidden="true"
        >
          <Rocket class="size-5" />
        </div>
        <div class="grid gap-1.5">
          <h1 class="text-2xl leading-none font-semibold">Set up Let's Renew</h1>
          <CardDescription>
            A few steps, once. When they are done, this page closes for good.
          </CardDescription>
        </div>
        <WizardProgress :steps="steps" :current="current" />
      </CardHeader>
      <CardContent class="grid gap-5">
        <form v-if="current === 0" class="grid gap-4" @submit.prevent="submitCode">
          <FormField
            v-slot="{ id, label }"
            label="Setup code"
            description="Printed in the container's log when it starts, so only someone who can read the log can set up this app. Run make setup-code, or docker compose logs letsrenew, and copy the code."
          >
            <Input
              :id="id"
              v-model="code"
              :aria-label="label"
              class="font-mono tracking-widest uppercase"
              placeholder="XXXX-XXXX-XXXX"
              autocomplete="off"
              autocapitalize="characters"
              spellcheck="false"
              required
            />
          </FormField>
          <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>
          <Button type="submit" class="w-fit" :disabled="busy">
            <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
            {{ busy ? "Checking…" : "Continue" }}
          </Button>
        </form>

        <form v-else-if="current === 1" class="grid gap-4" @submit.prevent="submitAccount">
          <FormField
            v-slot="{ id, label }"
            label="Username"
            description="What you type to sign in. Letters, numbers, dots, dashes and underscores."
          >
            <Input
              :id="id"
              v-model="account.username"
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
          <FormField
            v-slot="{ id, label }"
            label="Password"
            :description="`At least ${MIN_PASSWORD_LENGTH} characters. A few words in a row is easy to remember and hard to guess.`"
            :error="passwordProblem"
          >
            <Input
              :id="id"
              v-model="account.password"
              :aria-label="label"
              type="password"
              autocomplete="new-password"
              :minlength="MIN_PASSWORD_LENGTH"
              required
            />
          </FormField>
          <FormField v-slot="{ id, label }" label="Confirm password">
            <Input
              :id="id"
              v-model="account.confirm"
              :aria-label="label"
              type="password"
              autocomplete="new-password"
              required
            />
          </FormField>
          <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>
          <div class="flex flex-wrap gap-2">
            <Button type="button" variant="outline" :disabled="busy" @click="startOver">
              Back
            </Button>
            <Button type="submit" :disabled="busy">
              <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
              {{ busy ? "Creating…" : "Create account" }}
            </Button>
          </div>
        </form>

        <form v-else-if="current === 2" class="grid gap-4" @submit.prevent="saveLetsEncrypt">
          <FormField
            v-slot="{ id, label }"
            label="Account email"
            optional
            description="Let's Encrypt sends expiry warnings and important notices here. Leave empty to enter one each time you issue a certificate."
          >
            <Input
              :id="id"
              v-model="letsEncrypt.email"
              :aria-label="label"
              type="email"
              autocomplete="email"
              placeholder="admin@example.com"
              @input="tested = null"
            />
          </FormField>
          <div class="flex items-start gap-3">
            <Switch
              :id="stagingId"
              v-model="letsEncrypt.staging"
              aria-label="Use the staging environment"
              @update:model-value="tested = null"
            />
            <div class="grid gap-1">
              <label :for="stagingId" class="text-sm leading-none font-medium">
                Use the staging environment
              </label>
              <FieldDescription>
                Issues test certificates that browsers do not trust, without Let's Encrypt's rate
                limits. Turn it off for real certificates; you can change it later in Settings.
              </FieldDescription>
            </div>
          </div>
          <Alert v-if="tested" role="status">
            <CircleCheck aria-hidden="true" />
            <AlertDescription>
              Let's Encrypt's {{ tested.server }} service answered, so this container can reach it.
              <template v-if="tested.terms">
                By issuing certificates you agree to its
                <a :href="tested.terms" class="underline" target="_blank" rel="noopener noreferrer">
                  Subscriber Agreement</a
                >.
              </template>
            </AlertDescription>
          </Alert>
          <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>
          <div class="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              :disabled="busy || !letsEncrypt.email.trim()"
              @click="testLetsEncrypt"
            >
              Test connection
            </Button>
            <Button type="submit" :disabled="busy">
              {{ busy ? "Saving…" : "Save and continue" }}
            </Button>
            <Button type="button" variant="ghost" :disabled="busy" @click="current = 3">
              Skip for now
            </Button>
          </div>
        </form>

        <div v-else class="grid gap-4">
          <p class="text-muted-foreground text-sm">
            Optional. Add the machines that certificates live on or are copied to, and test each
            connection. You can add more later under Settings → Remote connections.
          </p>
          <RemoteConnectionsSettings />
          <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>
          <div class="flex flex-wrap gap-2">
            <Button type="button" variant="outline" :disabled="busy" @click="current = 2">
              Back
            </Button>
            <Button type="button" :disabled="busy" @click="finish">
              <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
              {{ busy ? "Finishing…" : "Finish setup" }}
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  </main>
</template>
