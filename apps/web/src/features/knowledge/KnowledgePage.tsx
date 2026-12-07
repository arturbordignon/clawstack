import { Plus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/field";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { useModels, useProviders } from "@/features/providers/api";
import { formatRelative } from "@/lib/format";
import type { ChunkingStrategy } from "@/lib/api/types";

import { useCollections, useKnowledgeMutations } from "./api";

export const STRATEGIES: { value: ChunkingStrategy; label: string; help: string }[] = [
  {
    value: "recursive",
    label: "Paragraphs",
    help: "Split at paragraphs, then lines and sentences. A good default.",
  },
  {
    value: "markdown",
    label: "Headings",
    help: "Split at Markdown and DOCX headings first and record the section.",
  },
  { value: "fixed", label: "Fixed size", help: "Equal windows broken at whitespace." },
];

export function KnowledgePage() {
  const collections = useCollections();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title="Knowledge"
        description="Collections of documents your agents can search. Give an agent the knowledge_search tool and pick the collections it may use; answers cite the passages they rely on."
        actions={
          <Button variant="primary" onClick={() => setCreating(true)}>
            <Plus /> New collection
          </Button>
        }
      />
      <ErrorNote error={collections.error} />
      {collections.isPending ? (
        <Loading />
      ) : collections.data?.length ? (
        <Panel>
          <ul>
            {collections.data.map((c) => (
              <li key={c.id} className="border-b border-rule/70 last:border-0">
                <Link
                  to={`/knowledge/${c.id}`}
                  className="flex items-center gap-4 px-5 py-4 hover:bg-sunken/50"
                >
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{c.name}</p>
                    <p className="truncate text-sm text-muted">
                      {c.description || "No description"}
                    </p>
                  </div>
                  <div className="hidden text-right text-sm sm:block">
                    <p className="tabular-nums">
                      {c.document_count} {c.document_count === 1 ? "document" : "documents"},{" "}
                      {c.chunk_count} chunks
                    </p>
                    <p className="font-mono text-xs text-muted">{c.embedding_model}</p>
                  </div>
                  <p className="hidden w-28 text-right text-xs text-muted lg:block">
                    Edited {formatRelative(c.updated_at)}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        </Panel>
      ) : (
        <EmptyState
          title="No collections yet"
          action={
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Plus /> New collection
            </Button>
          }
        >
          A collection needs an embedding model: for example nomic-embed-text on Ollama, or an
          OpenAI-compatible embeddings endpoint.
        </EmptyState>
      )}
      <NewCollectionDialog open={creating} onOpenChange={setCreating} />
    </>
  );
}

function NewCollectionDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const providers = useProviders();
  const { create } = useKnowledgeMutations();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [providerId, setProviderId] = useState("");
  const [model, setModel] = useState("");
  const [strategy, setStrategy] = useState<ChunkingStrategy>("recursive");
  const models = useModels(providerId || null);
  const eligible = providers.data?.filter((p) => p.enabled && p.kind !== "anthropic") ?? [];

  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate(
      {
        name,
        description,
        embedding_provider_id: providerId,
        embedding_model: model,
        chunking: { strategy, chunk_size: 1000, chunk_overlap: 150 },
      },
      {
        onSuccess: (collection) => {
          onOpenChange(false);
          void navigate(`/knowledge/${collection.id}`);
        },
      },
    );
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New collection"
      description="Documents in a collection are embedded with one model. Changing the model later re-embeds every document."
    >
      <form onSubmit={submit} className="grid gap-4">
        <Field label="Name">
          {(id) => (
            <Input
              id={id}
              required
              maxLength={120}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <Field label="Description">
          {(id) => (
            <Input id={id} value={description} onChange={(e) => setDescription(e.target.value)} />
          )}
        </Field>
        <Field
          label="Embedding provider"
          hint={eligible.length ? undefined : "Add an Ollama or OpenAI-compatible provider first."}
        >
          {(id) => (
            <Select
              id={id}
              required
              value={providerId}
              onChange={(e) => {
                setProviderId(e.target.value);
                setModel("");
              }}
            >
              <option value="" disabled>
                Choose a provider
              </option>
              {eligible.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field
          label="Embedding model"
          hint={
            models.error
              ? "Could not list models; type the model name."
              : "Use an embedding model such as nomic-embed-text, not a chat model."
          }
        >
          {(id) => (
            <Input
              id={id}
              required
              list="embedding-models"
              value={model}
              disabled={!providerId}
              placeholder="nomic-embed-text"
              onChange={(e) => setModel(e.target.value)}
            />
          )}
        </Field>
        <datalist id="embedding-models">
          {models.data?.map((m) => (
            <option key={m.id} value={m.id} />
          ))}
        </datalist>
        <Field label="Chunking" hint={STRATEGIES.find((s) => s.value === strategy)?.help}>
          {(id) => (
            <Select
              id={id}
              value={strategy}
              onChange={(e) => setStrategy(e.target.value as ChunkingStrategy)}
            >
              {STRATEGIES.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <ErrorNote error={create.error} />
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={create.isPending}>
            Create collection
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
