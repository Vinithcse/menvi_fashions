"use client";

import { useMemo, useState } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import * as Slider from "@radix-ui/react-slider";
import { FunnelSimple, MagnifyingGlass, SlidersHorizontal, X } from "@phosphor-icons/react";
import { categories, money, Product, products, Size } from "@/lib/products";
import { ProductGrid } from "@/components/product-card";

type Props = { initialCategory?: string; initialQuery?: string; initialSort?: string };
const filterSizes: Size[] = ["S", "M", "L", "XL", "XXL"];

function FilterPanel({ category, setCategory, maxPrice, setMaxPrice, sizes, toggleSize, selectedColors, toggleColor, rating, setRating, onReset }:
  Pick<ShopBrowserState, "category" | "setCategory" | "maxPrice" | "setMaxPrice" | "sizes" | "toggleSize" | "selectedColors" | "toggleColor" | "rating" | "setRating" | "onReset">) {
  const swatches = [...new Map(products.flatMap((product) => product.colors).map((color) => [color.name, color])).values()];
  return <div className="filter-content">
    <div className="filter-topline"><strong>Refine your search</strong><button className="filter-reset" onClick={onReset}>Clear all</button></div>
    <div className="filter-group"><h3>Collection</h3><div className="filter-list">{categories.map((item) => <label className="filter-check" key={item.slug}><input type="checkbox" checked={category === item.slug} onChange={() => setCategory(category === item.slug ? "" : item.slug)} />{item.name}<small>{item.count}</small></label>)}</div></div>
    <div className="filter-group"><h3>Price up to <span>{money(maxPrice)}</span></h3><Slider.Root className="range-slider" min={399} max={1800} step={50} value={[maxPrice]} onValueChange={([value]) => setMaxPrice(value)} aria-label="Maximum price"><Slider.Track className="range-track"><Slider.Range className="range-fill" /></Slider.Track><Slider.Thumb className="range-thumb" aria-label="Maximum price" /></Slider.Root><div className="filter-price-labels"><span>₹399</span><span>₹1,800</span></div></div>
    <div className="filter-group"><h3>Size</h3><div className="filter-size-row">{filterSizes.map((size) => <button className="filter-size" key={size} aria-pressed={sizes.includes(size)} onClick={() => toggleSize(size)}>{size}</button>)}</div></div>
    <div className="filter-group"><h3>Colour</h3><div className="filter-color-row">{swatches.map((color) => <button key={color.name} className="filter-color" title={color.name} aria-label={`Filter ${color.name}`} aria-pressed={selectedColors.includes(color.name)} onClick={() => toggleColor(color.name)}><span style={{ backgroundColor: color.hex }} /></button>)}</div></div>
    <div className="filter-group"><h3>Customer rating</h3><div className="filter-list">{[4.5, 4, 3].map((score) => <label className="filter-check" key={score}><input name="rating" type="radio" checked={rating === score} onChange={() => setRating(score)} />{score.toFixed(1)} &amp; above<small>★</small></label>)}<label className="filter-check"><input name="rating" type="radio" checked={rating === 0} onChange={() => setRating(0)} />Any rating</label></div></div>
  </div>;
}

type ShopBrowserState = {
  category: string; setCategory: (value: string) => void; maxPrice: number; setMaxPrice: (value: number) => void;
  sizes: Size[]; toggleSize: (value: Size) => void; selectedColors: string[]; toggleColor: (value: string) => void;
  rating: number; setRating: (value: number) => void; onReset: () => void;
};

