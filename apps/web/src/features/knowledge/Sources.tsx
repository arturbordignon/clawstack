import { AlertTriangle } from "lucide-react";

import { cn } from "@/lib/utils";

import { locationLabel } from "./CollectionPage";

interface Source {
  ref: string;
  document: string | null;
  location: Record<string, unknown>;
  text: string;
}

export interface Citations {
  sources: Source[];
  unverified: string[];
  retrieved: number;
}

export function asCitations(value: unknown): Citations | null {
  if (!value || typeof value !== "object") return null;
  const v = value as Partial<Citations>;
  return { sources: v.sources ?? [], unverified: v.unverified ?? [], retrieved: v.retrieved ?? 0 };
}

/** Sources cited in an answer, checked by the server against what retrieval returned. */
export function Sources({ citations, className }: { citations: Citations; className?: string }) {
  if (!citations.sources.length && !citations.unverified.length) {
    return citations.retrieved ? (
      <p className={cn("text-xs text-muted", className)}>
        The answer cites none of the {citations.retrieved} retrieved passages.
      </p>
    ) : null;
  }
  return (
    <div className={cn("grid gap-2", className)}>
      {citations.sources.length ? (
        <ol className="grid gap-1.5 text-xs">
          {citations.sources.map((source) => (
            <li key={source.ref}>
              <details className="rounded-control border border-rule bg-surface px-3 py-2">
                <summary className="cursor-pointer">
                  <span className="font-mono text-muted">[{source.ref}]</span>{" "}
                  <span className="font-medium">{source.document ?? "Document"}</span>
                  <span className="text-muted">{locationLabel(source.location)}</span>
                </summary>
                <p className="mt-2 whitespace-pre-wrap text-muted">{source.text}</p>
              </details>
            </li>
          ))}
        </ol>
      ) : null}
      {citations.unverified.length ? (
        <p className="flex items-start gap-1.5 text-xs text-bad" role="alert">
          <AlertTriangle className="mt-px size-3.5 shrink-0" aria-hidden />
          These citations match no passage retrieved in this conversation:{" "}
          {citations.unverified.map((ref) => `[${ref}]`).join(", ")}
        </p>
      ) : null}
    </div>
  );
}
