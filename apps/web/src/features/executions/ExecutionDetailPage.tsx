import { Link, useParams } from "react-router";

import { Button } from "@/components/ui/button";
import { Code, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { ACTIVE_STATUSES, StatusBadge } from "@/components/ui/status";
import { ApprovalCard } from "@/features/approvals/ApprovalCard";
import { asCitations, Sources } from "@/features/knowledge/Sources";
import { useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api/client";
import { formatCost, formatDateTime, formatDuration, shortId } from "@/lib/format";
import type { Approval } from "@/lib/api/types";

import { useCancelExecution, useExecution, useTrace } from "./api";
import { TraceWaterfall } from "./TraceWaterfall";
import { useLiveExecution } from "./useLiveExecution";

export function ExecutionDetailPage() {
  const { executionId } = useParams();
  const execution = useExecution(executionId);
  const trace = useTrace(executionId);
  const cancel = useCancelExecution();
  const approvals = useQuery({
    queryKey: ["approvals", "execution", executionId],
    queryFn: () => get<Approval[]>(`/approvals?execution_id=${executionId}&status=pending`),
    enabled: execution.data?.status === "awaiting_approval",
  });
  const { streamingText, live } = useLiveExecution(executionId, execution.data?.status, trace.data);

  if (execution.isPending) return <Loading />;
  if (execution.error || !execution.data) return <ErrorNote error={execution.error} />;
  const e = execution.data;
  const snapshot = e.agent_snapshot as { name?: string; limits?: Record<string, number | null> };
  const active = ACTIVE_STATUSES.includes(e.status);
  const citations = asCitations(e.citations);

  return (
    <>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            Execution{" "}
            <span className="font-mono text-lg font-normal text-muted">{shortId(e.id)}</span>
            <StatusBadge status={e.status} />
          </span>
        }
        description={
          <span className="flex flex-wrap gap-x-4 gap-y-1">
            <span>
              {snapshot.name ?? "Agent"} on {e.provider_name}/{e.model}
            </span>
            {e.agent_id ? (
              <Link className="text-signal hover:underline" to={`/agents/${e.agent_id}`}>
                Open agent
              </Link>
            ) : null}
            {e.agent_id ? (
              <Link
                className="text-signal hover:underline"
                to={`/chat/${e.agent_id}?conversation=${e.conversation_id}`}
              >
                Open conversation
              </Link>
            ) : null}
          </span>
        }
        actions={
          active ? (
            <Button
              variant="danger"
              onClick={() => cancel.mutate(e.id)}
              disabled={cancel.isPending}
            >
              Cancel run
            </Button>
          ) : null
        }
      />
      <ErrorNote error={cancel.error} className="mb-4" />

      <dl className="mb-8 grid grid-cols-2 gap-x-8 gap-y-4 text-sm sm:grid-cols-3 lg:grid-cols-6">
        <Stat
          label="Model calls"
          value={`${e.iterations} of ${snapshot.limits?.max_iterations ?? "?"}`}
        />
        <Stat
          label="Tool calls"
          value={`${e.tool_call_count} of ${snapshot.limits?.max_tool_calls ?? "?"}`}
        />
        <Stat
          label="Tokens"
          value={`${(e.input_tokens + e.output_tokens).toLocaleString()}${snapshot.limits?.max_total_tokens ? ` of ${snapshot.limits.max_total_tokens.toLocaleString()}` : ""}`}
        />
        <Stat label="Active time" value={formatDuration(e.active_ms)} />
        <Stat label="Cost estimate" value={formatCost(e.cost_estimate_usd)} />
        <Stat label="Queued" value={formatDateTime(e.queued_at)} />
      </dl>

      {e.error_message ? (
        <div className="mb-6 rounded-control border border-bad/30 bg-bad/5 px-4 py-3 text-sm">
          <p className="font-medium text-bad">{e.error_code}</p>
          <p className="mt-0.5 text-ink">{e.error_message}</p>
        </div>
      ) : null}

      {approvals.data?.map((approval) => (
        <ApprovalCard key={approval.id} approval={approval} className="mb-6" />
      ))}

      <Panel className="mb-6 px-5 py-4">
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="font-semibold">Trace</h2>
          {live ? <span className="text-xs text-run">Live</span> : null}
        </div>
        {trace.isPending ? <Loading /> : <TraceWaterfall events={trace.data ?? []} live={live} />}
        {streamingText ? (
          <div className="mt-4">
            <p className="mb-1.5 text-xs text-muted">Streaming response</p>
            <Code value={streamingText} />
          </div>
        ) : null}
      </Panel>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel className="px-5 py-4">
          <h2 className="mb-3 font-semibold">Request</h2>
          <p className="text-sm whitespace-pre-wrap">{e.input}</p>
        </Panel>
        <Panel className="px-5 py-4">
          <h2 className="mb-3 font-semibold">Final response</h2>
          {e.output ? (
            <>
              <p className="text-sm whitespace-pre-wrap">{e.output}</p>
              {citations ? <Sources citations={citations} className="mt-4" /> : null}
            </>
          ) : (
            <p className="text-sm text-muted">
              {active ? "Not finished yet." : "No response was produced."}
            </p>
          )}
        </Panel>
      </div>

      <details className="mt-6">
        <summary className="cursor-pointer text-sm text-muted hover:text-ink">
          Agent configuration used for this run
        </summary>
        <Code value={e.agent_snapshot} className="mt-3" />
      </details>
    </>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 font-medium tabular-nums">{value}</dd>
    </div>
  );
}
