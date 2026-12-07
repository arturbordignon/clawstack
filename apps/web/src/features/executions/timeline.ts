import type { TraceEvent } from "@/lib/api/types";

export type RowKind = "wait" | "model" | "tool" | "tool-error" | "gate" | "marker";

export interface TimelineRow {
  key: string;
  kind: RowKind;
  label: string;
  sublabel?: string;
  start: number;
  end: number;
  events: TraceEvent[];
}

export interface Timeline {
  rows: TimelineRow[];
  origin: number;
  span: number;
}

const time = (event: TraceEvent) => new Date(event.created_at).getTime();
const payload = (event: TraceEvent) => event.payload as Record<string, unknown>;

/**
 * Turns an execution's trace into rows on a shared time axis. Spans that are still
 * open (a running tool, a pending approval) extend to ``now``.
 */
export function buildTimeline(events: TraceEvent[], now: number = Date.now()): Timeline {
  const rows: TimelineRow[] = [];
  const openTools = new Map<string, TimelineRow>();
  const openGates = new Map<string, TimelineRow>();
  let queued: TraceEvent | undefined;
  let finished = false;

  for (const event of events) {
    const at = time(event);
    const data = payload(event);
    switch (event.type) {
      case "execution_queued":
        queued = event;
        break;
      case "execution_started":
        if (queued) {
          rows.push({
            key: `wait-${event.seq}`,
            kind: "wait",
            label: "Waiting for a worker",
            start: time(queued),
            end: at,
            events: [queued, event],
          });
          queued = undefined;
        }
        break;
      case "model_call": {
        const duration = Number(data.duration_ms ?? 0);
        const tools = (data.tool_calls as string[] | undefined) ?? [];
        rows.push({
          key: `model-${event.seq}`,
          kind: "model",
          label: `Model call ${String(data.iteration ?? "")}`.trim(),
          sublabel: tools.length ? `requested ${tools.join(", ")}` : "answered",
          start: at - duration,
          end: at,
          events: [event],
        });
        break;
      }
      case "tool_call": {
        const row: TimelineRow = {
          key: `tool-${event.seq}`,
          kind: "tool",
          label: String(data.tool),
          start: at,
          end: now,
          events: [event],
        };
        openTools.set(String(data.tool_call_id), row);
        rows.push(row);
        break;
      }
      case "tool_result": {
        const row = openTools.get(String(data.tool_call_id));
        if (row) {
          row.end = at;
          row.kind = data.ok ? "tool" : "tool-error";
          row.events.push(event);
          openTools.delete(String(data.tool_call_id));
        } else {
          rows.push({
            key: `tool-${event.seq}`,
            kind: data.ok ? "tool" : "tool-error",
            label: String(data.tool),
            sublabel: data.rejected ? "rejected by user" : undefined,
            start: at,
            end: at,
            events: [event],
          });
        }
        break;
      }
      case "approval_requested": {
        const row: TimelineRow = {
          key: `gate-${event.seq}`,
          kind: "gate",
          label: `Approval for ${String(data.tool)}`,
          sublabel: "waiting",
          start: at,
          end: now,
          events: [event],
        };
        openGates.set(String(data.tool_call_id), row);
        rows.push(row);
        break;
      }
      case "approval_decided": {
        const row = openGates.get(String(data.tool_call_id));
        if (row) {
          row.end = at;
          row.sublabel = data.approved ? "approved" : "rejected";
          row.events.push(event);
          openGates.delete(String(data.tool_call_id));
        }
        break;
      }
      case "tool_denied":
        rows.push(marker(event, `Denied ${String(data.tool)}`, String(data.reason ?? "")));
        break;
      case "model_retry":
        rows.push(marker(event, `Retry ${String(data.attempt)}`, String(data.error ?? "")));
        break;
      case "memory_recall":
        rows.push(marker(event, "Memory recall", `${String(data.count)} found`));
        break;
      case "citations": {
        const verified = (data.sources as unknown[] | undefined)?.length ?? 0;
        const unverified = (data.unverified as unknown[] | undefined)?.length ?? 0;
        rows.push(
          marker(
            event,
            "Citations",
            `${verified} verified${unverified ? `, ${unverified} unverified` : ""}`,
          ),
        );
        break;
      }
      case "execution_finished":
        finished = true;
        rows.push(marker(event, "Finished", String(data.status)));
        break;
      default:
        break;
    }
  }

  if (finished) {
    const lastEvent = events.at(-1);
    const last = lastEvent ? time(lastEvent) : now;
    for (const row of [...openTools.values(), ...openGates.values()]) row.end = last;
  }
  const origin = rows.length ? Math.min(...rows.map((r) => r.start)) : now;
  const end = rows.length ? Math.max(...rows.map((r) => r.end)) : now;
  return { rows, origin, span: Math.max(end - origin, 1) };
}

function marker(event: TraceEvent, label: string, sublabel: string): TimelineRow {
  const at = time(event);
  return {
    key: `marker-${event.seq}`,
    kind: "marker",
    label,
    sublabel,
    start: at,
    end: at,
    events: [event],
  };
}
