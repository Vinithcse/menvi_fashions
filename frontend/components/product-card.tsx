"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, Eye, ShoppingBag, Star } from "@phosphor-icons/react";
import { useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { Product, money } from "@/lib/products";
import { useMenviStore } from "@/lib/store";
import { WishlistButton } from "@/components/wishlist-button";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/components/ui/dialog";

export function ProductCard({ product, priority = false }: { product: Product; priority?: boolean }) {
  const [viewOpen, setViewOpen] = useState(false);
  const reduceMotion = useReducedMotion();
  const addItem = useMenviStore((state) => state.addItem);
  const setCartOpen = useMenviStore((state) => state.setCartOpen);
  function quickAdd() { addItem(product, product.sizes.includes("M") ? "M" : product.sizes[0], 0); setCartOpen(true); }
  return <motion.article className="product-card" whileHover={reduceMotion ? undefined : { y: -2 }} transition={{ type: "spring", stiffness: 280, damping: 24 }}>
    <div className="product-artwork">
      <Link href={`/product/${product.slug}`} className="product-image-link" aria-label={`View ${product.name}`}><Image src={product.image} alt={`${product.name} in ${product.colors[0]?.name ?? "black"}`} fill sizes="(max-width: 640px) 46vw, (max-width: 1024px) 30vw, 24vw" priority={priority} loading={priority ? "eager" : "lazy"} />{product.badge && <span className={`product-tag ${product.badge === "Few left" ? "tag-quiet" : ""}`}>{product.badge}</span>}</Link>
      <WishlistButton productId={product.id} className="product-save" />
      <div className="product-reveal"><button type="button" className="quick-add-button" onClick={quickAdd}><ShoppingBag size={16} /> Quick add · M</button><Dialog open={viewOpen} onOpenChange={setViewOpen}><DialogTrigger asChild><button type="button" className="quick-view-button"><Eye size={15} /> Quick view</button></DialogTrigger><DialogContent className="quick-view-dialog"><div className="quick-view-image"><Image src={product.image} alt={product.name} fill sizes="(max-width: 700px) 90vw, 44vw" /></div><div className="quick-view-copy"><p className="overline">{product.category}</p><DialogTitle>{product.name}</DialogTitle><DialogDescription>{product.description}</DialogDescription><strong>{money(product.price)}</strong><Link className="button button-secondary" onClick={() => setViewOpen(false)} href={`/product/${product.slug}`}>Explore details <ArrowUpRight size={15} /></Link><button className="button button-primary" onClick={() => { quickAdd(); setViewOpen(false); }}>Add a medium <ShoppingBag size={15} /></button></div></DialogContent></Dialog></div>
    </div>
    <div className="product-meta"><div className="product-title-line"><div><p className="product-category">{product.category}</p><Link className="product-name" href={`/product/${product.slug}`}>{product.name}</Link></div>{product.rating ? <span className="product-rating" aria-label={`${product.rating} out of 5, ${product.reviewCount} sample reviews`}><Star size={12} weight="fill" />{product.rating.toFixed(1)}</span> : <span className="product-rating muted-rating">New</span>}</div>
      <div className="product-price-line"><strong>{money(product.price)}</strong>{product.compareAt && <del>{money(product.compareAt)}</del>}{product.customizable && <span className="custom-indicator">Personalise</span>}</div>
      <div className="product-swatches" aria-label={`Available colours: ${product.colors.map((color) => color.name).join(", ")}`}>{product.colors.slice(0, 4).map((color) => <span key={color.hex} style={{ backgroundColor: color.hex }} title={color.name} />)}{product.colors.length > 4 && <small>+{product.colors.length - 4}</small>}</div>
    </div>
  </motion.article>;
}

export function ProductGrid({ items, priorityCount = 0 }: { items: Product[]; priorityCount?: number }) {
  return <div className="product-grid">{items.map((product, index) => <ProductCard key={product.id} product={product} priority={index < priorityCount} />)}</div>;
}
