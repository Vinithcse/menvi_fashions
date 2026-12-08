import type { Metadata } from "next";
import { Breadcrumbs, PageHeading } from "@/components/page-heading";
import { ShopBrowser } from "@/components/shop-browser";
import { categories } from "@/lib/products";

export const metadata: Metadata = { title: "Shop menswear", description: "Explore MENVI tees, hoodies, graphic pieces and custom-studio samples." };
type SearchParams = Promise<{ category?: string; q?: string; sort?: string }>;

export default async function ShopPage({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const selected = categories.find((category) => category.slug === params.category);
  return <div className="site-container"><div className="page-band"><Breadcrumbs items={[{ label: selected?.name ?? "Shop" }]} /><PageHeading title={selected?.name ?? "The collection."} body={selected?.note ?? "A mixed rotation of easy tees, graphic pieces, considered layers, and custom-studio ideas."} /></div><ShopBrowser initialCategory={params.category} initialQuery={params.q} initialSort={params.sort === "newest" ? "newest" : "featured"} /></div>;
}
