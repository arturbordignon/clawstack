import { Link } from "react-router";

import { usePendingApprovals } from "@/app/AppShell";
import { useCurrentUser } from "@/app/auth";
import { buttonVariants } from "@/components/ui/button";
import { ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { ACTIVE_STATUSES } from "@/components/ui/status";
import { useAgents } from "@/features/agents/api";
import { ApprovalCard } from "@/features/approvals/ApprovalCard";
import { ExecutionTable } from "@/features/executions/ExecutionsPage";
import { useExecutions } from "@/features/executions/api";
import { useProviders } from "@/features/providers/api";
import { cn } from "@/lib/utils";

export function OverviewPage() {
  const user = useCurrentUser();
  const providers = useProviders();
  const agents = useAgents();
  const executions = useExecutions({ limit: 10 });
  const approvals = usePendingApprovals();
  const names = new Map(agents.data?.map((a) => [a.id, a.name]));

  if (providers.isPending || agents.isPending || executions.isPending) return <Loading />;

  const enabledProviders = providers.data?.filter((p) => p.enabled) ?? [];
  const steps = [
    {
      done: enabledProviders.length > 0,
      title: "Connect a model provider",
      body:
        user.role === "admin"
          ? "Add Ollama for local models, or an OpenAI-compatible or Anthropic endpoint."
          : "Ask an administrator to add a provider.",
      action: user.role === "admin" ? { to: "/settings", label: "Add provider" } : undefined,
    },
    {
      done: (agents.data?.length ?? 0) > 0,
      title: "Create an agent",
      body: "Start from a template with tools already chosen, or from scratch.",
      action: { to: "/agents", label: "Create agent" },
    },
    {
      done: (executions.data?.length ?? 0) > 0,
      title: "Run it",
      body: "Talk to the agent in Chat, or start runs through the API and Python SDK.",
      action: { to: "/chat", label: "Open chat" },
    },
  ];
  const settingUp = steps.some((s) => !s.done);
  const running = executions.data?.filter((e) => ACTIVE_STATUSES.includes(e.status)).length ?? 0;

  return (
    <>
      <PageHeader
        title={`Hello, ${user.display_name}`}
        description={
          running
            ? `${running} ${running === 1 ? "run is" : "runs are"} in progress.`
            : "No runs in progress."
        }
      />
      <ErrorNote error={providers.error ?? agents.error ?? executions.error} className="mb-6" />

      {settingUp ? (
        <Panel className="mb-10 px-6 py-5">
          <h2 className="mb-4 font-semibold">Get started</h2>
          <ol className="grid gap-4 md:grid-cols-3">
            {steps.map((step, index) => (
              <li
                key={step.title}
                className={cn("border-l-2 pl-4", step.done ? "border-ok" : "border-rule")}
              >
                <p className="text-xs text-muted">
                  Step {index + 1}
                  {step.done ? ", done" : ""}
                </p>
                <p className="font-medium">{step.title}</p>
                <p className="mt-1 text-sm text-muted">{step.body}</p>
                {!step.done && step.action ? (
                  <Link to={step.action.to} className={cn(buttonVariants({ size: "sm" }), "mt-3")}>
                    {step.action.label}
                  </Link>
                ) : null}
              </li>
            ))}
          </ol>
        </Panel>
      ) : null}

      {approvals.data?.length ? (
        <section className="mb-10">
          <h2 className="mb-4 font-semibold">Waiting for your approval</h2>
          <div className="grid gap-4">
            {approvals.data.slice(0, 3).map((a) => (
              <ApprovalCard key={a.id} approval={a} showExecutionLink />
            ))}
          </div>
          {approvals.data.length > 3 ? (
            <Link to="/approvals" className="mt-3 inline-block text-sm text-signal hover:underline">
              See all {approvals.data.length} requests
            </Link>
          ) : null}
        </section>
      ) : null}

      {executions.data?.length ? (
        <section className="mb-10">
          <div className="mb-4 flex items-baseline justify-between">
            <h2 className="font-semibold">Recent runs</h2>
            <Link to="/executions" className="text-sm text-signal hover:underline">
              All executions
            </Link>
          </div>
          <ExecutionTable executions={executions.data} agentNames={names} />
        </section>
      ) : null}

      {providers.data?.some((p) => p.enabled && p.last_check_ok === false) ? (
        <section>
          <h2 className="mb-3 font-semibold">Provider problems</h2>
          <ul className="grid gap-2 text-sm">
            {providers.data
              .filter((p) => p.enabled && p.last_check_ok === false)
              .map((p) => (
                <li key={p.id} className="text-bad">
                  {p.name}: {p.last_error}
                </li>
              ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
