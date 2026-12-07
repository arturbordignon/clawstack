import { Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { useProviders } from "@/features/providers/api";
import { formatRelative } from "@/lib/format";

import { AgentAvatar } from "./AgentAvatar";
import { useAgents } from "./api";
import { NewAgentDialog } from "./NewAgentDialog";

export function AgentsPage() {
  const [showArchived, setShowArchived] = useState(false);
  const agents = useAgents(showArchived);
  const providers = useProviders();
  const [creating, setCreating] = useState(false);
  const providerNames = new Map(providers.data?.map((p) => [p.id, p.name]));

  return (
    <>
      <PageHeader
        title="Agents"
        description="Each agent has its own instructions, model, tools and limits. Runs use a snapshot of the agent taken when they start."
        actions={
          <>
            <label className="flex items-center gap-2 text-sm text-muted">
              <input
                type="checkbox"
                checked={showArchived}
                onChange={(e) => setShowArchived(e.target.checked)}
              />
              Show archived
            </label>
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Plus /> New agent
            </Button>
          </>
        }
      />
      <ErrorNote error={agents.error} />
      {agents.isPending ? (
        <Loading />
      ) : agents.data?.length ? (
        <Panel>
          <ul>
            {agents.data.map((agent) => (
              <li key={agent.id} className="border-b border-rule/70 last:border-0">
                <Link
                  to={`/agents/${agent.id}`}
                  className="flex items-center gap-4 px-5 py-4 hover:bg-sunken/50"
                >
                  <AgentAvatar name={agent.name} avatar={agent.avatar} />
                  <div className="min-w-0 flex-1">
                    <p className="flex items-center gap-2 font-medium">
                      {agent.name}
                      {agent.status === "archived" ? (
                        <span className="text-xs font-normal text-muted">archived</span>
                      ) : null}
                    </p>
                    <p className="truncate text-sm text-muted">
                      {agent.description || agent.instructions || "No instructions yet"}
                    </p>
                  </div>
                  <div className="hidden text-right text-sm sm:block">
                    <p className="font-mono text-[13px]">{agent.model}</p>
                    <p className="text-xs text-muted">
                      {(agent.provider_id && providerNames.get(agent.provider_id)) ?? "No provider"}
                      , {agent.tools.length} {agent.tools.length === 1 ? "tool" : "tools"}
                    </p>
                  </div>
                  <p className="hidden w-28 text-right text-xs text-muted lg:block">
                    Edited {formatRelative(agent.updated_at)}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        </Panel>
      ) : (
        <EmptyState
          title="No agents yet"
          action={
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Plus /> New agent
            </Button>
          }
        >
          Create an agent from a template or from scratch, then talk to it in Chat.
        </EmptyState>
      )}
      <NewAgentDialog open={creating} onOpenChange={setCreating} />
    </>
  );
}
