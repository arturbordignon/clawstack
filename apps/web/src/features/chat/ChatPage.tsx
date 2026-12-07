import { useQuery } from "@tanstack/react-query";
import { Plus, SendHorizontal, Square } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import { Button, buttonVariants } from "@/components/ui/button";
import { Select, Textarea } from "@/components/ui/field";
import { EmptyState, ErrorNote, Loading } from "@/components/ui/page";
import { ACTIVE_STATUSES, StatusBadge } from "@/components/ui/status";
import { useAgents } from "@/features/agents/api";
import { ApprovalCard } from "@/features/approvals/ApprovalCard";
import { asCitations, Sources } from "@/features/knowledge/Sources";
import { useCancelExecution, useExecution, useTrace } from "@/features/executions/api";
import { useLiveExecution } from "@/features/executions/useLiveExecution";
import { get } from "@/lib/api/client";
import { formatRelative } from "@/lib/format";
import type { Approval } from "@/lib/api/types";
import { cn } from "@/lib/utils";

import { useConversations, useMessages, useSendMessage } from "./api";
import { Transcript } from "./Transcript";

export function ChatPage() {
  const { agentId } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const agents = useAgents();
  const conversationId = params.get("conversation");
  const conversations = useConversations(agentId);
  const messages = useMessages(conversationId);
  const send = useSendMessage();
  const [draft, setDraft] = useState("");
  // The run just started from this page, until the transcript catches up with it.
  const [pending, setPending] = useState<{ conversationId: string; executionId: string } | null>(
    null,
  );
  const bottom = useRef<HTMLDivElement>(null);

  const firstAgentId = agents.data?.[0]?.id;
  useEffect(() => {
    if (!agentId && firstAgentId) void navigate(`/chat/${firstAgentId}`, { replace: true });
  }, [agentId, firstAgentId, navigate]);

  const pendingExecution =
    pending && pending.conversationId === conversationId ? pending.executionId : null;
  const lastExecutionId = pendingExecution ?? messages.data?.at(-1)?.execution_id ?? undefined;
  const execution = useExecution(lastExecutionId);
  const trace = useTrace(lastExecutionId);
  const status = execution.data?.status;
  const active = status !== undefined && ACTIVE_STATUSES.includes(status);
  const citations = asCitations(execution.data?.citations);
  const live = useLiveExecution(lastExecutionId, status, trace.data);
  // Model calls whose message the transcript already shows; their streamed text is done.
  const shownCalls =
    messages.data?.filter((m) => m.role === "assistant" && m.execution_id === lastExecutionId)
      .length ?? 0;
  const streamingText = live.streamingIteration > shownCalls ? live.streamingText : "";
  const cancel = useCancelExecution();
  const approvals = useQuery({
    queryKey: ["approvals", "execution", lastExecutionId],
    queryFn: () => get<Approval[]>(`/approvals?execution_id=${lastExecutionId}&status=pending`),
    enabled: status === "awaiting_approval",
  });

  useEffect(() => {
    if (trace.data?.length) void messages.refetch();
    // Refresh the transcript whenever a new trace event lands.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trace.data?.length]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [messages.data?.length, streamingText]);

  if (agents.isPending) return <Loading />;
  if (!agents.data?.length) {
    return (
      <EmptyState
        title="No agents to talk to"
        action={
          <Link to="/agents" className={buttonVariants({ variant: "primary" })}>
            Create an agent
          </Link>
        }
      >
        Chat needs an agent with a provider and a model.
      </EmptyState>
    );
  }
  const agent = agents.data.find((a) => a.id === agentId);

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const content = draft.trim();
    if (!content || !agentId || active) return;
    send.mutate(
      { agentId, conversationId, content },
      {
        onSuccess: (created) => {
          setDraft("");
          setPending({ conversationId: created.conversation_id, executionId: created.id });
          if (!conversationId)
            setParams({ conversation: created.conversation_id }, { replace: true });
          void messages.refetch();
        },
      },
    );
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <div className="-my-9 grid h-dvh grid-cols-[17rem_1fr] max-lg:grid-cols-1 max-md:-my-9">
      <aside className="flex flex-col gap-3 overflow-y-auto border-r border-rule py-9 pr-5 max-lg:hidden">
        <Select
          aria-label="Agent"
          value={agentId ?? ""}
          onChange={(e) => void navigate(`/chat/${e.target.value}`)}
        >
          {agents.data.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
        <Button onClick={() => setParams({}, { replace: true })} disabled={!conversationId}>
          <Plus /> New conversation
        </Button>
        <nav aria-label="Conversations" className="grid gap-0.5">
          {conversations.data?.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setParams({ conversation: c.id }, { replace: true })}
              className={cn(
                "rounded-control px-2.5 py-2 text-left text-sm hover:bg-sunken",
                c.id === conversationId && "bg-sunken font-medium",
              )}
            >
              <span className="block truncate">{c.title || "Untitled"}</span>
              <span className="block text-xs text-muted">{formatRelative(c.updated_at)}</span>
            </button>
          ))}
        </nav>
      </aside>

      <section className="flex min-w-0 flex-col py-9 lg:pl-8" aria-label="Conversation">
        <header className="mb-6 flex items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold tracking-tight">{agent?.name ?? "Chat"}</h1>
            <p className="font-mono text-xs text-muted">{agent?.model}</p>
          </div>
          {execution.data && lastExecutionId ? (
            <div className="flex items-center gap-3">
              <StatusBadge status={execution.data.status} />
              <Link
                to={`/executions/${lastExecutionId}`}
                className="text-xs text-signal hover:underline"
              >
                Trace
              </Link>
              {active ? (
                <Button size="sm" variant="danger" onClick={() => cancel.mutate(lastExecutionId)}>
                  <Square /> Stop
                </Button>
              ) : null}
            </div>
          ) : null}
        </header>

        <div className="flex-1 overflow-y-auto pr-2">
          {conversationId && messages.isPending ? <Loading /> : null}
          {!conversationId ? (
            <p className="mt-10 text-sm text-muted">
              {agent?.instructions
                ? "Send a message to start a new conversation."
                : "This agent has no instructions yet. You can still talk to it, or add instructions on its page."}
            </p>
          ) : null}
          <Transcript messages={messages.data ?? []} />
          {!active && citations ? (
            <Sources citations={citations} className="mt-3 max-w-[85%]" />
          ) : null}
          {streamingText ? (
            <div className="mt-6 max-w-[85%] text-sm leading-relaxed whitespace-pre-wrap">
              {streamingText}
            </div>
          ) : null}
          {active && !streamingText && status !== "awaiting_approval" ? (
            <p className="mt-6 text-sm text-muted" role="status">
              {status === "queued" ? "Waiting for a worker" : "Working"}
            </p>
          ) : null}
          {approvals.data?.map((approval) => (
            <ApprovalCard key={approval.id} approval={approval} className="mt-6 max-w-[85%]" />
          ))}
          {execution.data?.error_message && !active ? (
            <p className="mt-6 text-sm text-bad" role="alert">
              The run stopped: {execution.data.error_message}
            </p>
          ) : null}
          <div ref={bottom} />
        </div>

        <form onSubmit={submit} className="mt-4 flex items-end gap-2">
          <Textarea
            aria-label="Message"
            placeholder={
              active
                ? "Wait for the current run to finish"
                : `Message ${agent?.name ?? "the agent"}`
            }
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            rows={2}
            className="min-h-0 resize-none"
            disabled={active}
          />
          <Button
            type="submit"
            variant="primary"
            size="icon"
            className="size-11"
            aria-label="Send"
            disabled={active || send.isPending || !draft.trim()}
          >
            <SendHorizontal />
          </Button>
        </form>
        <ErrorNote error={send.error ?? cancel.error} className="mt-2" />
      </section>
    </div>
  );
}
