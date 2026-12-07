import type { Agent, AgentUpdate, Tool } from "@/lib/api/types";

export interface ToolDraft {
  enabled: boolean;
  requireApproval: boolean;
  configText: string;
}

export interface AgentDraft {
  name: string;
  avatar: string;
  description: string;
  instructions: string;
  personality: string;
  goalsText: string;
  providerId: string;
  model: string;
  temperature: string;
  maxOutputTokens: string;
  tools: Record<string, ToolDraft>;
  autoRecall: boolean;
  recallLimit: string;
  maxIterations: string;
  timeoutSeconds: string;
  maxToolCalls: string;
  maxTotalTokens: string;
  responseSchemaText: string;
}

const text = (value: number | null | undefined) =>
  value === null || value === undefined ? "" : String(value);

export function toDraft(agent: Agent, catalog: Tool[]): AgentDraft {
  const configured = new Map(agent.tools.map((t) => [t.name, t]));
  const tools: Record<string, ToolDraft> = {};
  for (const tool of catalog) {
    const entry = configured.get(tool.name);
    tools[tool.name] = {
      enabled: Boolean(entry),
      requireApproval: entry?.require_approval ?? tool.risk !== "read",
      configText:
        entry && Object.keys(entry.config ?? {}).length
          ? JSON.stringify(entry.config, null, 2)
          : "",
    };
  }
  return {
    name: agent.name,
    avatar: agent.avatar ?? "",
    description: agent.description ?? "",
    instructions: agent.instructions ?? "",
    personality: agent.personality ?? "",
    goalsText: (agent.goals ?? []).join("\n"),
    providerId: agent.provider_id ?? "",
    model: agent.model,
    temperature: text(agent.model_params?.temperature),
    maxOutputTokens: text(agent.model_params?.max_output_tokens),
    tools,
    autoRecall: agent.memory?.auto_recall ?? false,
    recallLimit: text(agent.memory?.recall_limit ?? 5),
    maxIterations: text(agent.limits?.max_iterations),
    timeoutSeconds: text(agent.limits?.timeout_seconds),
    maxToolCalls: text(agent.limits?.max_tool_calls ?? 25),
    maxTotalTokens: text(agent.limits?.max_total_tokens),
    responseSchemaText: agent.response_schema ? JSON.stringify(agent.response_schema, null, 2) : "",
  };
}

const num = (value: string) => (value.trim() === "" ? null : Number(value));

function parseJson(label: string, value: string): Record<string, unknown> | null {
  if (!value.trim()) return null;
  try {
    const parsed: unknown = JSON.parse(value);
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
      throw new Error("not an object");
    }
    return parsed as Record<string, unknown>;
  } catch {
    throw new Error(`${label} must be a JSON object`);
  }
}

/** Builds the PATCH body. Throws with a readable message when JSON fields are invalid. */
export function toUpdate(draft: AgentDraft): AgentUpdate {
  return {
    name: draft.name,
    avatar: draft.avatar,
    description: draft.description,
    instructions: draft.instructions,
    personality: draft.personality,
    goals: draft.goalsText
      .split("\n")
      .map((g) => g.trim())
      .filter(Boolean),
    provider_id: draft.providerId || null,
    model: draft.model,
    model_params: {
      temperature: num(draft.temperature),
      max_output_tokens: num(draft.maxOutputTokens),
    },
    tools: Object.entries(draft.tools)
      .filter(([, tool]) => tool.enabled)
      .map(([name, tool]) => ({
        name,
        require_approval: tool.requireApproval,
        config: parseJson(`Configuration for ${name}`, tool.configText) ?? {},
      })),
    memory: { auto_recall: draft.autoRecall, recall_limit: num(draft.recallLimit) ?? 5 },
    limits: {
      max_iterations: num(draft.maxIterations),
      timeout_seconds: num(draft.timeoutSeconds),
      max_tool_calls: num(draft.maxToolCalls) ?? 25,
      max_total_tokens: num(draft.maxTotalTokens),
    },
    response_schema: parseJson("Response schema", draft.responseSchemaText),
  };
}
