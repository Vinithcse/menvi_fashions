"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, Check, Heart, Scissors } from "@phosphor-icons/react";
import { categories, products } from "@/lib/products";
import { ProductGrid } from "@/components/product-card";
import { SectionHeading } from "@/components/page-heading";

const looks = [
  { src: "photo-1523398002811-999ca8dec234", alt: "Streetwear styled for the everyday", caption: "Take it easy." },
  { src: "photo-1521572163474-6864f9cf17ab", alt: "A clean everyday T-shirt", caption: "Start with the good tee." },
  { src: "photo-1523381210434-271e8be1f52b", alt: "A considered casual look", caption: "Wear it your way." },
  { src: "photo-1556821840-3a63f95609a7", alt: "An easy hoodie for cooler days", caption: "Room for another layer." },
];

export function StorefrontHome() {
  const arrivals = products.filter((product) => product.newArrival).slice(0, 5);
  const bestsellers = products.filter((product) => product.featured).slice(0, 4);
  return <>
    <section className="home-hero" aria-labelledby="hero-title">
      <Image className="hero-image" src="https://images.unsplash.com/photo-1523398002811-999ca8dec234?auto=format&fit=crop&w=2400&q=90" alt="MENVI streetwear, styled for the everyday" fill priority sizes="100vw" />
      <div className="hero-scrim" />
      <div className="hero-inner"><p className="hero-overline">MEN’S CLOTHING · THE MENVI EDIT</p><h1 id="hero-title">Good clothes.<br /><em>Better days.</em></h1><p className="hero-copy">The pieces you reach for most, with a little more thought in the fit.</p><div className="hero-actions"><Link className="button button-light" href="/shop">Shop the collection <ArrowRight size={16} /></Link><Link className="hero-underlink" href="/shop?category=custom-studio">Make something yours <ArrowUpRight size={14} /></Link></div><div className="hero-footnote"><span>THE EVERYDAY EDIT</span><span>01 — 05</span></div></div>
      <a className="hero-image-caption" href="/shop?sort=newest">New season, new rhythm <ArrowUpRight size={14} /></a>
    </section>

    <section className="service-strip" aria-label="Store information"><span><Check size={15} /> Free shipping over ₹999</span><i /><span><Check size={15} /> Easy size exchange</span><i /><span><Check size={15} /> Custom print &amp; embroidery</span><i /><span><Check size={15} /> Thoughtful by nature</span></section>

    <section className="home-section category-section"><div className="site-container"><SectionHeading title="A fit for the feeling." body="Start with a favourite. Stay for the rotation." link={{ label: "Shop all", href: "/shop" }} /><div className="category-grid">{categories.map((category, index) => <Link className={`category-tile category-tile-${index + 1}`} href={`/shop?category=${category.slug}`} key={category.slug}><Image src={category.image} alt="" fill sizes="(max-width: 640px) 88vw, 32vw" /><span className="category-shade" /><span className="category-count">{String(index + 1).padStart(2, "0")} / {category.name.toUpperCase()}</span><span className="category-title">{category.name}<ArrowUpRight size={17} /></span><span className="category-note">{category.note}</span></Link>)}</div></div></section>

    <section className="home-section arrivals-section"><div className="site-container"><SectionHeading title="Just landed." body="New pieces to find your own way in." link={{ label: "See all new arrivals", href: "/shop?sort=newest" }} /><div className="product-rail"><ProductGrid items={arrivals} priorityCount={1} /></div></div></section>

    <section className="bestsellers-section"><div className="site-container"><SectionHeading title="A few to know." body="Pieces from across the MENVI collection." link={{ label: "Explore the collection", href: "/shop" }} /><ProductGrid items={bestsellers} /></div></section>

    <section className="studio-feature"><div className="studio-image"><Image src={categories[4].image} alt="A piece ready to make your own" fill sizes="(max-width: 760px) 100vw, 50vw" /></div><div className="studio-copy"><Scissors size={21} weight="light" /><h2>Start with a blank.<br /><em>Make it yours.</em></h2><p>Bring your own idea to the MENVI Custom Studio. Choose a tee or hoodie, pick print or embroidery, and tell us what you have in mind.</p><Link className="button button-dark" href="/shop?category=custom-studio">Visit the Custom Studio <ArrowRight size={16} /></Link><small>Custom pieces are presented as sample products in this frontend preview.</small></div></section>

    <section className="story-section"><div className="story-photo"><Image src="https://images.unsplash.com/photo-1529139574466-a303027c1d8b?auto=format&fit=crop&w=1600&q=85" alt="Everyday clothing, worn your own way" fill sizes="(max-width: 760px) 100vw, 58vw" /></div><div className="story-copy"><p className="overline">THE MENVI POINT OF VIEW</p><h2>Less to think<br />about. More to<br /><em>make your own.</em></h2><p>Good style is personal. We bring together everyday fits, graphic pieces and soft layers so you can build a rotation that feels like yours.</p><Link href="/about" className="text-link">A little about MENVI <ArrowRight size={15} /></Link></div></section>

    <section className="home-section voices-section"><div className="site-container"><div className="voices-copy"><Heart size={19} weight="light" /><h2>Worn your way.</h2><p>We’ll let the MENVI community speak for itself. Customer notes will appear here as verified reviews arrive.</p><Link className="text-link" href="/shop">Find your first favourite <ArrowRight size={15} /></Link></div></div></section>

    <section className="home-section editorial-gallery"><div className="site-container"><SectionHeading title="In good company." body="A little inspiration for what comes next." /><div className="gallery-grid">{looks.map((item, index) => <Link href="/shop" key={item.caption} className={`gallery-image gallery-image-${index + 1}`}><Image src={`https://images.unsplash.com/${item.src}?auto=format&fit=crop&w=1000&q=80`} alt={item.alt} fill sizes="(max-width: 640px) 45vw, 25vw" /><span>{item.caption}<ArrowUpRight size={13} /></span></Link>)}</div><p className="gallery-note">Follow along <span>@menvi.fashions</span></p></div></section>
  </>;
}
