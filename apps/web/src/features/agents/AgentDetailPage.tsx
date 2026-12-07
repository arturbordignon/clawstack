import { useQuery } from "@tanstack/react-query";
import { Archive, CopyPlus, MessagesSquare, RotateCcw, Trash } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorNote, Loading, PageHeader } from "@/components/ui/page";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ExecutionTable } from "@/features/executions/ExecutionsPage";
import { useExecutions } from "@/features/executions/api";
import { MemoryList } from "@/features/memory/MemoryPage";
import { get } from "@/lib/api/client";
import type { Memory } from "@/lib/api/types";

import { AgentAvatar } from "./AgentAvatar";
import { AgentEditor } from "./AgentEditor";
import { useAgent, useAgentMutations, useTools } from "./api";

export function AgentDetailPage() {
  const { agentId } = useParams();
  const agent = useAgent(agentId);
  const tools = useTools();
  const executions = useExecutions({ agentId, limit: 50 });
  const memories = useQuery({
    queryKey: ["memories", { agentId }],
    queryFn: () => get<Memory[]>(`/memories?agent_id=${agentId}&limit=100`),
    enabled: Boolean(agentId),
  });
  const { update, duplicate, remove } = useAgentMutations();
  const navigate = useNavigate();
  const [confirmDelete, setConfirmDelete] = useState(false);

  if (agent.isPending || tools.isPending) return <Loading />;
  if (!agent.data || !tools.data) return <ErrorNote error={agent.error ?? tools.error} />;
  const a = agent.data;
  const archived = a.status === "archived";

  return (
    <>
      <PageHeader
        title={
          <span className="flex items-center gap-3">
            <AgentAvatar name={a.name} avatar={a.avatar} />
            {a.name}
            {archived ? <span className="text-sm font-normal text-muted">archived</span> : null}
          </span>
        }
        description={a.description || undefined}
        actions={
          <>
            {!archived ? (
              <Button variant="primary" onClick={() => void navigate(`/chat/${a.id}`)}>
                <MessagesSquare /> Chat
              </Button>
            ) : null}
            <Button
              onClick={() =>
                duplicate.mutate(a.id, { onSuccess: (copy) => void navigate(`/agents/${copy.id}`) })
              }
            >
              <CopyPlus /> Duplicate
            </Button>
            <Button
              onClick={() =>
                update.mutate({ id: a.id, body: { status: archived ? "active" : "archived" } })
              }
            >
              {archived ? (
                <>
                  <RotateCcw /> Restore
                </>
              ) : (
                <>
                  <Archive /> Archive
                </>
              )}
            </Button>
            <Button
              variant="danger"
              size="icon"
              aria-label="Delete agent"
              onClick={() => setConfirmDelete(true)}
            >
              <Trash />
            </Button>
          </>
        }
      />
      <ErrorNote error={duplicate.error ?? remove.error} className="mb-4" />
      <Tabs defaultValue="configuration">
        <TabsList>
          <TabsTrigger value="configuration">Configuration</TabsTrigger>
          <TabsTrigger value="runs">
            Runs{executions.data ? ` (${executions.data.length})` : ""}
          </TabsTrigger>
          <TabsTrigger value="memory">
            Memory{memories.data ? ` (${memories.data.length})` : ""}
          </TabsTrigger>
        </TabsList>
        <TabsContent value="configuration" className="pt-6">
          <AgentEditor key={a.id} agent={a} catalog={tools.data} />
        </TabsContent>
        <TabsContent value="runs" className="pt-6">
          {executions.data?.length ? (
            <ExecutionTable executions={executions.data} />
          ) : (
            <EmptyState title="This agent has not run yet">
              Start a conversation in{" "}
              <Link className="text-signal hover:underline" to={`/chat/${a.id}`}>
                Chat
              </Link>
              .
            </EmptyState>
          )}
        </TabsContent>
        <TabsContent value="memory" className="pt-6">
          <MemoryList memories={memories.data ?? []} loading={memories.isPending} />
        </TabsContent>
      </Tabs>
      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={`Delete ${a.name}?`}
        description="This deletes the agent with all its conversations, execution history and agent-specific memories. Archive it instead to keep the history."
      >
        <div className="flex justify-end gap-2">
          <Button onClick={() => setConfirmDelete(false)}>Keep agent</Button>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() => remove.mutate(a.id, { onSuccess: () => void navigate("/agents") })}
          >
            Delete agent
          </Button>
        </div>
      </Dialog>
    </>
  );
}
