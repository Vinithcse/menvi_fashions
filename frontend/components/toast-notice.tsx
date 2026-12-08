"use client";

import { useEffect } from "react";
import { Check, X } from "@phosphor-icons/react";
import { useMenviStore } from "@/lib/store";

export function ToastNotice() {
  const message = useMenviStore((state) => state.toast);
  const clear = useMenviStore((state) => state.clearToast);
  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(clear, 2800);
    return () => window.clearTimeout(timer);
  }, [message, clear]);
  if (!message) return null;
  return <div className="store-toast" role="status" aria-live="polite"><span><Check size={15} weight="bold" />{message}</span><button type="button" className="icon-button" onClick={clear} aria-label="Dismiss notification"><X size={15}/></button></div>;
}
