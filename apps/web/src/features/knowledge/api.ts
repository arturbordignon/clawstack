import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { del, get, patch, post, uploadFile } from "@/lib/api/client";
import type {
  Collection,
  CollectionCreate,
  DocumentChunk,
  KnowledgeDocument,
} from "@/lib/api/types";

export const collectionsKey = ["collections"] as const;

export function useCollections() {
  return useQuery({ queryKey: collectionsKey, queryFn: () => get<Collection[]>("/collections") });
}

export function useCollection(id: string | undefined) {
  return useQuery({
    queryKey: [...collectionsKey, id],
    queryFn: () => get<Collection>(`/collections/${id}`),
    enabled: Boolean(id),
  });
}

export function useDocuments(collectionId: string | undefined) {
  return useQuery({
    queryKey: [...collectionsKey, collectionId, "documents"],
    queryFn: () => get<KnowledgeDocument[]>(`/collections/${collectionId}/documents`),
    enabled: Boolean(collectionId),
    refetchInterval: (query) =>
      query.state.data?.some((d) => d.status === "pending" || d.status === "processing")
        ? 1500
        : false,
  });
}

export function useChunks(documentId: string | null) {
  return useQuery({
    queryKey: ["documents", documentId, "chunks"],
    queryFn: () => get<DocumentChunk[]>(`/documents/${documentId}/chunks?limit=500`),
    enabled: Boolean(documentId),
  });
}

export function useKnowledgeMutations(collectionId?: string) {
  const queryClient = useQueryClient();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: collectionsKey });
  return {
    create: useMutation({
      mutationFn: (body: CollectionCreate) => post<Collection>("/collections", body),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: (body: Record<string, unknown>) =>
        patch<Collection>(`/collections/${collectionId}`, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: () => del(`/collections/${collectionId}`),
      onSuccess: invalidate,
    }),
    upload: useMutation({
      mutationFn: (file: File) =>
        uploadFile<KnowledgeDocument>(
          `/collections/${collectionId}/documents?filename=${encodeURIComponent(file.name)}`,
          file,
        ),
      onSuccess: invalidate,
    }),
    fromUrl: useMutation({
      mutationFn: (url: string) =>
        post<KnowledgeDocument>(`/collections/${collectionId}/documents/from-url`, { url }),
      onSuccess: invalidate,
    }),
    reprocess: useMutation({
      mutationFn: (documentId: string) =>
        post<KnowledgeDocument>(`/documents/${documentId}/reprocess`),
      onSuccess: invalidate,
    }),
    removeDocument: useMutation({
      mutationFn: (documentId: string) => del(`/documents/${documentId}`),
      onSuccess: invalidate,
    }),
  };
}
