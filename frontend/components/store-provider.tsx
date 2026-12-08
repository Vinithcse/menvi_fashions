"use client";

import { useEffect } from "react";
import { ThemeProvider } from "next-themes";
import { useMenviStore } from "@/lib/store";
import { ToastNotice } from "@/components/toast-notice";

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const setHydrated = useMenviStore((state) => state.setHydrated);
  useEffect(() => {
    useMenviStore.persist.rehydrate();
    setHydrated();
  }, [setHydrated]);
  return <ThemeProvider attribute="class" defaultTheme="light" enableSystem>{children}<ToastNotice /></ThemeProvider>;
}
