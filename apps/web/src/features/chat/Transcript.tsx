import { Link } from "react-router";

import type { Message } from "@/lib/api/types";
import { cn } from "@/lib/utils";

interface ToolCall {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
}

function summarize(args: Record<string, unknown>): string {
  const text = Object.entries(args)
    .map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(", ");
  return text.length > 140 ? `${text.slice(0, 140)}...` : text;
}

export function Transcript({ messages }: { messages: Message[] }) {
  const results = new Map(
    messages.filter((m) => m.role === "tool").map((m) => [m.tool_call_id, m]),
  );
  return (
    <ol className="grid gap-6">
      {messages
        .filter((m) => m.role !== "tool")
        .map((message) => (
          <li key={message.id}>
            {message.role === "user" ? (
              <div className="ml-auto w-fit max-w-[85%] rounded-panel bg-signal-soft px-4 py-2.5 text-sm whitespace-pre-wrap">
                {message.content}
              </div>
            ) : (
              <div className="grid max-w-[85%] gap-2">
                {(message.tool_calls as unknown as ToolCall[]).map((call) => {
                  const result = results.get(call.id);
                  return (
                    <div
                      key={call.id}
                      className="rounded-control border border-rule bg-surface px-3 py-2 text-xs"
                    >
                      <p className="font-mono">
                        <span className="font-medium">{call.name}</span>
                        <span className="text-muted">({summarize(call.arguments)})</span>
                      </p>
                      {result ? (
                        <p
                          className={cn(
                            "mt-1 line-clamp-3 font-mono",
                            result.is_error ? "text-bad" : "text-muted",
                          )}
                        >
                          {result.content}
                        </p>
                      ) : (
                        <p className="mt-1 text-gate">Waiting for a result</p>
                      )}
                    </div>
                  );
                })}
                {message.content ? (
                  <div className="text-sm leading-relaxed whitespace-pre-wrap">
                    {message.content}
                  </div>
                ) : null}
                {message.execution_id && !message.tool_calls.length ? (
                  <Link
                    to={`/executions/${message.execution_id}`}
                    className="w-fit text-xs text-faint hover:text-signal"
                  >
                    View trace
                  </Link>
                ) : null}
              </div>
            )}
          </li>
        ))}
    </ol>
  );
}
