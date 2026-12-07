import { Link } from "react-router";

import { useCollections } from "./api";

/** Edits a knowledge_search configuration ({"collection_ids": [...]}) as checkboxes. */
export function CollectionPicker({
  configText,
  onChange,
}: {
  configText: string;
  onChange: (configText: string) => void;
}) {
  const collections = useCollections();
  let selected: string[] = [];
  try {
    selected =
      (JSON.parse(configText || "{}") as { collection_ids?: string[] }).collection_ids ?? [];
  } catch {
    selected = [];
  }
  const toggle = (id: string, on: boolean) => {
    const next = on ? [...selected, id] : selected.filter((s) => s !== id);
    onChange(JSON.stringify({ collection_ids: next }));
  };
  if (collections.isPending) return null;
  if (!collections.data?.length) {
    return (
      <p className="mt-3 text-sm text-muted">
        You have no collections yet.{" "}
        <Link to="/knowledge" className="text-signal hover:underline">
          Create one in Knowledge
        </Link>
        .
      </p>
    );
  }
  return (
    <fieldset className="mt-3 grid gap-1.5">
      <legend className="mb-1 text-sm font-medium">Collections this agent may search</legend>
      {collections.data.map((c) => (
        <label key={c.id} className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={selected.includes(c.id)}
            onChange={(e) => toggle(c.id, e.target.checked)}
          />
          {c.name}
          <span className="text-xs text-muted">{c.document_count} documents</span>
        </label>
      ))}
    </fieldset>
  );
}
