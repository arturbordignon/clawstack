import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash } from "lucide-react";
import { useDeferredValue, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { useAgents } from "@/features/agents/api";
import { del, get, post } from "@/lib/api/client";
import { formatRelative } from "@/lib/format";
import type { Memory, MemoryKind } from "@/lib/api/types";

const KINDS: { value: MemoryKind; label: string }[] = [
  { value: "fact", label: "Fact" },
  { value: "preference", label: "Preference" },
  { value: "episode", label: "Episode" },
  { value: "note", label: "Note" },
];

export function MemoryPage() {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<MemoryKind | "">("");
  const deferred = useDeferredValue(query);
  const params = new URLSearchParams({ limit: "200" });
  if (deferred.trim()) params.set("q", deferred.trim());
  if (kind) params.set("kind", kind);
  const memories = useQuery({
    queryKey: ["memories", { q: deferred, kind }],
    queryFn: () => get<Memory[]>(`/memories?${params.toString()}`),
  });

  return (
    <>
      <PageHeader
        title="Memory"
        description="What your agents remember between conversations. Only you and your own agents can read these. Delete anything you do not want kept."
      />
      <div className="grid gap-8 xl:grid-cols-[1fr_22rem]">
        <div>
          <div className="mb-4 flex flex-wrap gap-2">
            <Input
              aria-label="Search memories"
              placeholder="Search memories"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="max-w-sm"
            />
            <Select
              aria-label="Filter by kind"
              value={kind}
              onChange={(e) => setKind(e.target.value as MemoryKind | "")}
              className="w-40"
            >
              <option value="">All kinds</option>
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </Select>
          </div>
          <ErrorNote error={memories.error} />
          <MemoryList memories={memories.data ?? []} loading={memories.isPending} />
        </div>
        <NewMemory />
      </div>
    </>
  );
}

export function MemoryList({ memories, loading }: { memories: Memory[]; loading: boolean }) {
  const agents = useAgents(true);
  const names = new Map(agents.data?.map((a) => [a.id, a.name]));
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: (id: string) => del(`/memories/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["memories"] }),
  });

  if (loading) return <Loading />;
  if (!memories.length) {
    return (
      <EmptyState title="No memories">
        Agents with the memory_save tool add memories here, and you can add your own.
      </EmptyState>
    );
  }
  return (
    <Panel>
      <ErrorNote error={remove.error} className="m-3" />
      <ul>
        {memories.map((m) => {
          const executionId = (m.source as { execution_id?: string }).execution_id;
          return (
            <li
              key={m.id}
              className="flex items-start gap-4 border-b border-rule/70 px-5 py-3.5 last:border-0"
            >
              <div className="min-w-0 flex-1">
                <p className="text-sm whitespace-pre-wrap">{m.content}</p>
                <p className="mt-1 text-xs text-muted">
                  {KINDS.find((k) => k.value === m.kind)?.label},{" "}
                  {m.agent_id ? `only ${names.get(m.agent_id) ?? "one agent"}` : "all your agents"},{" "}
                  {executionId ? (
                    <Link to={`/executions/${executionId}`} className="text-signal hover:underline">
                      saved during a run
                    </Link>
                  ) : (
                    "added by you"
                  )}{" "}
                  {formatRelative(m.created_at)}
                  {m.expires_at ? `, expires ${formatRelative(m.expires_at)}` : ""}
                </p>
              </div>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Delete memory"
                onClick={() => remove.mutate(m.id)}
              >
                <Trash />
              </Button>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function NewMemory() {
  const agents = useAgents();
  const queryClient = useQueryClient();
  const [content, setContent] = useState("");
  const [kind, setKind] = useState<MemoryKind>("fact");
  const [agentId, setAgentId] = useState("");
  const create = useMutation({
    mutationFn: () => post<Memory>("/memories", { content, kind, agent_id: agentId || undefined }),
    onSuccess: () => {
      setContent("");
      void queryClient.invalidateQueries({ queryKey: ["memories"] });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <Panel className="self-start px-5 py-4">
      <h2 className="mb-4 font-semibold">Add a memory</h2>
      <form onSubmit={submit} className="grid gap-4">
        <Field label="Content">
          {(id) => (
            <Textarea
              id={id}
              required
              rows={4}
              value={content}
              onChange={(e) => setContent(e.target.value)}
            />
          )}
        </Field>
        <Field label="Kind">
          {(id) => (
            <Select id={id} value={kind} onChange={(e) => setKind(e.target.value as MemoryKind)}>
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Visible to">
          {(id) => (
            <Select id={id} value={agentId} onChange={(e) => setAgentId(e.target.value)}>
              <option value="">All your agents</option>
              {agents.data?.map((a) => (
                <option key={a.id} value={a.id}>
                  Only {a.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <ErrorNote error={create.error} />
        <Button type="submit" variant="primary" disabled={create.isPending}>
          <Plus /> Add memory
        </Button>
      </form>
    </Panel>
  );
}
