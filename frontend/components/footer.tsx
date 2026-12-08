"use client";

import Link from "next/link";
import { ArrowUpRight } from "@phosphor-icons/react";
import { Newsletter } from "@/components/newsletter";

export function Footer() {
  return <footer className="site-footer">
    <div className="footer-top"><Newsletter /></div>
    <div className="footer-main">
      <div className="footer-brand"><Link className="wordmark footer-wordmark" href="/"><span>MENVI</span><i>.</i><small>FASHIONS</small></Link><p>A considered rotation<br />for the way you move.</p><Link className="footer-social" href="https://instagram.com" target="_blank" rel="noreferrer">Instagram <ArrowUpRight size={14} /></Link></div>
      <div className="footer-col"><h3>Explore</h3><Link href="/shop">Shop everything</Link><Link href="/shop?sort=newest">New arrivals</Link><Link href="/shop?category=custom-studio">Custom studio</Link><Link href="/about">Our point of view</Link></div>
      <div className="footer-col"><h3>We can help</h3><Link href="/faq">Frequently asked questions</Link><Link href="/shipping-returns">Shipping &amp; returns</Link><Link href="/contact">Contact us</Link><Link href="/account">Your account</Link></div>
      <div className="footer-col"><h3>Good to know</h3><Link href="/privacy">Privacy &amp; data</Link><Link href="/cart">Your bag</Link><Link href="/wishlist">Your saved pieces</Link></div>
    </div>
    <div className="footer-bottom"><span>© {new Date().getFullYear()} MENVI FASHIONS</span><span>Designed for the everyday</span><Link href="#top">Back to top ↑</Link></div>
  </footer>;
}
