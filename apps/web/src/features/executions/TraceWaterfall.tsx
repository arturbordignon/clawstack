import { ChevronRight } from "lucide-react";
import { useState } from "react";

import { useNow } from "@/hooks/useNow";

import { Code } from "@/components/ui/page";
import { formatDuration } from "@/lib/format";
import type { TraceEvent } from "@/lib/api/types";
import { cn } from "@/lib/utils";

import { buildTimeline, type RowKind, type TimelineRow } from "./timeline";

const BAR: Record<RowKind, string> = {
  wait: "bg-idle/35",
  model: "bg-signal",
  tool: "bg-ok",
  "tool-error": "bg-bad",
  gate: "bg-[repeating-linear-gradient(135deg,var(--color-gate)_0_4px,transparent_4px_8px)] ring-1 ring-gate ring-inset",
  marker: "bg-ink",
};

const TICKS = [0, 0.25, 0.5, 0.75, 1];

export function TraceWaterfall({ events, live }: { events: TraceEvent[]; live: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const now = useNow(live);
  const timeline = buildTimeline(events, now);

  if (timeline.rows.length === 0) {
    return <p className="py-6 text-sm text-muted">No trace events yet.</p>;
  }

  return (
    <div role="table" aria-label="Execution trace" className="text-sm">
      <div
        role="row"
        className="grid grid-cols-[minmax(10rem,15rem)_1fr_5.5rem] items-end gap-4 border-b border-rule pb-2 text-xs text-faint"
      >
        <span role="columnheader">Step</span>
        <div role="columnheader" className="relative h-4" aria-label="Time">
          {TICKS.map((tick) => (
            <span
              key={tick}
              className="absolute -translate-x-1/2 whitespace-nowrap tabular-nums first:translate-x-0 last:-translate-x-full"
              style={{ left: `${tick * 100}%` }}
            >
              {formatDuration(Math.round(timeline.span * tick))}
            </span>
          ))}
        </div>
        <span role="columnheader" className="text-right">
          Duration
        </span>
      </div>
      {timeline.rows.map((row) => (
        <WaterfallRow
          key={row.key}
          row={row}
          origin={timeline.origin}
          span={timeline.span}
          expanded={open === row.key}
          onToggle={() => setOpen(open === row.key ? null : row.key)}
          open={live && row.end >= now}
        />
      ))}
    </div>
  );
}

function WaterfallRow({
  row,
  origin,
  span,
  expanded,
  onToggle,
  open,
}: {
  row: TimelineRow;
  origin: number;
  span: number;
  expanded: boolean;
  onToggle: () => void;
  open: boolean;
}) {
  const left = ((row.start - origin) / span) * 100;
  const width = Math.max(((row.end - row.start) / span) * 100, 0.6);
  const duration = row.end - row.start;
  return (
    <div role="row" className="border-b border-rule/70 last:border-b-0">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        className="grid w-full grid-cols-[minmax(10rem,15rem)_1fr_5.5rem] items-center gap-4 py-2.5 text-left hover:bg-sunken/60"
      >
        <span role="cell" className="flex min-w-0 items-center gap-1.5">
          <ChevronRight
            className={cn(
              "size-3.5 shrink-0 text-faint transition-transform",
              expanded && "rotate-90",
            )}
            aria-hidden
          />
          <span className="min-w-0">
            <span
              className={cn(
                "block truncate font-medium",
                row.kind === "tool" || row.kind === "tool-error" ? "font-mono text-[13px]" : "",
              )}
            >
              {row.label}
            </span>
            {row.sublabel ? (
              <span className="block truncate text-xs text-muted">{row.sublabel}</span>
            ) : null}
          </span>
        </span>
        <span role="cell" className="relative h-5">
          <span className="absolute inset-y-[9px] right-0 left-0 bg-rule/60" aria-hidden />
          {row.kind === "marker" ? (
            <span
              className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rotate-45 bg-ink"
              style={{ left: `${left}%` }}
              aria-hidden
            />
          ) : (
            <span
              className={cn(
                "absolute top-0.5 h-4 rounded-[3px]",
                BAR[row.kind],
                open && "animate-pulse",
              )}
              style={{ left: `${Math.min(left, 99.4)}%`, width: `${Math.min(width, 100 - left)}%` }}
              aria-hidden
            />
          )}
        </span>
        <span role="cell" className="text-right text-xs text-muted tabular-nums">
          {row.kind === "marker" ? "" : formatDuration(duration)}
        </span>
      </button>
      {expanded ? (
        <div className="grid gap-3 pb-4 pl-6">
          {row.events.map((event) => (
            <EventDetail key={event.seq} event={event} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

function EventDetail({ event }: { event: TraceEvent }) {
  const data = event.payload as Record<string, unknown>;
  const at = new Date(event.created_at).toLocaleTimeString(undefined, { hour12: false });
  const heading = (
    <p className="text-xs text-muted">
      <span className="font-mono">{event.type}</span> at {at}
    </p>
  );
  if (event.type === "model_call") {
    return (
      <div className="grid gap-1.5">
        {heading}
        <p className="text-xs text-muted tabular-nums">
          {String(data.input_tokens)} input tokens, {String(data.output_tokens)} output tokens,
          finish reason {String(data.finish_reason)}
        </p>
        {data.text ? <Code value={String(data.text)} /> : null}
      </div>
    );
  }
  if (event.type === "tool_result" && typeof data.content === "string") {
    return (
      <div className="grid gap-1.5">
        {heading}
        <Code value={prettyJson(data.content)} />
        {data.truncated ? <p className="text-xs text-muted">Preview truncated.</p> : null}
      </div>
    );
  }
  return (
    <div className="grid gap-1.5">
      {heading}
      <Code value={data} />
    </div>
  );
}

function prettyJson(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}
