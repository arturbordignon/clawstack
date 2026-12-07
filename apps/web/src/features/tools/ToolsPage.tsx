import { ErrorNote, Code, Loading, PageHeader, Panel } from "@/components/ui/page";
import { useTools } from "@/features/agents/api";
import { cn } from "@/lib/utils";

const RISK = {
  read: { label: "Reads data", tone: "text-muted" },
  write: { label: "Changes data", tone: "text-run" },
  network: { label: "Contacts the internet", tone: "text-run" },
} as const;

export function ToolsPage() {
  const tools = useTools();
  return (
    <>
      <PageHeader
        title="Tools"
        description="Built-in tools agents can use. Enable them per agent in the agent's configuration; the server enforces those permissions regardless of what the model asks for."
      />
      <ErrorNote error={tools.error} />
      {tools.isPending ? <Loading /> : null}
      <div className="grid gap-4">
        {tools.data?.map((tool) => (
          <Panel key={tool.name} className="px-5 py-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="font-mono text-[15px] font-medium">{tool.name}</h2>
              <p className="text-xs text-muted">
                <span className={cn("font-medium", RISK[tool.risk].tone)}>
                  {RISK[tool.risk].label}
                </span>
                , times out after {tool.timeout_seconds} s
              </p>
            </div>
            <p className="mt-1 max-w-prose text-sm text-muted">{tool.description}</p>
            <details className="mt-3">
              <summary className="cursor-pointer text-sm text-muted hover:text-ink">
                Schemas
              </summary>
              <div className="mt-3 grid gap-3 lg:grid-cols-3">
                <div>
                  <p className="mb-1.5 text-xs text-muted">Input</p>
                  <Code value={tool.input_schema} />
                </div>
                <div>
                  <p className="mb-1.5 text-xs text-muted">Output</p>
                  <Code value={tool.output_schema} />
                </div>
                <div>
                  <p className="mb-1.5 text-xs text-muted">Per-agent configuration</p>
                  <Code value={tool.config_schema} />
                </div>
              </div>
            </details>
          </Panel>
        ))}
      </div>
    </>
  );
}
