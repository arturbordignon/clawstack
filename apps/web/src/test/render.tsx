import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";

type Routes = Record<string, unknown | ((init: RequestInit | undefined) => unknown)>;

/** Replaces fetch with canned JSON responses keyed by "METHOD /path". */
export function mockApi(routes: Routes) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      const path = input.replace("/api/v1", "").split("?")[0] ?? "";
      calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const route = routes[`${method} ${path}`];
      if (route === undefined) {
        return new Response(
          JSON.stringify({
            error: { code: "not_found", message: `No mock for ${method} ${path}` },
          }),
          { status: 404 },
        );
      }
      const payload =
        typeof route === "function" ? (route as (i?: RequestInit) => unknown)(init) : route;
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  return calls;
}

export function renderWithProviders(ui: ReactNode, path = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}
