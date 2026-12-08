"use client";

import Link from "next/link";
import { useState } from "react";
import { usePathname } from "next/navigation";
import { ArrowRight, CaretDown, Heart, List, ShoppingBag, UserCircle, X } from "@phosphor-icons/react";
import { cartCount, useMenviStore } from "@/lib/store";
import { categories } from "@/lib/products";
import { SearchDialog } from "@/components/search-dialog";
import { ThemeToggle } from "@/components/theme-toggle";
import { CartDrawer } from "@/components/cart-drawer";

export function Header() {
  const [menuOpen, setMenuOpen] = useState(false);
  const count = useMenviStore((state) => cartCount(state.cart));
  const setCartOpen = useMenviStore((state) => state.setCartOpen);
  const wishlistCount = useMenviStore((state) => state.wishlist.length);
  const pathname = usePathname();
  const closeMenu = () => setMenuOpen(false);
  return <>
    <div className="announcement"><span>Considered menswear, by MENVI</span><span>Complimentary shipping over ₹999 <span className="announcement-dot">·</span> Easy size exchange</span></div>
    <header className="site-header">
      <button className="icon-button mobile-menu-trigger" aria-label={menuOpen ? "Close menu" : "Open menu"} aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? <X size={21} /> : <List size={21} />}</button>
      <Link className="wordmark" href="/" aria-label="MENVI Fashions home"><span>MENVI</span><i>.</i><small>FASHIONS</small></Link>
      <nav className="desktop-nav" aria-label="Main navigation">
        <div className={`nav-mega ${pathname === "/shop" ? "active" : ""}`}>
          <Link href="/shop">Shop</Link><CaretDown size={12} />
          <div className="mega-menu"><div className="mega-menu-inner"><div className="mega-menu-heading"><span>THE COLLECTION</span><h2>Find your fit.</h2><Link href="/shop">Shop everything <ArrowRight size={14} /></Link></div><div className="mega-menu-links">{categories.map((category) => <Link key={category.slug} href={`/shop?category=${category.slug}`}><span>{category.name}</span><small>{category.note}</small></Link>)}</div></div></div>
        </div>
        <Link href="/shop?sort=newest">New arrivals</Link><Link href="/shop?category=custom-studio">Custom studio</Link><Link href="/about">Our point of view</Link>
      </nav>
      <div className="header-tools"><SearchDialog /><Link className="icon-button header-action wishlist-action" href="/wishlist" aria-label={`Wishlist${wishlistCount ? `, ${wishlistCount} saved` : ""}`}><Heart size={19}/><span className="header-action-label">Saved</span>{wishlistCount > 0 && <b className="header-count">{wishlistCount}</b>}</Link><ThemeToggle /><Link className="icon-button header-action account-action" href="/account" aria-label="Account"><UserCircle size={19} /><span className="header-action-label">Account</span></Link><button className="icon-button header-action bag-action" onClick={() => setCartOpen(true)} aria-label={`Open bag, ${count} items`}><ShoppingBag size={19} /><span className="header-action-label">Bag</span><b className="header-count">{count}</b></button></div>
      <div className={`mobile-menu ${menuOpen ? "is-open" : ""}`} aria-hidden={!menuOpen}>
        <nav aria-label="Mobile navigation"><Link onClick={closeMenu} href="/shop">Shop all <ArrowRight size={16} /></Link>{categories.map((category) => <Link onClick={closeMenu} key={category.slug} href={`/shop?category=${category.slug}`}>{category.name}<ArrowRight size={16} /></Link>)}<Link onClick={closeMenu} href="/about">Our point of view <ArrowRight size={16} /></Link><Link onClick={closeMenu} href="/faq">Help &amp; FAQs <ArrowRight size={16} /></Link></nav><p>Thoughtfully chosen. Made for the everyday.</p>
      </div>
    </header>
    <CartDrawer />
  </>;
}
