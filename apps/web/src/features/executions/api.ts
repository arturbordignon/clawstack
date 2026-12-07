import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ACTIVE_STATUSES } from "@/components/ui/status";
import { get, post } from "@/lib/api/client";
import type {
  Approval,
  Execution,
  ExecutionDetail,
  ExecutionStatus,
  TraceEvent,
} from "@/lib/api/types";

export function useExecutions(filters: {
  agentId?: string;
  status?: ExecutionStatus | "";
  scheduleId?: string;
  limit?: number;
}) {
  const params = new URLSearchParams({ limit: String(filters.limit ?? 50) });
  if (filters.agentId) params.set("agent_id", filters.agentId);
  if (filters.status) params.set("status", filters.status);
  if (filters.scheduleId) params.set("schedule_id", filters.scheduleId);
  return useQuery({
    queryKey: ["executions", "list", filters],
    queryFn: () => get<Execution[]>(`/executions?${params.toString()}`),
    refetchInterval: (query) =>
      query.state.data?.some((e) => ACTIVE_STATUSES.includes(e.status)) ? 2000 : false,
  });
}

export function useExecution(id: string | undefined) {
  return useQuery({
    queryKey: ["executions", id],
    queryFn: () => get<ExecutionDetail>(`/executions/${id}`),
    enabled: Boolean(id),
  });
}

export function useTrace(id: string | undefined) {
  return useQuery({
    queryKey: ["executions", id, "events"],
    queryFn: () => get<TraceEvent[]>(`/executions/${id}/events`),
    enabled: Boolean(id),
  });
}

export function useCancelExecution() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => post<Execution>(`/executions/${id}/cancel`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["executions"] }),
  });
}

export function useDecideApproval() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, approve, note }: { id: string; approve: boolean; note?: string }) =>
      post<Approval>(`/approvals/${id}`, { approve, note: note || undefined }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["approvals"] });
      void queryClient.invalidateQueries({ queryKey: ["executions"] });
    },
  });
}
