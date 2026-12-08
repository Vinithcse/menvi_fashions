"use client";

import { Moon, Sun } from "@phosphor-icons/react";
import { useTheme } from "next-themes";
import { useSyncExternalStore } from "react";

export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const ready = useSyncExternalStore(() => () => undefined, () => true, () => false);
  const dark = ready && resolvedTheme === "dark";
  return <button className="icon-button theme-toggle" type="button" aria-label={dark ? "Switch to light mode" : "Switch to dark mode"} onClick={() => setTheme(dark ? "light" : "dark")}>
    {dark ? <Sun size={19} /> : <Moon size={18} />}
  </button>;
}
