import type { ExecutionStatus } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const STATUS: Record<ExecutionStatus, { label: string; tone: string; pulse?: boolean }> = {
  queued: { label: "Queued", tone: "text-idle bg-idle" },
  running: { label: "Running", tone: "text-run bg-run", pulse: true },
  awaiting_approval: { label: "Needs approval", tone: "text-gate bg-gate" },
  succeeded: { label: "Succeeded", tone: "text-ok bg-ok" },
  failed: { label: "Failed", tone: "text-bad bg-bad" },
  cancelled: { label: "Cancelled", tone: "text-idle bg-idle" },
  timed_out: { label: "Timed out", tone: "text-bad bg-bad" },
};

export function StatusBadge({ status }: { status: ExecutionStatus }) {
  const { label, tone, pulse } = STATUS[status];
  const [text, dot] = tone.split(" ");
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-xs font-medium", text)}>
      <span className={cn("size-1.5 rounded-full", dot, pulse && "animate-pulse")} aria-hidden />
      {label}
    </span>
  );
}

export const ACTIVE_STATUSES: ExecutionStatus[] = ["queued", "running", "awaiting_approval"];
