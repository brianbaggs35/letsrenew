import type { ProgressStage } from "@/lib/types";

const STEPS: { stage: ProgressStage; label: string }[] = [
  { stage: "plugin", label: "Prepare the DNS plugin" },
  { stage: "certbot", label: "Verify the domains with Let's Encrypt" },
  { stage: "copy", label: "Copy the files to their destination" },
  { stage: "hooks", label: "Run the hooks" },
];

export type StepState = "done" | "active" | "failed" | "waiting";

/** What a progress window needs to know about a request to draw its steps and bar. */
type Following = {
  state: "running" | "done" | "failed";
  total: number;
  snapshot: { stage: ProgressStage; completed: number } | null;
};

/** The steps of one certificate, all still to come. */
export function stepsFor() {
  return STEPS.map((step) => ({ label: step.label, state: "waiting" as StepState }));
}

/** Which step the request is at. Before the server has said anything, the first is under way. */
function position(operation: Following) {
  return Math.max(
    0,
    STEPS.findIndex((step) => step.stage === operation.snapshot?.stage),
  );
}

export function stepStates(operation: Following) {
  const at = position(operation);
  return STEPS.map((step, index) => {
    let state: StepState = "waiting";
    if (operation.state === "done" || index < at) state = "done";
    else if (index === at) state = operation.state === "failed" ? "failed" : "active";
    return { label: step.label, state };
  });
}

/** How far the whole request is, from 0 to 100. */
export function progressPercent(operation: Following) {
  if (operation.state === "done") return 100;
  const withinOne = (position(operation) + 0.5) / STEPS.length;
  const completed = operation.snapshot?.completed ?? 0;
  return Math.min(100, Math.round(((completed + withinOne) / operation.total) * 100));
}

/** A time such as "45 s" or "2 min 05 s". */
export function duration(seconds: number) {
  if (seconds < 60) return `${seconds} s`;
  return `${Math.floor(seconds / 60)} min ${String(seconds % 60).padStart(2, "0")} s`;
}
