import { Link2, RotateCcw, Trash, Upload } from "lucide-react";
import { useRef, useState, type DragEvent, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { Code, EmptyState, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { post } from "@/lib/api/client";
import { formatRelative } from "@/lib/format";
import type {
  ChunkingStrategy,
  Collection,
  EvalReport,
  KnowledgeDocument,
  RetrievalMode,
  SearchHit,
} from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { useMutation } from "@tanstack/react-query";

import { useChunks, useCollection, useDocuments, useKnowledgeMutations } from "./api";
import { STRATEGIES } from "./KnowledgePage";

function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

const ACCEPT = ".txt,.md,.markdown,.html,.htm,.csv,.json,.pdf,.docx";

export function CollectionPage() {
  const { collectionId } = useParams();
  const collection = useCollection(collectionId);
  // Shares its cache with the documents table, which polls while ingestion runs.
  const documents = useDocuments(collectionId);
  if (collection.isPending) return <Loading />;
  if (!collection.data) return <ErrorNote error={collection.error} />;
  const c = collection.data;
  const documentCount = documents.data?.length ?? c.document_count;
  const chunkCount = documents.data?.reduce((sum, d) => sum + d.chunk_count, 0) ?? c.chunk_count;
  return (
    <>
      <PageHeader
        title={c.name}
        description={
          <>
            {c.description ? `${c.description} ` : ""}
            {plural(documentCount, "document")}, {plural(chunkCount, "chunk")}, embedded with{" "}
            <span className="font-mono text-xs">{c.embedding_model}</span>.
          </>
        }
      />
      <Tabs defaultValue="documents">
        <TabsList>
          <TabsTrigger value="documents">Documents</TabsTrigger>
          <TabsTrigger value="search">Search</TabsTrigger>
          <TabsTrigger value="evaluate">Evaluate</TabsTrigger>
          <TabsTrigger value="settings">Settings</TabsTrigger>
        </TabsList>
        <TabsContent value="documents" className="pt-6">
          <DocumentsTab collectionId={c.id} />
        </TabsContent>
        <TabsContent value="search" className="pt-6">
          <SearchTab collection={c} />
        </TabsContent>
        <TabsContent value="evaluate" className="pt-6">
          <EvaluateTab collection={c} />
        </TabsContent>
        <TabsContent value="settings" className="pt-6">
          <SettingsTab key={c.updated_at} collection={c} />
        </TabsContent>
      </Tabs>
    </>
  );
}

const STATUS_TONE: Record<KnowledgeDocument["status"], string> = {
  pending: "text-idle",
  processing: "text-run",
  ready: "text-ok",
  failed: "text-bad",
};

function DocumentsTab({ collectionId }: { collectionId: string }) {
  const documents = useDocuments(collectionId);
  const { upload, fromUrl, reprocess, removeDocument } = useKnowledgeMutations(collectionId);
  const [dragging, setDragging] = useState(false);
  const [url, setUrl] = useState("");
  const [uploadErrors, setUploadErrors] = useState<string[]>([]);
  const [viewing, setViewing] = useState<KnowledgeDocument | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const send = async (files: FileList | File[]) => {
    const errors: string[] = [];
    for (const file of Array.from(files)) {
      try {
        await upload.mutateAsync(file);
      } catch (error) {
        errors.push(`${file.name}: ${(error as Error).message}`);
      }
    }
    setUploadErrors(errors);
  };
  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    void send(event.dataTransfer.files);
  };
  const addUrl = (event: FormEvent) => {
    event.preventDefault();
    fromUrl.mutate(url, { onSuccess: () => setUrl("") });
  };

  return (
    <div className="grid gap-6">
      <div className="grid gap-4 lg:grid-cols-[1fr_24rem]">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            "flex flex-col items-start gap-3 rounded-panel border border-dashed px-5 py-5 text-sm",
            dragging ? "border-signal bg-signal-soft" : "border-rule",
          )}
        >
          <p className="text-muted">
            Drop files here, or choose them. PDF, DOCX, Markdown, HTML, text, CSV and JSON.
          </p>
          <input
            ref={input}
            type="file"
            multiple
            accept={ACCEPT}
            className="sr-only"
            aria-label="Choose files to upload"
            onChange={(e) => {
              if (e.target.files) void send(e.target.files);
              e.target.value = "";
            }}
          />
          <Button onClick={() => input.current?.click()} disabled={upload.isPending}>
            <Upload /> {upload.isPending ? "Uploading" : "Choose files"}
          </Button>
        </div>
        <form onSubmit={addUrl} className="grid content-start gap-2">
          <Field label="Add a web page" hint="Public addresses only. The page is fetched once.">
            {(id) => (
              <Input
                id={id}
                type="url"
                required
                placeholder="https://example.com/handbook"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            )}
          </Field>
          <Button type="submit" disabled={fromUrl.isPending} className="justify-self-start">
            <Link2 /> Add page
          </Button>
        </form>
      </div>
      {uploadErrors.map((message) => (
        <p key={message} role="alert" className="text-sm text-bad">
          {message}
        </p>
      ))}
      <ErrorNote error={fromUrl.error ?? reprocess.error ?? removeDocument.error} />
      {documents.isPending ? (
        <Loading />
      ) : documents.data?.length ? (
        <Panel className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-faint">
              <tr className="border-b border-rule">
                <th className="px-4 py-2.5 font-medium">Document</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 text-right font-medium">Chunks</th>
                <th className="px-4 py-2.5 text-right font-medium">Size</th>
                <th className="px-4 py-2.5 text-right font-medium">Added</th>
                <th className="px-4 py-2.5" />
              </tr>
            </thead>
            <tbody>
              {documents.data.map((d) => (
                <tr key={d.id} className="border-b border-rule/70 last:border-0">
                  <td className="max-w-96 px-4 py-2.5">
                    <button
                      type="button"
                      className="block max-w-full truncate text-left font-medium hover:text-signal disabled:hover:text-ink"
                      onClick={() => setViewing(d)}
                      disabled={d.status !== "ready"}
                    >
                      {d.title || d.filename}
                    </button>
                    <span className="block truncate text-xs text-muted">
                      {d.source_url ?? d.filename}
                    </span>
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={cn("text-xs font-medium", STATUS_TONE[d.status])}>
                      {d.status}
                    </span>
                    {d.error ? <span className="block text-xs text-bad">{d.error}</span> : null}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">{d.chunk_count}</td>
                  <td className="px-4 py-2.5 text-right text-muted tabular-nums">
                    {(d.size_bytes / 1024).toFixed(1)} KB
                  </td>
                  <td className="px-4 py-2.5 text-right text-muted">
                    {formatRelative(d.created_at)}
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="flex justify-end gap-1">
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Reprocess ${d.filename}`}
                        disabled={d.status === "processing"}
                        onClick={() => reprocess.mutate(d.id)}
                      >
                        <RotateCcw />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Delete ${d.filename}`}
                        onClick={() => removeDocument.mutate(d.id)}
                      >
                        <Trash />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      ) : (
        <EmptyState title="No documents yet">Upload files or add a web page to start.</EmptyState>
      )}
      <ChunksDialog document={viewing} onClose={() => setViewing(null)} />
    </div>
  );
}

function ChunksDialog({
  document,
  onClose,
}: {
  document: KnowledgeDocument | null;
  onClose: () => void;
}) {
  const chunks = useChunks(document?.id ?? null);
  return (
    <Dialog
      open={document !== null}
      onOpenChange={(open) => !open && onClose()}
      title={document?.title || document?.filename || ""}
      description={`${document?.chunk_count ?? 0} chunks, in document order.`}
      wide
    >
      {chunks.isPending ? (
        <Loading />
      ) : (
        <ol className="grid gap-3">
          {chunks.data?.map((chunk) => (
            <li key={chunk.id}>
              <p className="mb-1 text-xs text-muted">
                Chunk {chunk.seq + 1}, characters {chunk.char_start} to {chunk.char_end}
                {locationLabel(chunk.location)}
              </p>
              <Code value={chunk.text} />
            </li>
          ))}
        </ol>
      )}
    </Dialog>
  );
}

export function locationLabel(location: Record<string, unknown>): string {
  const parts = [];
  if (location.page) parts.push(`page ${String(location.page)}`);
  if (location.heading) parts.push(String(location.heading));
  return parts.length ? `, ${parts.join(", ")}` : "";
}

function SearchTab({ collection }: { collection: Collection }) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<RetrievalMode>(collection.retrieval_mode);
  const search = useMutation({
    mutationFn: () =>
      post<SearchHit[]>(`/collections/${collection.id}/search`, { query, limit: 8, mode }),
  });
  return (
    <div className="grid gap-5">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          search.mutate();
        }}
        className="flex flex-wrap gap-2"
      >
        <Input
          aria-label="Search query"
          placeholder="Ask what an agent would ask"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="max-w-xl flex-1"
          required
        />
        <Select
          aria-label="Retrieval mode"
          value={mode}
          onChange={(e) => setMode(e.target.value as RetrievalMode)}
          className="w-40"
        >
          <option value="hybrid">Hybrid</option>
          <option value="vector">Vector only</option>
        </Select>
        <Button type="submit" variant="primary" disabled={search.isPending}>
          Search
        </Button>
      </form>
      <ErrorNote error={search.error} />
      {search.data?.length === 0 ? <p className="text-sm text-muted">No matching chunks.</p> : null}
      <ol className="grid gap-3">
        {search.data?.map((hit, index) => (
          <li key={hit.chunk_id}>
            <Panel className="px-5 py-4">
              <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                <p className="font-medium">
                  {index + 1}. {hit.document_title}
                  <span className="text-sm font-normal text-muted">
                    {locationLabel(hit.location)}
                  </span>
                </p>
                <p className="text-xs text-muted tabular-nums">
                  <span className="font-mono">{hit.ref}</span>, score {hit.score.toFixed(4)}
                  {hit.distance !== null
                    ? `, distance ${hit.distance.toFixed(4)}`
                    : ", text match only"}
                </p>
              </div>
              <p className="text-sm whitespace-pre-wrap text-ink/90">{hit.text}</p>
            </Panel>
          </li>
        ))}
      </ol>
    </div>
  );
}

