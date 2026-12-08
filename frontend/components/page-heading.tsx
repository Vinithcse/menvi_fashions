"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowRight, CaretRight } from "@phosphor-icons/react";

export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  return <nav className="breadcrumbs" aria-label="Breadcrumb"><Link href="/">Home</Link>{items.map((item, index) => <span className="breadcrumb-piece" key={`${item.label}-${index}`}><CaretRight size={11} />{item.href ? <Link href={item.href}>{item.label}</Link> : <span aria-current="page">{item.label}</span>}</span>)}</nav>;
}

export function PageHeading({ title, body, action, eyebrow, description, breadcrumbs }: { title: ReactNode; body?: string; action?: { label: string; href: string }; eyebrow?: string; description?: string; breadcrumbs?: {label:string;href?:string}[] }) {
  return <>{breadcrumbs && <Breadcrumbs items={breadcrumbs}/>}<div className="page-heading"><div>{eyebrow&&<p className="overline">{eyebrow}</p>}<h1>{title}</h1>{(description||body) && <p>{description||body}</p>}</div>{action && <Link className="text-link" href={action.href}>{action.label}<ArrowRight size={15} /></Link>}</div></>;
}

export function SectionHeading({ title, body, link }: { title: string; body?: string; link?: { label: string; href: string } }) {
  return <div className="section-heading"><div><h2>{title}</h2>{body && <p>{body}</p>}</div>{link && <Link className="text-link" href={link.href}>{link.label}<ArrowRight size={15} /></Link>}</div>;
}
