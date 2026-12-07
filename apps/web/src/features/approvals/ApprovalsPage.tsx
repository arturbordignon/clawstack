import { useQuery } from "@tanstack/react-query";

import { usePendingApprovals } from "@/app/AppShell";
import { EmptyState, ErrorNote, Loading, PageHeader } from "@/components/ui/page";
import { get } from "@/lib/api/client";
import type { Approval } from "@/lib/api/types";

import { ApprovalCard } from "./ApprovalCard";

export function ApprovalsPage() {
  const pending = usePendingApprovals();
  const history = useQuery({
    queryKey: ["approvals", "all"],
    queryFn: () => get<Approval[]>("/approvals"),
  });
  const decided = history.data?.filter((a) => a.status !== "pending").slice(0, 20) ?? [];

  return (
    <>
      <PageHeader
        title="Approvals"
        description="Tools marked as needing approval pause the run until you decide. Rejected calls are reported to the agent with your note."
      />
      <ErrorNote error={pending.error} />
      {pending.isPending ? (
        <Loading />
      ) : pending.data?.length ? (
        <div className="grid gap-4">
          {pending.data.map((approval) => (
            <ApprovalCard key={approval.id} approval={approval} showExecutionLink />
          ))}
        </div>
      ) : (
        <EmptyState title="Nothing is waiting for you">
          When an agent calls a tool that requires approval, the request shows up here.
        </EmptyState>
      )}
      {decided.length ? (
        <section className="mt-12">
          <h2 className="mb-4 font-semibold">Recent decisions</h2>
          <div className="grid gap-3 opacity-90">
            {decided.map((approval) => (
              <ApprovalCard key={approval.id} approval={approval} showExecutionLink />
            ))}
          </div>
        </section>
      ) : null}
    </>
  );
}
