import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Bot,
  Brain,
  BookOpen,
  CalendarClock,
  ChartColumn,
  CircleGauge,
  LogOut,
  MessagesSquare,
  Monitor,
  Moon,
  Settings,
  ShieldCheck,
  Sun,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import { NavLink, Outlet, useNavigate } from "react-router";

import { meKey, useCurrentUser } from "@/app/auth";
import { get, post } from "@/lib/api/client";
import type { Approval } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { useTheme, type Theme } from "@/hooks/useTheme";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

const NAV: NavItem[] = [
  { to: "/", label: "Overview", icon: CircleGauge, end: true },
  { to: "/agents", label: "Agents", icon: Bot },
  { to: "/chat", label: "Chat", icon: MessagesSquare },
  { to: "/executions", label: "Executions", icon: Activity },
  { to: "/schedules", label: "Schedules", icon: CalendarClock },
  { to: "/approvals", label: "Approvals", icon: ShieldCheck },
  { to: "/knowledge", label: "Knowledge", icon: BookOpen },
  { to: "/memory", label: "Memory", icon: Brain },
  { to: "/tools", label: "Tools", icon: Wrench },
  { to: "/usage", label: "Usage", icon: ChartColumn },
  { to: "/settings", label: "Settings", icon: Settings },
];

const THEME_ICON: Record<Theme, LucideIcon> = { light: Sun, dark: Moon, system: Monitor };
const NEXT_THEME: Record<Theme, Theme> = { system: "light", light: "dark", dark: "system" };

export function usePendingApprovals() {
  return useQuery({
    queryKey: ["approvals", "pending"],
    queryFn: () => get<Approval[]>("/approvals?status=pending"),
    refetchInterval: 5000,
  });
}

export function AppShell() {
  const user = useCurrentUser();
  const [theme, setTheme] = useTheme();
  const pending = usePendingApprovals();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const logout = useMutation({
    mutationFn: () => post<undefined>("/auth/logout"),
    onSettled: () => {
      queryClient.setQueryData(meKey, null);
      queryClient.clear();
      void navigate("/login");
    },
  });
  const ThemeIcon = THEME_ICON[theme];
  const pendingCount = pending.data?.length ?? 0;

  return (
    <div className="flex min-h-dvh">
      <aside className="sticky top-0 flex h-dvh w-56 shrink-0 flex-col border-r border-rule bg-surface max-md:w-16">
        <div className="flex h-16 items-center gap-2.5 px-5 max-md:justify-center max-md:px-0">
          <img src="/favicon.svg" alt="" className="size-6" />
          <span className="text-[15px] font-bold tracking-tight max-md:hidden">CLAWSTACK</span>
        </div>
        <nav className="flex-1 space-y-0.5 px-3 max-md:px-2" aria-label="Main">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  "flex h-9 items-center gap-3 rounded-control px-2.5 text-sm text-muted transition-colors hover:bg-sunken hover:text-ink max-md:justify-center",
                  isActive &&
                    "bg-signal-soft font-medium text-signal hover:bg-signal-soft hover:text-signal",
                )
              }
              title={label}
            >
              <Icon className="size-4 shrink-0" aria-hidden />
              <span className="max-md:hidden">{label}</span>
              {to === "/approvals" && pendingCount > 0 ? (
                <span className="ml-auto rounded-full bg-gate px-1.5 text-xs font-semibold text-white max-md:hidden">
                  {pendingCount}
                </span>
              ) : null}
            </NavLink>
          ))}
        </nav>
        <div className="space-y-1 border-t border-rule p-3 max-md:px-2">
          <p className="truncate px-2.5 text-xs text-muted max-md:hidden" title={user.email}>
            {user.display_name}
          </p>
          <div className="flex gap-1 max-md:flex-col">
            <button
              type="button"
              onClick={() => setTheme(NEXT_THEME[theme])}
              className="flex h-8 flex-1 items-center justify-center rounded-control text-muted hover:bg-sunken hover:text-ink"
              aria-label={`Theme: ${theme}. Switch to ${NEXT_THEME[theme]}`}
              title={`Theme: ${theme}`}
            >
              <ThemeIcon className="size-4" />
            </button>
            <button
              type="button"
              onClick={() => logout.mutate()}
              className="flex h-8 flex-1 items-center justify-center rounded-control text-muted hover:bg-sunken hover:text-ink"
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut className="size-4" />
            </button>
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-10 py-9 max-md:px-5">
        <Outlet />
      </main>
    </div>
  );
}
