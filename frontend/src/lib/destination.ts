import type { DestinationForm } from "@/lib/types";

/** Why the copy destination can't be saved yet, or an empty string when it can. */
export function destinationProblem(destination: DestinationForm): string {
  const remote = destination.location === "remote";
  return remote && (!destination.remote_connection_id || !destination.remote_deploy_path.trim())
    ? "Choose a remote connection and a directory on that machine."
    : "";
}

/** The folder that holds a file, or an empty string when the path has none. */
export function parentDirectory(path: string): string {
  const trimmed = path.trim();
  const cut = trimmed.lastIndexOf("/");
  if (!trimmed.startsWith("/") || cut < 0) return "";
  return cut === 0 ? "/" : trimmed.slice(0, cut);
}

/**
 * Where the new certificate goes when one is adopted. The folder the existing certificate was
 * chosen in carries over, so it need not be browsed for twice; a local destination must be inside
 * the mounted /deploy folder, so only a folder there is used.
 */
export function adoptedDestination(
  adoption: { name: string; location: string; source_directory?: string } | undefined,
): { deploy_path: string; remote_deploy_path: string } {
  const source = adoption?.source_directory ?? "";
  const fallback = adoption ? adoption.name : "";
  const remoteFallback = adoption ? `/etc/ssl/letsrenew/${fallback}` : "";
  const local = adoption ? `/deploy/${fallback}` : "/deploy";
  return {
    deploy_path: adoption?.location === "local" && /^\/deploy(\/|$)/.test(source) ? source : local,
    remote_deploy_path: adoption?.location === "remote" && source ? source : remoteFallback,
  };
}
