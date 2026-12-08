"use client";

import { useEffect } from "react";
import { ArrowClockwise } from "@phosphor-icons/react";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => { console.error(error); }, [error]);
  return <section className="state-page"><p className="overline">A SMALL PAUSE</p><h1>That didn’t go<br />as planned.</h1><p>Try once more. If the page keeps failing, head back to the shop while we sort it out.</p><button className="button button-primary" onClick={() => reset()}>Try again <ArrowClockwise size={16} /></button></section>;
}
