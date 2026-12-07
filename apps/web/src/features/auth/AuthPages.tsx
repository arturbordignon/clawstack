import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";

import { meKey, useMe, useSetupStatus } from "@/app/auth";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { ErrorNote, Loading } from "@/components/ui/page";
import { post } from "@/lib/api/client";
import type { User } from "@/lib/api/types";

function AuthLayout({
  title,
  intro,
  children,
}: {
  title: string;
  intro: string;
  children: ReactNode;
}) {
  return (
    <div className="grid min-h-dvh place-items-center px-5">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex items-center gap-2.5">
          <img src="/favicon.svg" alt="" className="size-7" />
          <span className="text-base font-bold tracking-tight">CLAWSTACK</span>
        </div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-2 text-sm text-muted">{intro}</p>
        <div className="mt-8">{children}</div>
      </div>
    </div>
  );
}

function useSessionMutation(path: string) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  return useMutation({
    mutationFn: (body: Record<string, string>) => post<{ user: User }>(path, body),
    onSuccess: async (session) => {
      queryClient.setQueryData(meKey, session.user);
      await queryClient.invalidateQueries({ queryKey: ["auth", "setup"] });
      const from = (location.state as { from?: string } | null)?.from;
      void navigate(from && from !== "/login" ? from : "/", { replace: true });
    },
  });
}

export function LoginPage() {
  const me = useMe();
  const setup = useSetupStatus();
  const login = useSessionMutation("/auth/login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  if (me.isPending || setup.isPending) return <Loading label="Connecting" />;
  if (setup.data?.needs_setup) return <Navigate to="/setup" replace />;
  if (me.data) return <Navigate to="/" replace />;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    login.mutate({ email, password });
  };

  return (
    <AuthLayout title="Sign in" intro="Use the account your administrator created for you.">
      <form onSubmit={submit} className="grid gap-4">
        <Field label="Email">
          {(id) => (
            <Input
              id={id}
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        <Field label="Password">
          {(id) => (
            <Input
              id={id}
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <ErrorNote error={login.error} />
        <Button type="submit" variant="primary" disabled={login.isPending}>
          {login.isPending ? "Signing in" : "Sign in"}
        </Button>
      </form>
    </AuthLayout>
  );
}

export function SetupPage() {
  const setup = useSetupStatus();
  const create = useSessionMutation("/auth/setup");
  const [form, setForm] = useState({ display_name: "", email: "", password: "" });

  if (setup.isPending) return <Loading label="Connecting" />;
  if (!setup.data?.needs_setup) return <Navigate to="/login" replace />;

  const update = (key: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm({ ...form, [key]: e.target.value });

  return (
    <AuthLayout
      title="Create the administrator"
      intro="This instance has no accounts yet. The first account manages providers and users."
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate(form);
        }}
        className="grid gap-4"
      >
        <Field label="Name">
          {(id) => (
            <Input id={id} required value={form.display_name} onChange={update("display_name")} />
          )}
        </Field>
        <Field label="Email">
          {(id) => (
            <Input
              id={id}
              type="email"
              autoComplete="email"
              required
              value={form.email}
              onChange={update("email")}
            />
          )}
        </Field>
        <Field label="Password" hint="At least 10 characters.">
          {(id) => (
            <Input
              id={id}
              type="password"
              autoComplete="new-password"
              minLength={10}
              required
              value={form.password}
              onChange={update("password")}
            />
          )}
        </Field>
        <ErrorNote error={create.error} />
        <Button type="submit" variant="primary" disabled={create.isPending}>
          {create.isPending ? "Creating account" : "Create account"}
        </Button>
      </form>
    </AuthLayout>
  );
}
