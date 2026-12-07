import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Code, ErrorNote } from "@/components/ui/page";
import { useDecideApproval } from "@/features/executions/api";
import { formatRelative } from "@/lib/format";
import type { Approval } from "@/lib/api/types";
import { cn } from "@/lib/utils";

export function ApprovalCard({
  approval,
  className,
  showExecutionLink = false,
}: {
  approval: Approval;
  className?: string;
  showExecutionLink?: boolean;
}) {
  const decide = useDecideApproval();
  const [note, setNote] = useState("");
  const pending = approval.status === "pending";

  return (
    <section
      className={cn("rounded-panel border border-gate/40 bg-surface px-5 py-4", className)}
      aria-label={`Approval for ${approval.tool_name}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <ShieldCheck className="mt-0.5 size-4 text-gate" aria-hidden />
          <div>
            <p className="font-medium">
              The agent wants to call{" "}
              <span className="font-mono text-[13px]">{approval.tool_name}</span>
            </p>
            <p className="text-xs text-muted">
              Requested {formatRelative(approval.created_at)}
              {showExecutionLink ? (
                <>
                  {" in "}
                  <Link
                    to={`/executions/${approval.execution_id}`}
                    className="text-signal hover:underline"
                  >
                    this execution
                  </Link>
                </>
              ) : null}
            </p>
          </div>
        </div>
        {!pending ? (
          <span
            className={cn(
              "text-xs font-medium",
              approval.status === "approved" ? "text-ok" : "text-bad",
            )}
          >
            {approval.status === "approved" ? "Approved" : "Rejected"}
            {approval.note ? `: ${approval.note}` : ""}
          </span>
        ) : null}
      </div>
      <Code value={approval.arguments} className="mt-3" />
      {pending ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Input
            aria-label="Note for the agent (optional)"
            placeholder="Note for the agent (optional)"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="max-w-sm flex-1"
          />
          <Button
            variant="approve"
            onClick={() => decide.mutate({ id: approval.id, approve: true, note })}
            disabled={decide.isPending}
          >
            Approve
          </Button>
          <Button
            variant="danger"
            onClick={() => decide.mutate({ id: approval.id, approve: false, note })}
            disabled={decide.isPending}
          >
            Reject
          </Button>
        </div>
      ) : null}
      <ErrorNote error={decide.error} className="mt-3" />
    </section>
  );
}