const EXAMPLE_CASES = `[
  {"query": "How many vacation days do we get?", "expected": ["24 days"]},
  {"query": "When can we deploy?", "expected": ["Monday to Thursday"]}
]`;

function EvaluateTab({ collection }: { collection: Collection }) {
  const [cases, setCases] = useState(EXAMPLE_CASES);
  const [limit, setLimit] = useState(5);
  const [mode, setMode] = useState<RetrievalMode>(collection.retrieval_mode);
  const [parseError, setParseError] = useState<string | null>(null);
  const evaluate = useMutation({
    mutationFn: (parsed: unknown) =>
      post<EvalReport>(`/collections/${collection.id}/evaluate`, { cases: parsed, limit, mode }),
  });
  const run = (event: FormEvent) => {
    event.preventDefault();
    try {
      setParseError(null);
      evaluate.mutate(JSON.parse(cases));
    } catch {
      setParseError("Test cases must be valid JSON");
    }
  };
  const report = evaluate.data;
  return (
    <div className="grid gap-6 xl:grid-cols-[28rem_1fr]">
      <form onSubmit={run} className="grid content-start gap-4">
        <p className="text-sm text-muted">
          Each case is a question and text that a relevant chunk contains. The report shows how
          often a relevant chunk is in the top results (recall) and how high it ranks (MRR).
        </p>
        <Field label="Test cases (JSON)">
          {(id) => (
            <Textarea
              id={id}
              rows={12}
              className="font-mono text-xs"
              value={cases}
              onChange={(e) => setCases(e.target.value)}
            />
          )}
        </Field>
        <div className="flex gap-3">
          <Field label="Top results" className="w-32">
            {(id) => (
              <Input
                id={id}
                type="number"
                min={1}
                max={50}
                value={limit}
                onChange={(e) => setLimit(Number(e.target.value))}
              />
            )}
          </Field>
          <Field label="Mode" className="w-40">
            {(id) => (
              <Select
                id={id}
                value={mode}
                onChange={(e) => setMode(e.target.value as RetrievalMode)}
              >
                <option value="hybrid">Hybrid</option>
                <option value="vector">Vector only</option>
              </Select>
            )}
          </Field>
        </div>
        {parseError ? (
          <p className="text-sm text-bad" role="alert">
            {parseError}
          </p>
        ) : null}
        <ErrorNote error={evaluate.error} />
        <Button
          type="submit"
          variant="primary"
          disabled={evaluate.isPending}
          className="justify-self-start"
        >
          {evaluate.isPending ? "Evaluating" : "Run evaluation"}
        </Button>
      </form>
      {report ? (
        <Panel className="self-start px-5 py-4">
          <dl className="mb-4 flex gap-10">
            <div>
              <dt className="text-xs text-muted">Recall at {report.limit}</dt>
              <dd className="text-2xl font-semibold tabular-nums">
                {(report.recall_at_k * 100).toFixed(0)}%
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Mean reciprocal rank</dt>
              <dd className="text-2xl font-semibold tabular-nums">{report.mrr.toFixed(3)}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Cases</dt>
              <dd className="text-2xl font-semibold tabular-nums">{report.case_count}</dd>
            </div>
          </dl>
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-faint">
              <tr className="border-b border-rule">
                <th className="py-2 font-medium">Question</th>
                <th className="py-2 text-right font-medium">Relevant chunk at</th>
              </tr>
            </thead>
            <tbody>
              {report.results.map((r) => (
                <tr key={r.query} className="border-b border-rule/70 last:border-0">
                  <td className="py-2 pr-4">{r.query}</td>
                  <td
                    className={cn(
                      "py-2 text-right tabular-nums",
                      r.hit_rank === null && "text-bad",
                    )}
                  >
                    {r.hit_rank === null ? "not found" : `rank ${r.hit_rank}`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      ) : null}
    </div>
  );
}

function SettingsTab({ collection }: { collection: Collection }) {
  const { update, remove } = useKnowledgeMutations(collection.id);
  const navigate = useNavigate();
  const [name, setName] = useState(collection.name);
  const [description, setDescription] = useState(collection.description);
  const [model, setModel] = useState(collection.embedding_model);
  const [strategy, setStrategy] = useState<ChunkingStrategy>(
    collection.chunking.strategy ?? "recursive",
  );
  const [size, setSize] = useState(collection.chunking.chunk_size ?? 1000);
  const [overlap, setOverlap] = useState(collection.chunking.chunk_overlap ?? 150);
  const [mode, setMode] = useState<RetrievalMode>(collection.retrieval_mode);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const reindex =
    model !== collection.embedding_model ||
    strategy !== collection.chunking.strategy ||
    size !== collection.chunking.chunk_size ||
    overlap !== collection.chunking.chunk_overlap;

  const save = (event: FormEvent) => {
    event.preventDefault();
    update.mutate({
      name,
      description,
      embedding_model: model,
      retrieval_mode: mode,
      chunking: { strategy, chunk_size: size, chunk_overlap: overlap },
    });
  };

  return (
    <form onSubmit={save} className="grid max-w-xl gap-4">
      <Field label="Name">
        {(id) => <Input id={id} required value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Description">
        {(id) => (
          <Input id={id} value={description} onChange={(e) => setDescription(e.target.value)} />
        )}
      </Field>
      <Field label="Embedding model">
        {(id) => (
          <Input id={id} required value={model} onChange={(e) => setModel(e.target.value)} />
        )}
      </Field>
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
      <div className="grid grid-cols-2 gap-4">
        <Field label="Chunk size (characters)">
          {(id) => (
            <Input
              id={id}
              type="number"
              min={50}
              max={8000}
              value={size}
              onChange={(e) => setSize(Number(e.target.value))}
            />
          )}
        </Field>
        <Field label="Overlap (characters)">
          {(id) => (
            <Input
              id={id}
              type="number"
              min={0}
              max={2000}
              value={overlap}
              onChange={(e) => setOverlap(Number(e.target.value))}
            />
          )}
        </Field>
      </div>
      <Field
        label="Default retrieval"
        hint="Hybrid combines meaning and exact words; it usually ranks better."
      >
        {(id) => (
          <Select id={id} value={mode} onChange={(e) => setMode(e.target.value as RetrievalMode)}>
            <option value="hybrid">Hybrid</option>
            <option value="vector">Vector only</option>
          </Select>
        )}
      </Field>
      {reindex ? (
        <p className="text-sm text-run" role="status">
          Saving re-chunks and re-embeds every document in this collection.
        </p>
      ) : null}
      <ErrorNote error={update.error ?? remove.error} />
      <div className="flex justify-between gap-2">
        <Button variant="danger" onClick={() => setConfirmDelete(true)}>
          <Trash /> Delete collection
        </Button>
        <Button type="submit" variant="primary" disabled={update.isPending}>
          Save changes
        </Button>
      </div>
      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={`Delete ${collection.name}?`}
        description="This deletes the collection with all its documents and chunks. Agents that search it will get an error until you update them."
      >
        <div className="flex justify-end gap-2">
          <Button onClick={() => setConfirmDelete(false)}>Keep collection</Button>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() =>
              remove.mutate(undefined, { onSuccess: () => void navigate("/knowledge") })
            }
          >
            Delete collection
          </Button>
        </div>
      </Dialog>
    </form>
  );
}
