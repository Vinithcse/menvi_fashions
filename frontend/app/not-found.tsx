"use client";

import Link from "next/link";
import { ArrowLeft, ArrowRight } from "@phosphor-icons/react";

export default function NotFound() {
  return <section className="not-found-page"><p className="overline">404 · THAT PAGE HAS MOVED</p><h1>Nothing to see<br /><em>right here.</em></h1><p>The page you’re after may have gone somewhere new. Let’s get you back to the good stuff.</p><div className="not-found-actions"><Link href="/" className="button button-primary"><ArrowLeft size={16} /> Back home</Link><Link href="/shop" className="text-link">Explore the collection <ArrowRight size={15} /></Link></div></section>;
}
