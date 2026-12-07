import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { del, get, patch, post } from "@/lib/api/client";
import type {
  Agent,
  AgentCreate,
  AgentTemplate,
  AgentUpdate,
  Execution,
  Tool,
} from "@/lib/api/types";

export const agentsKey = ["agents"] as const;

export function useAgents(includeArchived = false) {
  return useQuery({
    queryKey: [...agentsKey, { includeArchived }],
    queryFn: () => get<Agent[]>(`/agents?include_archived=${includeArchived}`),
  });
}

export function useAgent(id: string | undefined) {
  return useQuery({
    queryKey: [...agentsKey, id],
    queryFn: () => get<Agent>(`/agents/${id}`),
    enabled: Boolean(id),
  });
}

export function useTemplates() {
  return useQuery({
    queryKey: ["agent-templates"],
    queryFn: () => get<AgentTemplate[]>("/agent-templates"),
    staleTime: Infinity,
  });
}

export function useTools() {
  return useQuery({
    queryKey: ["tools"],
    queryFn: () => get<Tool[]>("/tools"),
    staleTime: Infinity,
  });
}

export function useAgentMutations() {
  const queryClient = useQueryClient();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: agentsKey });
  return {
    create: useMutation({
      mutationFn: (body: AgentCreate) => post<Agent>("/agents", body),
      onSuccess: invalidate,
    }),
    fromTemplate: useMutation({
      mutationFn: (body: {
        template_id: string;
        provider_id: string;
        model: string;
        name?: string;
      }) => post<Agent>("/agents/from-template", body),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: string; body: AgentUpdate }) =>
        patch<Agent>(`/agents/${id}`, body),
      onSuccess: invalidate,
    }),
    duplicate: useMutation({
      mutationFn: (id: string) => post<Agent>(`/agents/${id}/duplicate`),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: string) => del(`/agents/${id}`),
      onSuccess: invalidate,
    }),
  };
}

export function useRunAgent() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      agentId,
      input,
      conversationId,
    }: {
      agentId: string;
      input: string;
      conversationId?: string;
    }) => post<Execution>(`/agents/${agentId}/runs`, { input, conversation_id: conversationId }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["executions"] }),
  });
}
