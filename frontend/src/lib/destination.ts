import type { DestinationForm } from "@/lib/types";

/** Why the copy destination can't be saved yet, or an empty string when it can. */
export function destinationProblem(destination: DestinationForm): string {
  const remote = destination.location === "remote";
  return remote && (!destination.remote_connection_id || !destination.remote_deploy_path.trim())
    ? "Choose a remote connection and a directory on that machine."
    : "";
}
