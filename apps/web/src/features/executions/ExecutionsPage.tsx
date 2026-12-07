import { Link, useSearchParams } from "react-router";

import { Select } from "@/components/ui/field";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { StatusBadge } from "@/components/ui/status";
import { useAgents } from "@/features/agents/api";
import { formatCost, formatDuration, formatRelative, formatTokens } from "@/lib/format";
import type { Execution, ExecutionStatus } from "@/lib/api/types";

import { useExecutions } from "./api";

const STATUSES: ExecutionStatus[] = [
  "queued",
  "running",
  "awaiting_approval",
  "succeeded",
  "failed",
  "cancelled",
  "timed_out",
];

export function ExecutionsPage() {
  const [params, setParams] = useSearchParams();
  const agentId = params.get("agent") ?? "";
  const status = (params.get("status") ?? "") as ExecutionStatus | "";
  const scheduleId = params.get("schedule") ?? undefined;
  const agents = useAgents(true);
  const executions = useExecutions({ agentId, status, scheduleId, limit: 100 });
  const names = new Map(agents.data?.map((a) => [a.id, a.name]));

  const setFilter = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };

  return (
    <>
      <PageHeader
        title="Executions"
        description="Every agent run with its status, limits and resource use. Open one to see its trace."
        actions={
          <>
            <Select
              aria-label="Filter by agent"
              value={agentId}
              onChange={(e) => setFilter("agent", e.target.value)}
              className="w-44"
            >
              <option value="">All agents</option>
              {agents.data?.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
            <Select
              aria-label="Filter by status"
              value={status}
              onChange={(e) => setFilter("status", e.target.value)}
              className="w-44"
            >
              <option value="">All statuses</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s.replace("_", " ")}
                </option>
              ))}
            </Select>
          </>
        }
      />
      {scheduleId ? (
        <p className="mb-4 text-sm text-muted">
          Showing runs of one schedule.{" "}
          <button
            type="button"
            className="text-signal hover:underline"
            onClick={() => setFilter("schedule", "")}
          >
            Show all runs
          </button>
        </p>
      ) : null}
      <ErrorNote error={executions.error} />
      {executions.isPending ? (
        <Loading />
      ) : executions.data?.length ? (
        <ExecutionTable executions={executions.data} agentNames={names} />
      ) : (
        <EmptyState title="No executions match">
          Runs appear here when you chat with an agent or start one through the API.
        </EmptyState>
      )}
    </>
  );
}

export function ExecutionTable({
  executions,
  agentNames,
}: {
  executions: Execution[];
  agentNames?: Map<string, string>;
}) {
  return (
    <Panel className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-faint">
          <tr className="border-b border-rule">
            <th className="px-4 py-2.5 font-medium">Request</th>
            {agentNames ? <th className="px-4 py-2.5 font-medium">Agent</th> : null}
            <th className="px-4 py-2.5 font-medium">Status</th>
            <th className="px-4 py-2.5 text-right font-medium">Steps</th>
            <th className="px-4 py-2.5 text-right font-medium">Tokens</th>
            <th className="px-4 py-2.5 text-right font-medium">Time</th>
            <th className="px-4 py-2.5 text-right font-medium">Cost estimate</th>
            <th className="px-4 py-2.5 text-right font-medium">Queued</th>
          </tr>
        </thead>
        <tbody>
          {executions.map((e) => (
            <tr key={e.id} className="border-b border-rule/70 last:border-0 hover:bg-sunken/50">
              <td className="max-w-80 px-4 py-2.5">
                <Link
                  to={`/executions/${e.id}`}
                  className="block truncate font-medium hover:text-signal"
                >
                  {e.input}
                </Link>
                {triggerLabel(e.trigger) ? (
                  <span className="block truncate text-xs text-muted">
                    {triggerLabel(e.trigger)}
                  </span>
                ) : null}
              </td>
              {agentNames ? (
                <td className="px-4 py-2.5 text-muted">
                  {(e.agent_id && agentNames.get(e.agent_id)) ?? "Deleted agent"}
                </td>
              ) : null}
              <td className="px-4 py-2.5">
                <StatusBadge status={e.status} />
              </td>
              <td className="px-4 py-2.5 text-right tabular-nums text-muted">
                {e.iterations} / {e.tool_call_count}
              </td>
              <td className="px-4 py-2.5 text-right tabular-nums text-muted">
                {formatTokens(e.input_tokens + e.output_tokens)}
              </td>
              <td className="px-4 py-2.5 text-right tabular-nums text-muted">
                {formatDuration(e.active_ms)}
              </td>
              <td className="px-4 py-2.5 text-right tabular-nums text-muted">
                {formatCost(e.cost_estimate_usd)}
              </td>
              <td className="px-4 py-2.5 text-right text-muted">{formatRelative(e.queued_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="border-t border-rule px-4 py-2 text-xs text-faint">
        Steps are model calls and tool calls. Cost estimates use prices an administrator entered for
        the model; runs without a price show none.
      </p>
    </Panel>
  );
}

export function triggerLabel(trigger: Record<string, unknown>): string | null {
  const name = typeof trigger.schedule_name === "string" ? trigger.schedule_name : "a schedule";
  switch (trigger.type) {
    case "schedule":
      return `Started by schedule ${name}`;
    case "webhook":
      return `Started by a webhook call to ${name}`;
    case "manual":
      return `Started manually from ${name}`;
    case "mcp":
      return "Started from a connected AI app";
    default:
      return null;
  }
}
