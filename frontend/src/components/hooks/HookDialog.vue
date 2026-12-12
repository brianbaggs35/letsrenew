<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { LoaderCircle } from "@lucide/vue";
import FilePicker from "@/components/certificates/FilePicker.vue";
import FormField from "@/components/shared/FormField.vue";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { emptyHookForm, hookBody, hookFormFrom, hookKindLabels, hookProblem } from "@/lib/hooks";
import type { BrowseResult, HookDefinition, HookKind, RemoteConnection } from "@/lib/types";

const props = defineProps<{
  /** The hook being changed, or null to add one. */
  hook: HookDefinition | null;
  remoteConnections: RemoteConnection[];
  allowCommands: boolean;
  submit: (body: unknown) => Promise<boolean>;
  browseFiles: (
    path: string,
    remoteConnectionId: number | null,
    directoriesOnly: boolean,
    purpose?: "certificate" | "deployment",
  ) => Promise<BrowseResult>;
}>();
const open = defineModel<boolean>("open", { default: false });

const form = ref(emptyHookForm());
const problem = ref("");
const busy = ref(false);

// Each time the dialog opens it starts from the hook being changed, or from a blank one.
watch(open, (isOpen) => {
  if (!isOpen) return;
  form.value = props.hook ? hookFormFrom(props.hook) : emptyHookForm();
  problem.value = "";
});

const isCommand = computed(() => form.value.kind === "command");
const isSymlink = computed(() => form.value.kind === "symlink");
const remote = computed(() => form.value.remote_connection_id !== 0);
const kinds = Object.entries(hookKindLabels) as [HookKind, string][];

async function save() {
  problem.value = hookProblem(form.value);
  if (problem.value) return;
  busy.value = true;
  try {
    if (await props.submit(hookBody(form.value))) open.value = false;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>{{ hook ? "Change hook" : "Add a hook" }}</DialogTitle>
        <DialogDescription>
          A hook is a step that runs after every issue and renewal, once the certificate has been
          delivered to its destination. The same hook can be used by several certificates.
        </DialogDescription>
      </DialogHeader>
      <form class="grid gap-4" novalidate @submit.prevent="save">
        <FormField v-slot="{ id, label }" label="Name">
          <Input
            :id="id"
            v-model="form.name"
            :aria-label="label"
            placeholder="Link into /etc/letsencrypt"
            maxlength="80"
            required
          />
        </FormField>
        <FormField v-slot="{ id, label }" label="What it does">
          <NativeSelect :id="id" v-model="form.kind" :aria-label="label" class="w-full">
            <NativeSelectOption v-for="[kind, text] in kinds" :key="kind" :value="kind">
              {{ text }}
            </NativeSelectOption>
          </NativeSelect>
        </FormField>
        <FormField
          v-slot="{ id, label }"
          label="Where"
          :description="
            isCommand
              ? 'The machine that runs the command.'
              : 'Over SFTP on a remote machine, or in the folder mounted into this container.'
          "
        >
          <NativeSelect
            :id="id"
            v-model="form.remote_connection_id"
            :aria-label="label"
            class="w-full"
          >
            <NativeSelectOption v-if="!isCommand" :value="0">
              This machine: the mounted deployment directory
            </NativeSelectOption>
            <NativeSelectOption v-else :value="0" disabled>Select connection</NativeSelectOption>
            <NativeSelectOption
              v-for="connection in remoteConnections"
              :key="connection.id"
              :value="connection.id"
              :disabled="!connection.host_key_fingerprint"
            >
              {{ connection.name }}{{ connection.host_key_fingerprint ? "" : " (not tested yet)" }}
            </NativeSelectOption>
          </NativeSelect>
        </FormField>

        <template v-if="isCommand">
          <Alert v-if="!allowCommands" variant="destructive">
            <AlertDescription>
              Remote commands are switched off. Turn them on under
              <RouterLink to="/settings/deployment" class="underline">
                Settings → Deployment
              </RouterLink>
              before this hook can run.
            </AlertDescription>
          </Alert>
          <FormField
            v-slot="{ id, label }"
            label="Command"
            description="Runs after the files are in place, for example to reload the web server. It runs as the connection's user; a non-zero exit status marks the hook as failed."
          >
            <Input
              :id="id"
              v-model="form.command"
              :aria-label="label"
              placeholder="sudo systemctl reload nginx"
              maxlength="1024"
              class="font-mono"
              required
            />
          </FormField>
        </template>
        <template v-else>
          <FormField
            v-slot="{ id, label }"
            :label="
              isSymlink ? 'Directory that holds the links' : 'Directory that receives the files'
            "
            :description="
              remote
                ? 'Created if it does not exist, for example /etc/letsencrypt/live/example.com.'
                : 'A folder inside the mounted deployment directory, for example /deploy/example.com.'
            "
          >
            <div class="flex gap-2">
              <Input
                :id="id"
                v-model="form.directory"
                :aria-label="label"
                :placeholder="remote ? '/etc/letsencrypt/live/example.com' : '/deploy/example.com'"
                required
                class="min-w-0 flex-1"
              />
              <FilePicker
                v-model="form.directory"
                label="hook directory"
                directories-only
                :purpose="remote ? 'certificate' : 'deployment'"
                :remote-connection-id="remote ? form.remote_connection_id : undefined"
                :browse="browseFiles"
              />
            </div>
          </FormField>
          <FormField
            v-if="isSymlink"
            v-slot="{ id, label }"
            label="Directory the links point to"
            description="Where the real files are, as the machine that reads the links sees it, for example a host path such as /srv/letsrenew/example.com. On a remote machine the files must already be there: copy them first with another hook or the certificate's copy destination."
          >
            <Input
              :id="id"
              v-model="form.link_target_directory"
              :aria-label="label"
              placeholder="/srv/letsrenew/example.com"
              required
            />
          </FormField>
          <Field orientation="horizontal">
            <Checkbox id="hook-all-files" v-model="form.all_files" />
            <FieldLabel for="hook-all-files" class="font-normal">
              Include cert.pem and chain.pem, as in a Certbot live directory
            </FieldLabel>
          </Field>
        </template>

        <Field orientation="horizontal">
          <Switch id="hook-enabled" v-model="form.enabled" aria-label="Run after renewals" />
          <FieldLabel for="hook-enabled" class="font-normal">Run after every renewal</FieldLabel>
        </Field>

        <p v-if="problem" role="alert" class="text-destructive text-sm">{{ problem }}</p>
        <DialogFooter class="gap-2">
          <Button type="button" variant="outline" @click="open = false">Cancel</Button>
          <Button type="submit" :disabled="busy">
            <LoaderCircle v-if="busy" class="animate-spin" aria-hidden="true" />
            {{ busy ? "Saving…" : "Save hook" }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
