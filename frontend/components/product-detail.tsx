"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { ArrowLeft, Check, Minus, Plus, ShieldCheck, Star, Truck } from "@phosphor-icons/react";
import type { Product, Size } from "@/lib/products";
import { money } from "@/lib/products";
import { useMenviStore } from "@/lib/store";
import { ProductGrid } from "@/components/product-card";
import { Breadcrumbs, SectionHeading } from "@/components/page-heading";
import { WishlistButton } from "@/components/wishlist-button";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";

export function ProductDetail({ product, related }: { product: Product; related: Product[] }) {
  const [imageIndex, setImageIndex] = useState(0);
  const [size, setSize] = useState<Size | null>(null);
  const [colorIndex, setColorIndex] = useState(0);
  const [quantity, setQuantity] = useState(1);
  const [customNote, setCustomNote] = useState("");
  const [zoomOpen, setZoomOpen] = useState(false);
  const [added, setAdded] = useState(false);
  const addItem = useMenviStore((state) => state.addItem);
  const setCartOpen = useMenviStore((state) => state.setCartOpen);
  const color = product.colors[colorIndex];
  const hasStock = product.inStock > 0;
  function addToBag() {
    if (!size || !hasStock) return;
    addItem(product, size, colorIndex, customNote, quantity);
    setAdded(true);
    setCartOpen(true);
    window.setTimeout(() => setAdded(false), 1700);
  }

  return <>
    <div className="site-container product-detail"><div className="product-detail-breadcrumb"><Breadcrumbs items={[{ label: "Shop", href: "/shop" }, { label: product.category, href: `/shop?category=${product.category.toLowerCase().replaceAll(" ", "-")}` }, { label: product.name }]} /></div>
      <div className="product-detail-layout">
        <div className="product-gallery"><div className="gallery-thumbs" role="group" aria-label="Choose product photo">{product.gallery.map((src, index) => <button className="gallery-thumb" key={src} aria-label={`Show product photo ${index + 1}`} aria-pressed={index === imageIndex} onClick={() => setImageIndex(index)}><Image src={src} alt="" fill sizes="62px" /></button>)}</div><button className="gallery-main-image" onClick={() => setZoomOpen(true)} aria-label="Open image zoom"><Image src={product.gallery[imageIndex]} alt={`${product.name}, ${color.name}`} fill priority sizes="(max-width: 900px) 100vw, 56vw" /></button></div>
        <div className="detail-copy"><p className="detail-category">{product.category}</p><h1 className="detail-title">{product.name}</h1><p className="detail-price"><span>{money(product.price)}</span>{product.compareAt && <del>{money(product.compareAt)}</del>}</p>
          <div className="detail-rating">{product.rating ? <><Star size={13} weight="fill" /><span>{product.rating.toFixed(1)}</span><span>·</span><span>{product.reviewCount} sample ratings</span></> : <span>No customer ratings yet</span>}</div>
          <p className="detail-description">{product.description}</p>
          <div className="variant-heading"><span>Colour · {color.name}</span></div><div className="color-options" role="group" aria-label="Choose colour">{product.colors.map((option, index) => <button className="color-option" key={option.name} aria-pressed={index === colorIndex} onClick={() => { setColorIndex(index); setImageIndex(0); }}><i style={{ backgroundColor: option.hex }} />{option.name}</button>)}</div>
          <div className="variant-heading"><span>Choose a size{size ? ` · ${size}` : ""}</span><a href="#fit-information">Fit details</a></div><div className="size-options" role="group" aria-label="Choose size">{product.sizes.map((option) => <button key={option} className="size-option" aria-pressed={size === option} onClick={() => setSize(option)}>{option}</button>)}</div>
          {product.customizable && <label className="custom-note-field">{product.customizable === "print" ? "Your print idea" : "Your embroidery idea"}<textarea value={customNote} onChange={(event) => setCustomNote(event.target.value.slice(0, 100))} placeholder="Tell us what you have in mind" maxLength={100} /><small>{customNote.length}/100 · This custom option is part of the sample catalog preview.</small></label>}
          <p className={`detail-stock ${product.inStock < 6 ? "is-low" : ""}`}><span aria-hidden="true">●</span>{hasStock ? product.inStock < 6 ? `Only ${product.inStock} left in this preview` : "Available" : "Currently unavailable"}</p>
          <div className="detail-actions"><button className="button button-primary" onClick={addToBag} disabled={!hasStock || !size}>{added ? <>Added to your bag <Check size={16} /></> : <>Add to bag <span>· {money(product.price)}</span></>}</button><WishlistButton productId={product.id} label="Add to wishlist" /></div>
          <div className="detail-quantity-line"><span>Quantity</span><div className="quantity-stepper"><button aria-label="Reduce quantity" disabled={quantity <= 1} onClick={() => setQuantity(quantity - 1)}><Minus size={13} /></button><span>{quantity}</span><button aria-label="Increase quantity" disabled={quantity >= Math.min(10, product.inStock)} onClick={() => setQuantity(quantity + 1)}><Plus size={13} /></button></div></div>
          <div className="product-perks"><span><Truck size={16} /> Free shipping over ₹999</span><span><ShieldCheck size={16} /> Checkout preview</span><span><ArrowLeft size={15} /> 7-day size exchange</span><span><Check size={15} /> Made for your everyday</span></div>
          <Accordion className="disclosure-list" type="single" collapsible defaultValue="details">
            <AccordionItem value="details"><AccordionTrigger>Product details</AccordionTrigger><AccordionContent><p>{product.description}</p><p><strong>Fit:</strong> {product.fit}<br /><strong>Fabric:</strong> {product.material}<br /><strong>Available sizes:</strong> {product.sizes.join(", ")}</p></AccordionContent></AccordionItem>
            <AccordionItem value="fit" id="fit-information"><AccordionTrigger>Fit &amp; size</AccordionTrigger><AccordionContent><p>This piece is described as a {product.fit.toLowerCase()}. Choose your usual size for the intended fit. Specific garment measurements aren’t available in the current catalog.</p></AccordionContent></AccordionItem>
            <AccordionItem value="shipping"><AccordionTrigger>Shipping &amp; exchange</AccordionTrigger><AccordionContent><p>Shipping is complimentary on orders over ₹999 and ₹99 below that threshold. The existing MENVI storefront advertises a 7-day size exchange; detailed conditions are shown on our <Link href="/shipping-returns">shipping &amp; returns page</Link>.</p></AccordionContent></AccordionItem>
            <AccordionItem value="reviews"><AccordionTrigger>Ratings &amp; reviews</AccordionTrigger><AccordionContent>{product.rating ? <p>Ratings in this sample catalog are illustrative. Verified customer feedback will replace these sample scores when a review source is connected.</p> : <p>No customer reviews have been connected to this preview yet. Verified feedback will appear here when available.</p>}</AccordionContent></AccordionItem>
          </Accordion>
        </div>
      </div>
    </div>
    {related.length > 0 && <section className="related-section"><div className="site-container"><SectionHeading title="Good together." body="A few more pieces from this collection." /><ProductGrid items={related} /></div></section>}
    <div className="detail-mobile-bar"><span>{money(product.price)}<small>{size ? `${product.name} · ${size}` : "Choose your size"}</small></span><button className="button button-primary button-sm" disabled={!hasStock || !size} onClick={addToBag}>{added ? "Added" : "Add to bag"}</button></div>
    <Dialog open={zoomOpen} onOpenChange={setZoomOpen}><DialogContent className="zoom-dialog"><DialogTitle className="sr-only">{product.name} image</DialogTitle><DialogDescription className="sr-only">Detailed product image</DialogDescription><div className="zoom-image"><Image src={product.gallery[imageIndex]} alt={`${product.name} close-up`} fill sizes="100vw" priority /></div></DialogContent></Dialog>
  </>;
}
