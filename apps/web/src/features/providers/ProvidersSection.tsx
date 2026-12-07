import { Plus, Trash } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/field";
import { EmptyState, ErrorNote, Loading, Panel } from "@/components/ui/page";
import { Switch } from "@/components/ui/switch";
import { formatRelative } from "@/lib/format";
import type { Provider, ProviderKind } from "@/lib/api/types";
import { cn } from "@/lib/utils";

import { useProviderMutations, useProviders } from "./api";

interface KindSpec {
  value: ProviderKind;
  label: string;
  url: string;
  key: "required" | "optional" | "none";
  help: string;
}

const KINDS: KindSpec[] = [
  {
    value: "ollama",
    label: "Ollama",
    url: "http://localhost:11434",
    key: "none",
    help: "Local models, no API key. Install Ollama and pull a model first.",
  },
  {
    value: "openai_compatible",
    label: "OpenAI-compatible",
    url: "https://api.openai.com/v1",
    key: "optional",
    help: "OpenAI, or any server with a /chat/completions endpoint (vLLM, LM Studio, llama.cpp, OpenRouter).",
  },
  {
    value: "anthropic",
    label: "Anthropic",
    url: "https://api.anthropic.com",
    key: "required",
    help: "Needs an API key from the Anthropic Console; consumer subscriptions do not include API access.",
  },
  {
    value: "scripted",
    label: "Scripted (test model)",
    url: "",
    key: "none",
    help: "A deterministic stand-in for tests and offline demos. It is not a language model.",
  },
];

const OLLAMA: KindSpec = {
  value: "ollama",
  label: "Ollama",
  url: "http://localhost:11434",
  key: "none",
  help: "",
};

export function ProvidersSection({ admin }: { admin: boolean }) {
  const providers = useProviders();
  const { update, remove, check } = useProviderMutations();
  const [adding, setAdding] = useState(false);

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-prose text-sm text-muted">
          Providers are shared by everyone on this instance. API keys are encrypted at rest and
          never sent back to the browser.
          {admin ? "" : " Only administrators can change them."}
        </p>
        {admin ? (
          <Button variant="primary" onClick={() => setAdding(true)}>
            <Plus /> Add provider
          </Button>
        ) : null}
      </div>
      <ErrorNote error={update.error ?? remove.error ?? check.error} />
      {providers.isPending ? (
        <Loading />
      ) : providers.data?.length ? (
        <Panel>
          <ul>
            {providers.data.map((p) => (
              <ProviderRow
                key={p.id}
                provider={p}
                admin={admin}
                onCheck={() => check.mutate(p.id)}
                checking={check.isPending && check.variables === p.id}
                onToggle={(enabled) => update.mutate({ id: p.id, body: { enabled } })}
                onDelete={() => remove.mutate(p.id)}
              />
            ))}
          </ul>
        </Panel>
      ) : (
        <EmptyState
          title="No providers configured"
          action={
            admin ? (
              <Button variant="primary" onClick={() => setAdding(true)}>
                <Plus /> Add provider
              </Button>
            ) : undefined
          }
        >
          Agents need a provider to run. Ollama runs models on your own hardware at no cost.
        </EmptyState>
      )}
      {admin ? <NewProviderDialog open={adding} onOpenChange={setAdding} /> : null}
    </div>
  );
}

function ProviderRow({
  provider: p,
  admin,
  onCheck,
  checking,
  onToggle,
  onDelete,
}: {
  provider: Provider;
  admin: boolean;
  onCheck: () => void;
  checking: boolean;
  onToggle: (enabled: boolean) => void;
  onDelete: () => void;
}) {
  const status =
    p.last_check_ok === null
      ? { text: "Not checked", tone: "text-muted" }
      : p.last_check_ok
        ? { text: `Reachable ${formatRelative(p.last_checked_at)}`, tone: "text-ok" }
        : { text: `Failed ${formatRelative(p.last_checked_at)}`, tone: "text-bad" };
  return (
    <li className="flex flex-wrap items-center gap-4 border-b border-rule/70 px-5 py-4 last:border-0">
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-2 font-medium">
          {p.name}
          <span className="text-xs font-normal text-muted">
            {KINDS.find((k) => k.value === p.kind)?.label}
          </span>
          {p.managed_by_config ? (
            <span className="text-xs font-normal text-muted">from clawstack.toml</span>
          ) : null}
        </p>
        <p className="truncate font-mono text-xs text-muted">
          {p.base_url}
          {p.has_api_key ? ", API key set" : ""}
        </p>
        <p className={cn("mt-0.5 text-xs", status.tone)}>
          {status.text}
          {p.last_error ? `: ${p.last_error}` : ""}
        </p>
      </div>
      {admin ? (
        <div className="flex items-center gap-2">
          <Button size="sm" onClick={onCheck} disabled={checking}>
            {checking ? "Checking" : "Check connection"}
          </Button>
          <Switch
            checked={p.enabled}
            disabled={p.managed_by_config}
            label={`${p.enabled ? "Disable" : "Enable"} ${p.name}`}
            onCheckedChange={onToggle}
          />
          {!p.managed_by_config ? (
            <Button variant="ghost" size="icon" aria-label={`Delete ${p.name}`} onClick={onDelete}>
              <Trash />
            </Button>
          ) : null}
        </div>
      ) : (
        <span className="text-xs text-muted">{p.enabled ? "Enabled" : "Disabled"}</span>
      )}
    </li>
  );
}

function NewProviderDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { create } = useProviderMutations();
  const [kind, setKind] = useState<ProviderKind>("ollama");
  const [name, setName] = useState("ollama");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const spec = KINDS.find((k) => k.value === kind) ?? OLLAMA;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate(
      {
        name,
        kind,
        base_url: baseUrl || null,
        api_key: apiKey || null,
        enabled: true,
        pricing: {},
      },
      {
        onSuccess: () => {
          onOpenChange(false);
          setApiKey("");
        },
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Add provider">
      <form onSubmit={submit} className="grid gap-4">
        <Field label="Type" hint={spec.help}>
          {(id) => (
            <Select
              id={id}
              value={kind}
              onChange={(e) => {
                const k = e.target.value as ProviderKind;
                setKind(k);
                setName(k === "openai_compatible" ? "openai" : k);
              }}
            >
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field
          label="Name"
          hint="Lowercase letters, digits, dashes. Agents refer to providers by this name in traces."
        >
          {(id) => (
            <Input
              id={id}
              required
              pattern="[a-z0-9][a-z0-9_-]*"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        {kind !== "scripted" ? (
          <Field label="Base URL" hint={`Empty uses ${spec.url}`}>
            {(id) => (
              <Input
                id={id}
                type="url"
                placeholder={spec.url}
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
              />
            )}
          </Field>
        ) : null}
        {spec.key !== "none" ? (
          <Field label={spec.key === "required" ? "API key" : "API key (if the server needs one)"}>
            {(id) => (
              <Input
                id={id}
                type="password"
                autoComplete="off"
                required={spec.key === "required"}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
              />
            )}
          </Field>
        ) : null}
        <ErrorNote error={create.error} />
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={create.isPending}>
            Add provider
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
