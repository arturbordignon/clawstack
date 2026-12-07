import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { get, post } from "@/lib/api/client";
import type { Conversation, Execution, Message } from "@/lib/api/types";

export function useConversations(agentId: string | undefined) {
  return useQuery({
    queryKey: ["conversations", agentId],
    queryFn: () => get<Conversation[]>(`/conversations?agent_id=${agentId}`),
    enabled: Boolean(agentId),
  });
}

export function useMessages(conversationId: string | null) {
  return useQuery({
    queryKey: ["conversations", "messages", conversationId],
    queryFn: () => get<Message[]>(`/conversations/${conversationId}/messages`),
    enabled: Boolean(conversationId),
  });
}

export function useSendMessage() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      agentId,
      conversationId,
      content,
    }: {
      agentId: string;
      conversationId: string | null;
      content: string;
    }) =>
      conversationId
        ? post<Execution>(`/conversations/${conversationId}/messages`, { content })
        : post<Execution>(`/agents/${agentId}/runs`, { input: content }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      void queryClient.invalidateQueries({ queryKey: ["executions"] });
    },
  });
}
