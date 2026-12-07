import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Select } from "@/components/ui/field";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { get } from "@/lib/api/client";
import { formatCost } from "@/lib/format";
import type { UsageBucket, UsageReport } from "@/lib/api/types";

export function UsagePage() {
  const [days, setDays] = useState(30);
  const usage = useQuery({
    queryKey: ["usage", days],
    queryFn: () => get<UsageReport>(`/usage?days=${days}`),
  });
  const totals = usage.data?.by_day.reduce(
    (sum, b) => ({
      executions: sum.executions + b.executions,
      tokens: sum.tokens + b.input_tokens + b.output_tokens,
      priced: sum.priced + b.priced_executions,
    }),
    { executions: 0, tokens: 0, priced: 0 },
  );

  return (
    <>
      <PageHeader
        title="Usage"
        description="Token use reported by your providers for your own runs. Costs are estimates from prices an administrator entered; providers that report no usage count as zero tokens."
        actions={
          <Select
            aria-label="Period"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="w-36"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </Select>
        }
      />
      <ErrorNote error={usage.error} />
      {usage.isPending ? (
        <Loading />
      ) : !usage.data || !totals?.executions ? (
        <EmptyState title="No runs in this period" />
      ) : (
        <>
          <p className="mb-8 text-sm text-muted">
            {totals.executions.toLocaleString()} runs used {totals.tokens.toLocaleString()} tokens.{" "}
            {totals.priced < totals.executions
              ? `${totals.executions - totals.priced} of them have no price configured and are not in the cost estimates.`
              : ""}
          </p>
          <div className="grid gap-6 xl:grid-cols-2">
            <UsageTable title="By agent" rows={usage.data.by_agent} />
            <UsageTable title="By model" rows={usage.data.by_model} />
            <UsageTable title="By day" rows={[...usage.data.by_day].reverse()} />
          </div>
        </>
      )}
    </>
  );
}

function UsageTable({ title, rows }: { title: string; rows: UsageBucket[] }) {
  return (
    <Panel className="overflow-x-auto">
      <h2 className="px-5 pt-4 pb-2 font-semibold">{title}</h2>
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-faint">
          <tr className="border-b border-rule">
            <th className="px-5 py-2 font-medium" />
            <th className="px-3 py-2 text-right font-medium">Runs</th>
            <th className="px-3 py-2 text-right font-medium">Input tokens</th>
            <th className="px-3 py-2 text-right font-medium">Output tokens</th>
            <th className="px-5 py-2 text-right font-medium">Cost estimate</th>
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {rows.map((row) => (
            <tr key={row.key} className="border-b border-rule/70 last:border-0">
              <td className="px-5 py-2 font-medium">{row.key}</td>
              <td className="px-3 py-2 text-right">{row.executions}</td>
              <td className="px-3 py-2 text-right">{row.input_tokens.toLocaleString()}</td>
              <td className="px-3 py-2 text-right">{row.output_tokens.toLocaleString()}</td>
              <td className="px-5 py-2 text-right text-muted">
                {row.cost_estimate_usd === null
                  ? "No price set"
                  : formatCost(row.cost_estimate_usd)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}
