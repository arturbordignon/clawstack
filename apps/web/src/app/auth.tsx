import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { Loading } from "@/components/ui/page";
import { ApiError, get } from "@/lib/api/client";
import type { SetupStatus, User } from "@/lib/api/types";

export const meKey = ["auth", "me"] as const;

export function useMe() {
  return useQuery({
    queryKey: meKey,
    queryFn: async () => {
      try {
        return await get<User>("/auth/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 60_000,
  });
}

export function useSetupStatus() {
  return useQuery({ queryKey: ["auth", "setup"], queryFn: () => get<SetupStatus>("/auth/setup") });
}

export function useCurrentUser(): User {
  const { data } = useMe();
  if (!data) throw new Error("useCurrentUser used outside an authenticated route");
  return data;
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const me = useMe();
  const setup = useSetupStatus();
  const location = useLocation();
  if (me.isPending || setup.isPending) return <Loading label="Connecting" />;
  if (setup.data?.needs_setup) return <Navigate to="/setup" replace />;
  if (!me.data) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return children;
}
