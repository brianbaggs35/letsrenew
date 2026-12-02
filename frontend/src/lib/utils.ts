import type { ClassValue } from "clsx";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";

/** Joins class names and resolves conflicting Tailwind utilities, the way every shadcn/vue component expects. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