export function ShopBrowser({ initialCategory = "", initialQuery = "", initialSort = "featured" }: Props) {
  const [category, setCategory] = useState(initialCategory);
  const [query, setQuery] = useState(initialQuery);
  const [sort, setSort] = useState(initialSort);
  const [maxPrice, setMaxPrice] = useState(1800);
  const [sizes, setSizes] = useState<Size[]>([]);
  const [selectedColors, setColors] = useState<string[]>([]);
  const [rating, setRating] = useState(0);
  const [page, setPage] = useState(1);
  const [filterOpen, setFilterOpen] = useState(false);
  const pageSize = 9;
  const toggleSize = (size: Size) => setSizes((current) => current.includes(size) ? current.filter((item) => item !== size) : [...current, size]);
  const toggleColor = (color: string) => setColors((current) => current.includes(color) ? current.filter((item) => item !== color) : [...current, color]);
  const reset = () => { setCategory(""); setQuery(""); setSort("featured"); setMaxPrice(1800); setSizes([]); setColors([]); setRating(0); setPage(1); };
  const state: ShopBrowserState = { category, setCategory: (value) => { setCategory(value); setPage(1); }, maxPrice, setMaxPrice, sizes, toggleSize, selectedColors, toggleColor, rating, setRating, onReset: reset };
  const filtered = useMemo(() => {
    const cat = categories.find((item) => item.slug === category)?.name;
    let list: Product[] = products.filter((product) => (!cat || product.category === cat) && product.price <= maxPrice && (!sizes.length || sizes.some((size) => product.sizes.includes(size))) && (!selectedColors.length || product.colors.some((color) => selectedColors.includes(color.name))) && (!rating || (product.rating ?? 0) >= rating) && (!query.trim() || `${product.name} ${product.category} ${product.description}`.toLowerCase().includes(query.trim().toLowerCase())));
    if (sort === "price-low") list = [...list].sort((a, b) => a.price - b.price);
    else if (sort === "price-high") list = [...list].sort((a, b) => b.price - a.price);
    else if (sort === "newest") list = [...list].sort((a, b) => Number(b.newArrival) - Number(a.newArrival));
    else if (sort === "rating") list = [...list].sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0));
    return list;
  }, [category, maxPrice, sizes, selectedColors, rating, query, sort]);
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);
  const activeFilters = Boolean(category || query || maxPrice < 1800 || sizes.length || selectedColors.length || rating);
  return <>
    <div className="shop-layout">
      <aside className="filter-sidebar"><FilterPanel {...state} /></aside>
      <div className="shop-main">
        <div className="shop-toolbar"><span className="shop-result-count">{filtered.length} pieces{activeFilters ? " · filtered" : ""}</span><div className="shop-toolbar-tools"><form className="shop-search" onSubmit={(event) => event.preventDefault()}><MagnifyingGlass size={15} /><label className="sr-only" htmlFor="shop-search">Search the collection</label><input id="shop-search" value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="Search the collection" />{query && <button type="button" aria-label="Clear search" onClick={() => setQuery("")}><X size={13} /></button>}</form><button className="button button-secondary button-sm filter-mobile-button" onClick={() => setFilterOpen(true)}><SlidersHorizontal size={14} /> Filters</button><label className="sort-select"><span>Sort</span><select aria-label="Sort products" value={sort} onChange={(event) => setSort(event.target.value)}><option value="featured">Featured</option><option value="newest">Newest</option><option value="price-low">Price: low to high</option><option value="price-high">Price: high to low</option><option value="rating">Top rated</option></select></label></div></div>
        {visible.length ? <ProductGrid items={visible} priorityCount={2} /> : <div className="empty-results"><FunnelSimple size={24} /><h3>No pieces found.</h3><p>Try another search, clear a filter, or explore the full collection.</p><button className="button button-secondary button-sm" onClick={reset}>Clear filters</button></div>}
        {pageCount > 1 && <nav className="pagination" aria-label="Product pages"><button disabled={page === 1} onClick={() => { setPage(page - 1); window.scrollTo({ top: 0, behavior: "smooth" }); }} aria-label="Previous page">‹</button>{Array.from({ length: pageCount }, (_, index) => index + 1).map((number) => <button key={number} aria-current={page === number ? "page" : undefined} onClick={() => { setPage(number); window.scrollTo({ top: 0, behavior: "smooth" }); }}>{number}</button>)}<button disabled={page === pageCount} onClick={() => { setPage(page + 1); window.scrollTo({ top: 0, behavior: "smooth" }); }} aria-label="Next page">›</button></nav>}
      </div>
    </div>
    <DialogPrimitive.Root open={filterOpen} onOpenChange={setFilterOpen}><DialogPrimitive.Portal><DialogPrimitive.Overlay className="dialog-overlay" /><DialogPrimitive.Content className="filter-drawer"><div className="drawer-head"><DialogPrimitive.Title className="drawer-title">Filters</DialogPrimitive.Title><DialogPrimitive.Close className="icon-button" aria-label="Close filters"><X size={20} /></DialogPrimitive.Close></div><div className="filter-drawer-scroll"><FilterPanel {...state} /></div><div className="filter-drawer-bottom"><DialogPrimitive.Close asChild><button className="button button-primary" style={{ width: "100%" }}>Show {filtered.length} pieces</button></DialogPrimitive.Close></div></DialogPrimitive.Content></DialogPrimitive.Portal></DialogPrimitive.Root>
  </>;
}
