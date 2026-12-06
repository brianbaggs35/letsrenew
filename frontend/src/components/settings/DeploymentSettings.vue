<script setup lang="ts">
import { ref, useId, watch } from "vue";
import FormField from "@/components/shared/FormField.vue";
import SectionCard from "@/components/shared/SectionCard.vue";
import { Button } from "@/components/ui/button";
import { FieldDescription } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { injectWorkspace } from "@/composables/workspace-context";

const workspace = injectWorkspace();
const form = ref({ ...workspace.settings.value });
const commandsId = useId();
const busy = ref(false);

// Settings arrive after sign-in, so the form follows them until it is edited and saved.
watch(workspace.settings, (saved) => (form.value = { ...saved }));

async function save() {
  busy.value = true;
  try {
    await workspace.saveSettings({
      ...form.value,
      hook_timeout_seconds: Number(form.value.hook_timeout_seconds),
    });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="grid items-start gap-6 lg:grid-cols-2">
    <SectionCard
      title="Finding and delivering certificates"
      description="Where Let's Renew looks for existing certificates, and what it may do after a renewal."
    >
      <form class="grid max-w-xl gap-5" @submit.prevent="save">
        <FormField
          v-slot="{ id, label }"
          label="Certificate directory on remote machines"
          description="Browsing and scanning a remote machine start here. Certbot keeps its certificates in /etc/letsencrypt/live, but any folder can be browsed to."
        >
          <Input
            :id="id"
            v-model="form.remote_certificate_directory"
            :aria-label="label"
            placeholder="/etc/letsencrypt/live"
            class="font-mono"
            required
          />
        </FormField>
        <div class="flex items-start gap-3">
          <Switch
            :id="commandsId"
            v-model="form.allow_remote_commands"
            aria-label="Allow hooks to run commands on remote machines"
          />
          <div class="grid gap-1">
            <label :for="commandsId" class="text-sm leading-none font-medium">
              Allow hooks to run commands on remote machines
            </label>
            <FieldDescription>
              Lets a hook run a command over SSH after a renewal, such as reloading nginx. Commands
              run as the connection's user, so use an account that may only do what the hooks need.
              Copying and linking files never need this.
            </FieldDescription>
          </div>
        </div>
        <FormField
          v-slot="{ id, label }"
          label="Seconds a command may run"
          description="A command that takes longer is stopped and its hook is marked as failed."
        >
          <Input
            :id="id"
            v-model="form.hook_timeout_seconds"
            :aria-label="label"
            type="number"
            min="5"
            max="300"
            required
            class="w-28"
          />
        </FormField>
        <Button type="submit" class="w-fit" :disabled="busy">
          {{ busy ? "Saving…" : "Save settings" }}
        </Button>
      </form>
    </SectionCard>

    <SectionCard
      title="How certificates reach your machines"
      description="The app runs in a container, so it only sees the folders you mount into it."
    >
      <ol class="text-muted-foreground grid gap-3 text-sm [&>li]:leading-relaxed">
        <li>
          <strong class="text-foreground">Existing certificates:</strong> mount the host's Certbot
          folder with <code class="font-mono">CERTIFICATES_HOST_PATH=/etc/letsencrypt</code>, or add
          an SSH connection for the machine and browse it over SFTP. Any location works.
        </li>
        <li>
          <strong class="text-foreground">Renewed certificates:</strong> Let's Renew issues and
          renews them itself, then delivers them to a destination: a folder on the host (<code
            class="font-mono"
            >DEPLOY_HOST_PATH</code
          >, mounted at <code class="font-mono">/deploy</code>) or a directory on a remote machine.
        </li>
        <li>
          <strong class="text-foreground">Hooks:</strong> on each certificate, add steps that run
          after every renewal: copy the files to another directory, create symlinks, such as from
          <code class="font-mono">/etc/letsencrypt/live/example.com</code> to the delivered files,
          or reload a service. Over SSH they can reach the machine running Docker, too.
        </li>
      </ol>
    </SectionCard>
  </div>
</template>
