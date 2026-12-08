"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { ArrowRight, MagnifyingGlass, X } from "@phosphor-icons/react";
import { categories, products } from "@/lib/products";

export function SearchDialog({ triggerClassName = "" }: { triggerClassName?: string }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const router = useRouter();
  const matches = query.trim() ? products.filter((p) => `${p.name} ${p.category} ${p.description}`.toLowerCase().includes(query.toLowerCase())).slice(0, 4) : [];
  function submit(event: FormEvent) {
    event.preventDefault();
    router.push(`/shop?q=${encodeURIComponent(query.trim())}`);
    setOpen(false);
  }
  return <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
    <DialogPrimitive.Trigger className={`icon-button header-action ${triggerClassName}`} aria-label="Search the collection"><MagnifyingGlass size={20} weight="regular" /><span className="header-action-label">Search</span></DialogPrimitive.Trigger>
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="dialog-overlay search-overlay" />
      <DialogPrimitive.Content className="search-dialog" aria-describedby="search-description">
        <div className="search-topline"><DialogPrimitive.Title className="search-title">Find your next favourite.</DialogPrimitive.Title><DialogPrimitive.Close className="icon-button" aria-label="Close search"><X size={19} /></DialogPrimitive.Close></div>
        <DialogPrimitive.Description id="search-description" className="sr-only">Search by garment, fit, or collection</DialogPrimitive.Description>
        <form className="search-field" onSubmit={submit}><MagnifyingGlass size={20} /><input autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Try “oversized tee”" aria-label="Search products" /><button aria-label="Submit search"><ArrowRight size={17} /></button></form>
        {query.trim() ? <div className="search-results">{matches.length ? matches.map((product) => <button key={product.id} className="search-result" onClick={() => { router.push(`/product/${product.slug}`); setOpen(false); }}><span>{product.name}<small>{product.category}</small></span><ArrowRight size={15} /></button>) : <p className="search-no-results">No matches yet. Try a different word or explore the full collection.</p>}</div> : <div className="search-suggestions"><span>Explore a collection</span>{categories.map((category) => <button key={category.slug} onClick={() => { router.push(`/shop?category=${category.slug}`); setOpen(false); }}>{category.name}<ArrowRight size={14} /></button>)}</div>}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  </DialogPrimitive.Root>;
}
