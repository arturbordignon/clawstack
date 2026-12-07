import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { del, get, patch, post } from "@/lib/api/client";
import type { ModelInfo, Provider, ProviderCreate } from "@/lib/api/types";

export const providersKey = ["providers"] as const;

export function useProviders() {
  return useQuery({ queryKey: providersKey, queryFn: () => get<Provider[]>("/providers") });
}

export function useModels(providerId: string | null | undefined) {
  return useQuery({
    queryKey: ["providers", providerId, "models"],
    queryFn: () => get<ModelInfo[]>(`/providers/${providerId}/models`),
    enabled: Boolean(providerId),
    retry: false,
    staleTime: 60_000,
  });
}

export function useProviderMutations() {
  const queryClient = useQueryClient();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: providersKey });
  return {
    create: useMutation({
      mutationFn: (body: ProviderCreate) => post<Provider>("/providers", body),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
        patch<Provider>(`/providers/${id}`, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: string) => del(`/providers/${id}`),
      onSuccess: invalidate,
    }),
    check: useMutation({
      mutationFn: (id: string) =>
        post<{ ok: boolean; model_count: number; error: string | null }>(`/providers/${id}/check`),
      onSuccess: invalidate,
    }),
  };
}
