import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Plus } from "lucide-react";
import { useState, type FormEvent } from "react";

import { useCurrentUser } from "@/app/auth";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/field";
import { EmptyState, ErrorNote, Loading, PageHeader, Panel } from "@/components/ui/page";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ProvidersSection } from "@/features/providers/ProvidersSection";

import { ConnectAppsSection } from "./ConnectAppsSection";
import { del, get, patch, post } from "@/lib/api/client";
import { formatRelative } from "@/lib/format";
import type { ApiToken, ApiTokenCreated, User } from "@/lib/api/types";

export function SettingsPage() {
  const user = useCurrentUser();
  const admin = user.role === "admin";
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs defaultValue="providers">
        <TabsList>
          <TabsTrigger value="providers">Model providers</TabsTrigger>
          <TabsTrigger value="apps">AI apps</TabsTrigger>
          <TabsTrigger value="tokens">API tokens</TabsTrigger>
          <TabsTrigger value="account">Account</TabsTrigger>
          {admin ? <TabsTrigger value="users">Users</TabsTrigger> : null}
        </TabsList>
        <TabsContent value="providers" className="pt-6">
          <ProvidersSection admin={admin} />
        </TabsContent>
        <TabsContent value="apps" className="pt-6">
          <ConnectAppsSection />
        </TabsContent>
        <TabsContent value="tokens" className="pt-6">
          <TokensSection />
        </TabsContent>
        <TabsContent value="account" className="pt-6">
          <AccountSection user={user} />
        </TabsContent>
        {admin ? (
          <TabsContent value="users" className="pt-6">
            <UsersSection self={user} />
          </TabsContent>
        ) : null}
      </Tabs>
    </>
  );
}

