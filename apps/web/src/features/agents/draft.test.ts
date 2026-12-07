import { describe, expect, it } from "vitest";

import type { Agent, Tool } from "@/lib/api/types";

import { toDraft, toUpdate } from "./draft";

const catalog = [
  { name: "calculator", risk: "read" },
  { name: "http_fetch", risk: "network" },
] as Tool[];

const agent = {
  id: "a",
  name: "Helper",
  provider_id: "p",
  model: "m",
  status: "active",
  goals: ["one", "two"],
  tools: [{ name: "http_fetch", require_approval: false, config: { allowed_domains: ["x.org"] } }],
  model_params: { temperature: 0.2 },
  memory: { auto_recall: true, recall_limit: 3 },
  limits: { max_iterations: 4, max_tool_calls: 10 },
  response_schema: null,
} as unknown as Agent;

describe("agent draft", () => {
  it("round-trips an agent", () => {
    const draft = toDraft(agent, catalog);
    expect(draft.tools.calculator).toEqual({
      enabled: false,
      requireApproval: false,
      configText: "",
    });
    expect(draft.tools.http_fetch?.enabled).toBe(true);
    const update = toUpdate(draft);
    expect(update.goals).toEqual(["one", "two"]);
    expect(update.tools).toEqual([
      { name: "http_fetch", require_approval: false, config: { allowed_domains: ["x.org"] } },
    ]);
    expect(update.limits).toEqual({
      max_iterations: 4,
      timeout_seconds: null,
      max_tool_calls: 10,
      max_total_tokens: null,
    });
    expect(update.model_params).toEqual({ temperature: 0.2, max_output_tokens: null });
  });

  it("defaults risky tools to require approval when first enabled", () => {
    expect(
      toDraft(agent, [{ name: "file_write", risk: "write" } as Tool]).tools.file_write
        ?.requireApproval,
    ).toBe(true);
  });

  it("rejects invalid JSON with a readable message", () => {
    const draft = toDraft(agent, catalog);
    draft.responseSchemaText = "[1, 2]";
    expect(() => toUpdate(draft)).toThrow("Response schema must be a JSON object");
  });
});
