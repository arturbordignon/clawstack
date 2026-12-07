import { describe, expect, it } from "vitest";

import type { TraceEvent } from "@/lib/api/types";

import { buildTimeline } from "./timeline";

let seq = 0;
function event(type: string, ms: number, payload: Record<string, unknown> = {}): TraceEvent {
  seq += 1;
  return { seq, type, payload, created_at: new Date(1_700_000_000_000 + ms).toISOString() };
}

describe("buildTimeline", () => {
  it("lays out a tool round trip on one axis", () => {
    const timeline = buildTimeline([
      event("execution_queued", 0),
      event("execution_started", 100),
      event("model_call", 600, { iteration: 1, duration_ms: 400, tool_calls: ["calculator"] }),
      event("tool_call", 610, { tool_call_id: "c1", tool: "calculator" }),
      event("tool_result", 650, { tool_call_id: "c1", tool: "calculator", ok: true }),
      event("model_call", 900, { iteration: 2, duration_ms: 200, tool_calls: [] }),
      event("execution_finished", 910, { status: "succeeded" }),
    ]);
    expect(timeline.rows.map((r) => [r.kind, r.label])).toEqual([
      ["wait", "Waiting for a worker"],
      ["model", "Model call 1"],
      ["tool", "calculator"],
      ["model", "Model call 2"],
      ["marker", "Finished"],
    ]);
    const model = timeline.rows[1]!;
    expect(model.end - model.start).toBe(400);
    expect(model.sublabel).toBe("requested calculator");
    expect(timeline.span).toBe(910);
  });

  it("marks failed tools and closes approval gates", () => {
    const timeline = buildTimeline([
      event("approval_requested", 0, { tool_call_id: "a", tool: "file_write" }),
      event("approval_decided", 5000, { tool_call_id: "a", approved: false }),
      event("tool_result", 5010, {
        tool_call_id: "a",
        tool: "file_write",
        ok: false,
        rejected: true,
      }),
    ]);
    expect(timeline.rows[0]).toMatchObject({ kind: "gate", sublabel: "rejected" });
    expect(timeline.rows[0]!.end - timeline.rows[0]!.start).toBe(5000);
    expect(timeline.rows[1]).toMatchObject({ kind: "tool-error", sublabel: "rejected by user" });
  });

  it("extends open spans to now while running", () => {
    const now = 1_700_000_000_000 + 3000;
    const timeline = buildTimeline(
      [event("tool_call", 1000, { tool_call_id: "x", tool: "sleep" })],
      now,
    );
    expect(timeline.rows[0]!.end).toBe(now);
  });
});
