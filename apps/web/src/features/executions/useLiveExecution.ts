import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { ACTIVE_STATUSES } from "@/components/ui/status";
import type { ExecutionStatus, TraceEvent } from "@/lib/api/types";
import { followExecution } from "@/lib/sse";

interface Streamed {
  executionId: string;
  iteration: number;
  text: string;
}

/**
 * Keeps the cached trace of an active execution current over SSE and collects
 * the text streamed for the current model call.
 */
export function useLiveExecution(
  executionId: string | undefined,
  status: ExecutionStatus | undefined,
  events: TraceEvent[] | undefined,
): { streamingText: string; streamingIteration: number; live: boolean } {
  const queryClient = useQueryClient();
  const [streamed, setStreamed] = useState<Streamed | null>(null);
  const [endedFor, setEndedFor] = useState<string | null>(null);
  const lastSeq = useRef(0);
  const active =
    status !== undefined && ACTIVE_STATUSES.includes(status) && status !== "awaiting_approval";

  useEffect(() => {
    lastSeq.current = events?.at(-1)?.seq ?? 0;
  });

  useEffect(() => {
    if (!executionId || !active) return;
    const close = followExecution(
      executionId,
      lastSeq.current,
      (message) => {
        if (message.kind === "delta") {
          setStreamed((current) =>
            current?.executionId === executionId && current.iteration === message.iteration
              ? { ...current, text: current.text + message.text }
              : { executionId, iteration: message.iteration, text: message.text },
          );
          return;
        }
        if (message.kind === "event") {
          queryClient.setQueryData<TraceEvent[]>(
            ["executions", executionId, "events"],
            (current) =>
              current?.some((e) => e.seq === message.event.seq)
                ? current
                : [...(current ?? []), message.event],
          );
          if (message.event.type === "model_call") setStreamed(null);
          return;
        }
        setEndedFor(executionId);
        setStreamed(null);
        void queryClient.invalidateQueries({ queryKey: ["executions"] });
        void queryClient.invalidateQueries({ queryKey: ["approvals"] });
        void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      },
      () => {
        setEndedFor(executionId);
        void queryClient.invalidateQueries({ queryKey: ["executions", executionId] });
      },
    );
    return close;
  }, [executionId, active, queryClient]);

  return {
    streamingText: streamed && streamed.executionId === executionId ? streamed.text : "",
    streamingIteration: streamed && streamed.executionId === executionId ? streamed.iteration : 0,
    live: active && endedFor !== executionId,
  };
}