function TokensSection() {
  const queryClient = useQueryClient();
  const tokens = useQuery({ queryKey: ["tokens"], queryFn: () => get<ApiToken[]>("/auth/tokens") });
  const [name, setName] = useState("");
  const [days, setDays] = useState("90");
  const [created, setCreated] = useState<ApiTokenCreated | null>(null);
  const create = useMutation({
    mutationFn: () =>
      post<ApiTokenCreated>("/auth/tokens", { name, expires_in_days: days ? Number(days) : null }),
    onSuccess: (token) => {
      setCreated(token);
      setName("");
      void queryClient.invalidateQueries({ queryKey: ["tokens"] });
    },
  });
  const revoke = useMutation({
    mutationFn: (id: string) => del(`/auth/tokens/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["tokens"] }),
  });

  return (
    <div className="grid max-w-3xl gap-6">
      <p className="text-sm text-muted">
        Tokens authenticate the Python SDK and other API clients as you. Send them as{" "}
        <code className="font-mono text-xs">Authorization: Bearer cs_...</code>.
      </p>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          create.mutate();
        }}
        className="flex flex-wrap items-end gap-3"
      >
        <Field label="Name" className="min-w-56 flex-1">
          {(id) => (
            <Input
              id={id}
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="for example laptop SDK"
            />
          )}
        </Field>
        <Field label="Expires">
          {(id) => (
            <Select id={id} value={days} onChange={(e) => setDays(e.target.value)} className="w-40">
              <option value="30">In 30 days</option>
              <option value="90">In 90 days</option>
              <option value="365">In a year</option>
              <option value="">Never</option>
            </Select>
          )}
        </Field>
        <Button type="submit" variant="primary" disabled={create.isPending}>
          <Plus /> Create token
        </Button>
      </form>
      <ErrorNote error={create.error ?? revoke.error} />
      {tokens.isPending ? (
        <Loading />
      ) : tokens.data?.length ? (
        <Panel>
          <ul>
            {tokens.data.map((t) => (
              <li
                key={t.id}
                className="flex items-center gap-4 border-b border-rule/70 px-5 py-3 last:border-0"
              >
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{t.name}</p>
                  <p className="text-xs text-muted">
                    <span className="font-mono">{t.prefix}...</span>, created{" "}
                    {formatRelative(t.created_at)}, last used {formatRelative(t.last_used_at)},{" "}
                    {t.expires_at ? `expires ${formatRelative(t.expires_at)}` : "never expires"}
                  </p>
                </div>
                <Button variant="ghost" onClick={() => revoke.mutate(t.id)}>
                  Revoke
                </Button>
              </li>
            ))}
          </ul>
        </Panel>
      ) : (
        <EmptyState title="No API tokens" />
      )}
      <Dialog
        open={created !== null}
        onOpenChange={(open) => !open && setCreated(null)}
        title="Copy your new token"
        description="This is the only time the token is shown. Store it in a password manager or secret store."
      >
        <div className="flex gap-2">
          <Input
            readOnly
            value={created?.token ?? ""}
            className="font-mono text-xs"
            onFocus={(e) => e.target.select()}
          />
          <Button
            aria-label="Copy token"
            onClick={() => void navigator.clipboard.writeText(created?.token ?? "")}
          >
            <Copy />
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

function AccountSection({ user }: { user: User }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const change = useMutation({
    mutationFn: () =>
      post<undefined>("/auth/password", { current_password: current, new_password: next }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
    },
  });
  return (
    <div className="grid max-w-md gap-6">
      <dl className="grid gap-1 text-sm">
        <dt className="text-muted">Signed in as</dt>
        <dd className="font-medium">
          {user.display_name} ({user.email}), {user.role}
        </dd>
      </dl>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          change.mutate();
        }}
        className="grid gap-4"
      >
        <h2 className="font-semibold">Change password</h2>
        <Field label="Current password">
          {(id) => (
            <Input
              id={id}
              type="password"
              autoComplete="current-password"
              required
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          )}
        </Field>
        <Field
          label="New password"
          hint="At least 10 characters. Your other browser sessions are signed out."
        >
          {(id) => (
            <Input
              id={id}
              type="password"
              autoComplete="new-password"
              minLength={10}
              required
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          )}
        </Field>
        <ErrorNote error={change.error} />
        {change.isSuccess ? (
          <p className="text-sm text-ok" role="status">
            Password changed
          </p>
        ) : null}
        <Button type="submit" variant="primary" disabled={change.isPending}>
          Change password
        </Button>
      </form>
    </div>
  );
}

function UsersSection({ self }: { self: User }) {
  const queryClient = useQueryClient();
  const users = useQuery({ queryKey: ["users"], queryFn: () => get<User[]>("/users") });
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ display_name: "", email: "", password: "", role: "member" });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["users"] });
  const create = useMutation({
    mutationFn: () => post<User>("/users", form),
    onSuccess: () => {
      setAdding(false);
      setForm({ display_name: "", email: "", password: "", role: "member" });
      void invalidate();
    },
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<User> }) =>
      patch<User>(`/users/${id}`, body),
    onSuccess: invalidate,
  });

  return (
    <div className="grid gap-4">
      <div className="flex items-center justify-between">
        <p className="text-sm text-muted">
          Members can create agents and use enabled providers. Administrators also manage providers
          and users.
        </p>
        <Button variant="primary" onClick={() => setAdding(true)}>
          <Plus /> Add user
        </Button>
      </div>
      <ErrorNote error={update.error} />
      {users.isPending ? (
        <Loading />
      ) : (
        <Panel>
          <ul>
            {users.data?.map((u) => (
              <li
                key={u.id}
                className="flex flex-wrap items-center gap-4 border-b border-rule/70 px-5 py-3 last:border-0"
              >
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {u.display_name}
                    {u.is_active ? (
                      ""
                    ) : (
                      <span className="ml-2 text-xs font-normal text-bad">deactivated</span>
                    )}
                  </p>
                  <p className="text-xs text-muted">{u.email}</p>
                </div>
                <Select
                  aria-label={`Role of ${u.display_name}`}
                  value={u.role}
                  disabled={u.id === self.id}
                  onChange={(e) =>
                    update.mutate({ id: u.id, body: { role: e.target.value as User["role"] } })
                  }
                  className="w-32"
                >
                  <option value="member">Member</option>
                  <option value="admin">Admin</option>
                </Select>
                <Button
                  variant="ghost"
                  disabled={u.id === self.id}
                  onClick={() => update.mutate({ id: u.id, body: { is_active: !u.is_active } })}
                >
                  {u.is_active ? "Deactivate" : "Reactivate"}
                </Button>
              </li>
            ))}
          </ul>
        </Panel>
      )}
      <Dialog
        open={adding}
        onOpenChange={setAdding}
        title="Add user"
        description="Share the password with them securely; they can change it in Settings."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
          className="grid gap-4"
        >
          <Field label="Name">
            {(id) => (
              <Input
                id={id}
                required
                value={form.display_name}
                onChange={(e) => setForm({ ...form, display_name: e.target.value })}
              />
            )}
          </Field>
          <Field label="Email">
            {(id) => (
              <Input
                id={id}
                type="email"
                required
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
              />
            )}
          </Field>
          <Field label="Initial password" hint="At least 10 characters.">
            {(id) => (
              <Input
                id={id}
                type="password"
                minLength={10}
                required
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
              />
            )}
          </Field>
          <Field label="Role">
            {(id) => (
              <Select
                id={id}
                value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value })}
              >
                <option value="member">Member</option>
                <option value="admin">Admin</option>
              </Select>
            )}
          </Field>
          <ErrorNote error={create.error} />
          <div className="flex justify-end gap-2">
            <Button onClick={() => setAdding(false)}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={create.isPending}>
              Add user
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
