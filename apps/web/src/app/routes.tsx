import type { ComponentType } from "react";
import type { RouteObject } from "react-router";

import { AppShell } from "@/app/AppShell";
import { RequireAuth } from "@/app/auth";
import { EmptyState } from "@/components/ui/page";
import { LoginPage, SetupPage } from "@/features/auth/AuthPages";

/** Loads a page module on first navigation so each page ships as its own chunk. */
function page<M>(load: () => Promise<M>, pick: (module: M) => ComponentType) {
  return async () => ({ Component: pick(await load()) });
}

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/setup", element: <SetupPage /> },
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    children: [
      {
        index: true,
        lazy: page(
          () => import("@/features/overview/OverviewPage"),
          (m) => m.OverviewPage,
        ),
      },
      {
        path: "agents",
        lazy: page(
          () => import("@/features/agents/AgentsPage"),
          (m) => m.AgentsPage,
        ),
      },
      {
        path: "agents/:agentId",
        lazy: page(
          () => import("@/features/agents/AgentDetailPage"),
          (m) => m.AgentDetailPage,
        ),
      },
      {
        path: "chat",
        lazy: page(
          () => import("@/features/chat/ChatPage"),
          (m) => m.ChatPage,
        ),
      },
      {
        path: "chat/:agentId",
        lazy: page(
          () => import("@/features/chat/ChatPage"),
          (m) => m.ChatPage,
        ),
      },
      {
        path: "executions",
        lazy: page(
          () => import("@/features/executions/ExecutionsPage"),
          (m) => m.ExecutionsPage,
        ),
      },
      {
        path: "executions/:executionId",
        lazy: page(
          () => import("@/features/executions/ExecutionDetailPage"),
          (m) => m.ExecutionDetailPage,
        ),
      },
      {
        path: "schedules",
        lazy: page(
          () => import("@/features/schedules/SchedulesPage"),
          (m) => m.SchedulesPage,
        ),
      },
      {
        path: "approvals",
        lazy: page(
          () => import("@/features/approvals/ApprovalsPage"),
          (m) => m.ApprovalsPage,
        ),
      },
      {
        path: "knowledge",
        lazy: page(
          () => import("@/features/knowledge/KnowledgePage"),
          (m) => m.KnowledgePage,
        ),
      },
      {
        path: "knowledge/:collectionId",
        lazy: page(
          () => import("@/features/knowledge/CollectionPage"),
          (m) => m.CollectionPage,
        ),
      },
      {
        path: "memory",
        lazy: page(
          () => import("@/features/memory/MemoryPage"),
          (m) => m.MemoryPage,
        ),
      },
      {
        path: "tools",
        lazy: page(
          () => import("@/features/tools/ToolsPage"),
          (m) => m.ToolsPage,
        ),
      },
      {
        path: "usage",
        lazy: page(
          () => import("@/features/usage/UsagePage"),
          (m) => m.UsagePage,
        ),
      },
      {
        path: "settings",
        lazy: page(
          () => import("@/features/settings/SettingsPage"),
          (m) => m.SettingsPage,
        ),
      },
      { path: "*", element: <EmptyState title="Page not found" /> },
    ],
  },
];
