import { useState, type FormEvent, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/field";
import { ErrorNote } from "@/components/ui/page";
import { Switch } from "@/components/ui/switch";
import type { Agent, Tool } from "@/lib/api/types";
import { cn } from "@/lib/utils";

import { CollectionPicker } from "@/features/knowledge/CollectionPicker";

import { useAgentMutations } from "./api";
import { toDraft, toUpdate, type AgentDraft, type ToolDraft } from "./draft";
import { ModelPicker } from "./ModelPicker";

const EMPTY_TOOL: ToolDraft = { enabled: false, requireApproval: false, configText: "" };

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <section className="grid gap-6 border-b border-rule py-8 first:pt-2 last:border-0 lg:grid-cols-[16rem_1fr]">
      <div>
        <h2 className="font-semibold">{title}</h2>
        {description ? <p className="mt-1 text-sm text-muted">{description}</p> : null}
      </div>
      <div className="grid max-w-2xl gap-4">{children}</div>
    </section>
  );
}

export function AgentEditor({ agent, catalog }: { agent: Agent; catalog: Tool[] }) {
  const [draft, setDraft] = useState<AgentDraft>(() => toDraft(agent, catalog));
  const [formError, setFormError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const { update } = useAgentMutations();
  const set = <K extends keyof AgentDraft>(key: K, value: AgentDraft[K]) => {
    setSaved(false);
    setDraft((current) => ({ ...current, [key]: value }));
  };
  const setTool = (name: string, change: Partial<ToolDraft>) =>
    set("tools", { ...draft.tools, [name]: { ...(draft.tools[name] ?? EMPTY_TOOL), ...change } });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);
    let body;
    try {
      body = toUpdate(draft);
    } catch (error) {
      setFormError((error as Error).message);
      return;
    }
    update.mutate(
      { id: agent.id, body },
      {
        onSuccess: (savedAgent) => {
          setDraft(toDraft(savedAgent, catalog));
          setSaved(true);
        },
      },
    );
  };

  const input = (key: keyof AgentDraft) => ({
    value: draft[key] as string,
    onChange: (e: { target: { value: string } }) => set(key, e.target.value as never),
  });

  return (
    <form onSubmit={submit}>
      <Section title="Identity" description="How the agent is listed and how it introduces itself.">
        <div className="grid gap-4 sm:grid-cols-[1fr_7rem]">
          <Field label="Name">
            {(id) => <Input id={id} required maxLength={120} {...input("name")} />}
          </Field>
          <Field label="Avatar" hint="One or two characters.">
            {(id) => <Input id={id} maxLength={2} {...input("avatar")} />}
          </Field>
        </div>
        <Field label="Description">{(id) => <Input id={id} {...input("description")} />}</Field>
      </Section>

      <Section
        title="Behavior"
        description="Sent to the model as the system prompt, followed by a fixed notice that tool output is untrusted data."
      >
        <Field label="Instructions">
          {(id) => <Textarea id={id} rows={7} {...input("instructions")} />}
        </Field>
        <Field label="Personality" hint="Tone and style, for example: terse, cites sources.">
          {(id) => <Input id={id} {...input("personality")} />}
        </Field>
        <Field label="Goals" hint="One per line.">
          {(id) => <Textarea id={id} rows={3} {...input("goalsText")} />}
        </Field>
      </Section>

      <Section title="Model">
        <ModelPicker
          providerId={draft.providerId}
          model={draft.model}
          onChange={({ providerId, model }) => setDraft((d) => ({ ...d, providerId, model }))}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Temperature" hint="Empty uses the model default.">
            {(id) => (
              <Input id={id} type="number" min={0} max={2} step={0.1} {...input("temperature")} />
            )}
          </Field>
          <Field label="Max output tokens" hint="Per model call.">
            {(id) => <Input id={id} type="number" min={1} {...input("maxOutputTokens")} />}
          </Field>
        </div>
      </Section>

      <Section
        title="Tools"
        description="Only enabled tools are offered to the model, and the server rejects calls to any other tool. Calls to tools that need approval pause the run until you decide."
      >
        <ul className="grid gap-2">
          {catalog.map((tool) => {
            const state = draft.tools[tool.name] ?? EMPTY_TOOL;
            const configurable =
              Object.keys((tool.config_schema.properties as object | undefined) ?? {}).length > 0;
            return (
              <li
                key={tool.name}
                className={cn(
                  "rounded-control border px-4 py-3",
                  state.enabled ? "border-rule bg-surface" : "border-rule/60",
                )}
              >
                <div className="flex flex-wrap items-center gap-3">
                  <label className="flex min-w-0 flex-1 items-start gap-3">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={state.enabled}
                      onChange={(e) => setTool(tool.name, { enabled: e.target.checked })}
                    />
                    <span className="min-w-0">
                      <span className="flex items-center gap-2">
                        <span className="font-mono text-[13px] font-medium">{tool.name}</span>
                        <RiskTag risk={tool.risk} />
                      </span>
                      <span className="block text-sm text-muted">{tool.description}</span>
                    </span>
                  </label>
                  {state.enabled ? (
                    <label className="flex items-center gap-2 text-sm text-muted">
                      <Switch
                        checked={state.requireApproval}
                        label={`Require approval for ${tool.name}`}
                        onCheckedChange={(checked) =>
                          setTool(tool.name, { requireApproval: checked })
                        }
                      />
                      Needs approval
                    </label>
                  ) : null}
                </div>
                {state.enabled && tool.name === "knowledge_search" ? (
                  <CollectionPicker
                    configText={state.configText}
                    onChange={(configText) => setTool(tool.name, { configText })}
                  />
                ) : state.enabled && configurable ? (
                  <Field
                    label="Configuration (JSON)"
                    className="mt-3"
                    hint={
                      tool.name === "http_fetch"
                        ? 'Required: {"allowed_domains": ["example.com", "*.example.org"]}'
                        : undefined
                    }
                  >
                    {(id) => (
                      <Textarea
                        id={id}
                        rows={3}
                        className="font-mono text-xs"
                        value={state.configText}
                        onChange={(e) => setTool(tool.name, { configText: e.target.value })}
                      />
                    )}
                  </Field>
                ) : null}
              </li>
            );
          })}
        </ul>
      </Section>

      <Section
        title="Memory"
        description="Long-term memories belong to you. Agents only read memories shared with all your agents or saved by themselves."
      >
        <label className="flex items-center gap-3 text-sm">
          <Switch
            checked={draft.autoRecall}
            label="Recall memories automatically"
            onCheckedChange={(v) => set("autoRecall", v)}
          />
          Add matching memories to the context before each run
        </label>
        {draft.autoRecall ? (
          <Field label="Memories to recall" className="max-w-40">
            {(id) => <Input id={id} type="number" min={1} max={20} {...input("recallLimit")} />}
          </Field>
        ) : null}
      </Section>

      <Section
        title="Limits"
        description="Every run stops when it reaches one of these. Empty fields use the server defaults, and the server caps the maximums."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Model calls per run">
            {(id) => <Input id={id} type="number" min={1} {...input("maxIterations")} />}
          </Field>
          <Field label="Active time (seconds)">
            {(id) => <Input id={id} type="number" min={1} {...input("timeoutSeconds")} />}
          </Field>
          <Field label="Tool calls per run">
            {(id) => <Input id={id} type="number" min={0} {...input("maxToolCalls")} />}
          </Field>
          <Field label="Token budget per run" hint="Empty means no budget.">
            {(id) => <Input id={id} type="number" min={100} {...input("maxTotalTokens")} />}
          </Field>
        </div>
      </Section>

      <Section
        title="Structured output"
        description="Optional JSON Schema for the final answer. The run fails if the answer is not valid JSON."
      >
        <Field label="Response schema">
          {(id) => (
            <Textarea
              id={id}
              rows={4}
              className="font-mono text-xs"
              placeholder='{"type": "object", "properties": {}}'
              {...input("responseSchemaText")}
            />
          )}
        </Field>
      </Section>

      <div className="sticky bottom-0 -mx-10 flex items-center justify-end gap-3 border-t border-rule bg-paper/95 px-10 py-3 backdrop-blur max-md:-mx-5 max-md:px-5">
        {formError ? (
          <p className="text-sm text-bad" role="alert">
            {formError}
          </p>
        ) : null}
        <ErrorNote error={update.error} />
        {saved && !update.isPending ? (
          <p className="text-sm text-ok" role="status">
            Saved
          </p>
        ) : null}
        <Button type="submit" variant="primary" disabled={update.isPending}>
          {update.isPending ? "Saving" : "Save changes"}
        </Button>
      </div>
    </form>
  );
}

function RiskTag({ risk }: { risk: Tool["risk"] }) {
  const label = { read: "reads data", write: "changes data", network: "contacts the internet" }[
    risk
  ];
  return (
    <span className={cn("text-xs", risk === "read" ? "text-muted" : "text-run")}>{label}</span>
  );
}
