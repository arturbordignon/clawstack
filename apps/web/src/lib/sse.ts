import type { TraceEvent } from "./api/types";

export type StreamMessage =
  | { kind: "event"; event: TraceEvent }
  | { kind: "delta"; iteration: number; text: string }
  | { kind: "end" };

/** Follows an execution's SSE stream. Returns a function that closes it. */
export function followExecution(
  executionId: string,
  afterSeq: number,
  onMessage: (message: StreamMessage) => void,
  onError: () => void,
): () => void {
  const source = new EventSource(`/api/v1/executions/${executionId}/stream?after_seq=${afterSeq}`);
  const traceTypes = [
    "execution_queued",
    "execution_started",
    "memory_recall",
    "model_call",
    "model_retry",
    "tool_call",
    "tool_result",
    "tool_denied",
    "approval_requested",
    "approval_decided",
    "execution_paused",
    "citations",
    "execution_finished",
  ];
  for (const type of traceTypes) {
    source.addEventListener(type, (raw) => {
      onMessage({ kind: "event", event: JSON.parse((raw as MessageEvent).data) as TraceEvent });
    });
  }
  source.addEventListener("delta", (raw) => {
    const data = JSON.parse((raw as MessageEvent).data) as { iteration: number; text: string };
    onMessage({ kind: "delta", iteration: data.iteration, text: data.text });
  });
  source.addEventListener("end", () => {
    source.close();
    onMessage({ kind: "end" });
  });
  source.onerror = () => {
    // EventSource reconnects on its own while the stream is open; a closed source means
    // the server ended it or rejected the request.
    if (source.readyState === EventSource.CLOSED) {
      onError();
    }
  };
  return () => source.close();
}
