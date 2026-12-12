import type { HookDefinition, HookForm, HookKind } from "@/lib/types";

export const hookKindLabels: Record<HookKind, string> = {
  copy: "Copy the files",
  symlink: "Link to the files",
  command: "Run a command over SSH",
};

export const emptyHookForm = (): HookForm => ({
  name: "",
  kind: "copy",
  remote_connection_id: 0,
  directory: "",
  link_target_directory: "",
  command: "",
  all_files: false,
  enabled: true,
});

export const hookFormFrom = (hook: HookDefinition): HookForm => ({
  name: hook.name,
  kind: hook.kind,
  remote_connection_id: hook.remote_connection_id ?? 0,
  directory: hook.directory ?? "",
  link_target_directory: hook.link_target_directory ?? "",
  command: hook.command ?? "",
  all_files: hook.all_files,
  enabled: hook.enabled,
});

/** Why the hook can't be saved yet, or an empty string when it can. */
export function hookProblem(form: HookForm): string {
  if (!form.name.trim()) return "Give the hook a name.";
  if (form.kind === "command") {
    if (!form.remote_connection_id)
      return "A command runs on a remote machine: choose a connection.";
    return form.command.trim() ? "" : "Enter the command to run.";
  }
  if (!form.directory.trim().startsWith("/")) return "Enter the directory as an absolute path.";
  if (form.kind === "symlink" && !form.link_target_directory.trim().startsWith("/")) {
    return "Enter the directory the links point to as an absolute path.";
  }
  return "";
}

/** The request body for a hook; fields that don't apply to its kind are left out. */
export function hookBody(form: HookForm) {
  const command = form.kind === "command";
  return {
    name: form.name.trim(),
    kind: form.kind,
    remote_connection_id: form.remote_connection_id || null,
    directory: command ? null : form.directory.trim(),
    link_target_directory: form.kind === "symlink" ? form.link_target_directory.trim() : null,
    command: command ? form.command.trim() : null,
    all_files: command ? false : form.all_files,
    enabled: form.enabled,
  };
}

/** One line saying what the hook does and where. */
export function hookSummary(hook: HookDefinition): string {
  const where = hook.remote_connection_name ?? "this machine";
  if (hook.kind === "command") return `Runs “${hook.command}” on ${where}`;
  const files = hook.all_files ? "all four Certbot files" : "fullchain.pem and privkey.pem";
  if (hook.kind === "copy") return `Copies ${files} to ${hook.directory} on ${where}`;
  return `Links ${files} in ${hook.directory} to ${hook.link_target_directory} on ${where}`;
}
