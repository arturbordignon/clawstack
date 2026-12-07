import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Play, Plus, Trash } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { Switch } from "@/components/ui/switch";
import { useAgents } from "@/features/agents/api";
import { del, get, patch, post } from "@/lib/api/client";
import { formatDateTime, formatRelative } from "@/lib/format";
import type { Schedule, ScheduleCreate, ScheduleCreated, ScheduleKind } from "@/lib/api/types";

const KEY = ["schedules"] as const;

export function describeTiming(s: Schedule): string {
  switch (s.kind) {
    case "once":
      return `Once, at ${formatDateTime(s.run_at)}`;
    case "interval":
      return `Every ${humanInterval(s.interval_seconds ?? 0)}`;
    case "cron":
      return `Cron ${s.cron} (${s.timezone})`;
    case "webhook":
      return "When its webhook URL is called";
  }
}

function humanInterval(seconds: number): string {
  if (seconds % 86400 === 0) return seconds === 86400 ? "day" : `${seconds / 86400} days`;
  if (seconds % 3600 === 0) return seconds === 3600 ? "hour" : `${seconds / 3600} hours`;
  if (seconds % 60 === 0) return seconds === 60 ? "minute" : `${seconds / 60} minutes`;
  return `${seconds} seconds`;
}

export function SchedulesPage() {
  const schedules = useQuery({
    queryKey: KEY,
    queryFn: () => get<Schedule[]>("/schedules"),
    refetchInterval: 10_000,
  });
  const agents = useAgents(true);
  const names = new Map(agents.data?.map((a) => [a.id, a.name]));
  const queryClient = useQueryClient();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: KEY });
  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      patch<Schedule>(`/schedules/${id}`, { enabled }),
    onSuccess: invalidate,
  });
  const runNow = useMutation({
    mutationFn: (id: string) => post<{ id: string }>(`/schedules/${id}/run`),
    onSettled: invalidate,
  });
  const remove = useMutation({
    mutationFn: (id: string) => del(`/schedules/${id}`),
    onSuccess: invalidate,
  });
  const [creating, setCreating] = useState(false);
  const [webhookPath, setWebhookPath] = useState<string | null>(null);

  return (
    <>
      <PageHeader
        title="Schedules"
        description="Run an agent at a set time, on an interval, on a cron schedule, or when an external system calls a webhook. Scheduled runs have the same limits and approvals as any other run."
        actions={
          <Button variant="primary" onClick={() => setCreating(true)}>
            <Plus /> New schedule
          </Button>
        }
      />
      <ErrorNote
        error={schedules.error ?? toggle.error ?? runNow.error ?? remove.error}
        className="mb-4"
      />
      {runNow.isSuccess ? (
        <p className="mb-4 text-sm text-ok" role="status">
          Run started.{" "}
          <Link to={`/executions/${runNow.data.id}`} className="text-signal hover:underline">
            Open it
          </Link>
        </p>
      ) : null}
      {schedules.isPending ? (
        <Loading />
      ) : schedules.data?.length ? (
        <Panel>
          <ul>
            {schedules.data.map((s) => (
              <li
                key={s.id}
                className="flex flex-wrap items-center gap-4 border-b border-rule/70 px-5 py-4 last:border-0"
              >
                <Switch
                  checked={s.enabled}
                  label={`${s.enabled ? "Pause" : "Resume"} ${s.name}`}
                  onCheckedChange={(enabled) => toggle.mutate({ id: s.id, enabled })}
                />
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {s.name}{" "}
                    <span className="text-sm font-normal text-muted">
                      runs {names.get(s.agent_id) ?? "a deleted agent"}
                    </span>
                  </p>
                  <p className="text-sm text-muted">{describeTiming(s)}</p>
                  <p className="text-xs text-muted">
                    {s.enabled && s.next_run_at
                      ? `Next run ${formatRelative(s.next_run_at)}. `
                      : ""}
                    {s.last_run_at
                      ? `Last run ${formatRelative(s.last_run_at)}. `
                      : "Has not run yet. "}
                    {s.run_count} {s.run_count === 1 ? "run" : "runs"} so far.
                  </p>
                  {s.last_error ? (
                    <p className="text-xs text-bad">Last attempt failed: {s.last_error}</p>
                  ) : null}
                </div>
                <div className="flex items-center gap-1">
                  <Link
                    to={`/executions?schedule=${s.id}`}
                    className="px-2 text-sm text-signal hover:underline"
                  >
                    Runs
                  </Link>
                  <Button size="sm" onClick={() => runNow.mutate(s.id)} disabled={runNow.isPending}>
                    <Play /> Run now
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Delete ${s.name}`}
                    onClick={() => remove.mutate(s.id)}
                  >
                    <Trash />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </Panel>
      ) : (
        <EmptyState title="No schedules">
          For example, run a research agent every weekday at 9:00, or start a triage agent when your
          issue tracker sends a webhook.
        </EmptyState>
      )}
      <NewScheduleDialog
        open={creating}
        onOpenChange={setCreating}
        onCreated={(created) => {
          void invalidate();
          if (created.webhook_path) setWebhookPath(created.webhook_path);
        }}
      />
      <Dialog
        open={webhookPath !== null}
        onOpenChange={(open) => !open && setWebhookPath(null)}
        title="Copy the webhook URL"
        description="This is the only time the full URL is shown. Anyone with it can start runs of this schedule; rotate it through the API if it leaks."
      >
        <div className="flex gap-2">
          <Input
            readOnly
            className="font-mono text-xs"
            value={webhookPath ? `${window.location.origin}${webhookPath}` : ""}
            onFocus={(e) => e.target.select()}
          />
          <Button
            aria-label="Copy webhook URL"
            onClick={() =>
              void navigator.clipboard.writeText(`${window.location.origin}${webhookPath ?? ""}`)
            }
          >
            <Copy />
          </Button>
        </div>
        <p className="mt-3 text-sm text-muted">
          Send a POST request with a JSON body. The body is given to the agent as untrusted data
          after the schedule's message.
        </p>
      </Dialog>
    </>
  );
}

const KINDS: { value: ScheduleKind; label: string }[] = [
  { value: "cron", label: "Cron expression" },
  { value: "interval", label: "Every N minutes" },
  { value: "once", label: "Once" },
  { value: "webhook", label: "Webhook" },
];

function NewScheduleDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (schedule: ScheduleCreated) => void;
}) {
  const agents = useAgents();
  const [form, setForm] = useState({
    agent_id: "",
    name: "",
    input: "",
    kind: "cron" as ScheduleKind,
    cron: "0 9 * * mon-fri",
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    minutes: "60",
    run_at: "",
    conversation_mode: "new",
  });
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm({ ...form, [key]: e.target.value });
  const create = useMutation({
    mutationFn: () => {
      const body: ScheduleCreate = {
        agent_id: form.agent_id,
        name: form.name,
        input: form.input,
        kind: form.kind,
        conversation_mode: form.conversation_mode as ScheduleCreate["conversation_mode"],
        timezone: form.timezone,
        enabled: true,
      };
      if (form.kind === "cron") body.cron = form.cron;
      if (form.kind === "interval") body.interval_seconds = Number(form.minutes) * 60;
      if (form.kind === "once") body.run_at = new Date(form.run_at).toISOString();
      return post<ScheduleCreated>("/schedules", body);
    },
    onSuccess: (created) => {
      onOpenChange(false);
      onCreated(created);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="New schedule" wide>
      <form onSubmit={submit} className="grid gap-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name">
            {(id) => <Input id={id} required value={form.name} onChange={set("name")} />}
          </Field>
          <Field label="Agent">
            {(id) => (
              <Select id={id} required value={form.agent_id} onChange={set("agent_id")}>
                <option value="" disabled>
                  Choose an agent
                </option>
                {agents.data?.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label="Message" hint="What the agent receives on each run.">
          {(id) => (
            <Textarea id={id} required rows={3} value={form.input} onChange={set("input")} />
          )}
        </Field>
        <Field label="When">
          {(id) => (
            <Select id={id} value={form.kind} onChange={set("kind")}>
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {form.kind === "cron" ? (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Cron expression"
              hint="minute hour day month weekday, for example 0 9 * * mon-fri"
            >
              {(id) => (
                <Input
                  id={id}
                  required
                  className="font-mono"
                  value={form.cron}
                  onChange={set("cron")}
                />
              )}
            </Field>
            <Field label="Time zone">
              {(id) => <Input id={id} required value={form.timezone} onChange={set("timezone")} />}
            </Field>
          </div>
        ) : null}
        {form.kind === "interval" ? (
          <Field label="Every (minutes)" className="max-w-48">
            {(id) => (
              <Input
                id={id}
                type="number"
                min={1}
                required
                value={form.minutes}
                onChange={set("minutes")}
              />
            )}
          </Field>
        ) : null}
        {form.kind === "once" ? (
          <Field label="Run at" className="max-w-64">
            {(id) => (
              <Input
                id={id}
                type="datetime-local"
                required
                value={form.run_at}
                onChange={set("run_at")}
              />
            )}
          </Field>
        ) : null}
        <Field label="Conversation" hint="Continuing lets the agent see what earlier runs said.">
          {(id) => (
            <Select id={id} value={form.conversation_mode} onChange={set("conversation_mode")}>
              <option value="new">A new conversation for each run</option>
              <option value="continue">Continue one conversation</option>
            </Select>
          )}
        </Field>
        <ErrorNote error={create.error} />
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={create.isPending}>
            Create schedule
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
