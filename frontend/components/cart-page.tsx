"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Minus, Plus, ShoppingBag, Trash, X } from "@phosphor-icons/react";
import { money } from "@/lib/products";
import { cartSubtotal, useMenviStore } from "@/lib/store";

export function CartPage() {
  const lines = useMenviStore((state) => state.cart);
  const setQuantity = useMenviStore((state) => state.setQuantity);
  const removeItem = useMenviStore((state) => state.removeItem);
  const coupon = useMenviStore((state) => state.coupon);
  const setCoupon = useMenviStore((state) => state.setCoupon);
  const [couponInput, setCouponInput] = useState(coupon);
  const [couponMessage, setCouponMessage] = useState("");
  const subtotal = cartSubtotal(lines);
  const discount = coupon === "MENVI10" ? Math.round(subtotal * .1) : 0;
  const shipping = subtotal === 0 || subtotal >= 999 ? 0 : 99;
  const total = subtotal - discount + shipping;
  function applyCoupon(event: React.FormEvent) {
    event.preventDefault();
    const code = couponInput.trim().toUpperCase();
    if (code === "MENVI10") { setCoupon(code); setCouponMessage("10% preview discount applied."); }
    else { setCoupon(""); setCouponMessage("That code isn’t available in this preview. Try MENVI10."); }
  }
  return <div className="site-container cart-page"><div className="page-band"><div className="breadcrumbs"><Link href="/">Home</Link><span className="breadcrumb-piece">› <span aria-current="page">Your bag</span></span></div><div className="page-heading"><div><h1>Your bag.</h1><p>Pieces you’ve picked, ready when you are.</p></div></div></div>
    {lines.length === 0 ? <div className="empty-cart"><span className="empty-icon"><ShoppingBag size={25} /></span><h2>Nothing in your bag. Yet.</h2><p>Take a look around and find something that feels like you.</p><Link href="/shop" className="button button-primary">Explore the collection <ArrowRight size={15} /></Link><Link href="/wishlist" className="continue-shopping">See your saved pieces</Link></div> : <div className="cart-layout"><div><ul className="cart-list">{lines.map((line) => <li className="cart-row" key={line.key}><Link href={`/product/${line.slug}`} className="cart-row-image"><Image src={line.image} alt={line.name} fill sizes="112px" /></Link><div className="cart-row-copy"><p>{line.color.name} · {line.size}</p><Link href={`/product/${line.slug}`}>{line.name}</Link>{line.customNote && <small>Custom idea: “{line.customNote}”</small>}<div className="cart-row-controls"><div className="quantity-stepper"><button aria-label={`Reduce ${line.name} quantity`} disabled={line.quantity <= 1} onClick={() => setQuantity(line.key, line.quantity - 1)}><Minus size={12} /></button><span>{line.quantity}</span><button aria-label={`Increase ${line.name} quantity`} onClick={() => setQuantity(line.key, line.quantity + 1)}><Plus size={12} /></button></div><button className="text-button" onClick={() => removeItem(line.key)}><Trash size={13} /> Remove</button></div></div><strong className="cart-row-price">{money(line.price * line.quantity)}</strong></li>)}</ul><Link className="continue-shopping cart-continue" href="/shop"><ArrowRight size={14} /> Keep exploring</Link></div>
        <aside className="summary-panel"><h2>Order summary</h2><div className="shipping-progress"><p>{subtotal >= 999 ? <>You’ve unlocked <strong>free shipping.</strong></> : <>Add <strong>{money(999 - subtotal)}</strong> for free shipping.</>}</p><div className="shipping-progress-track"><span style={{ width: `${Math.min(subtotal / 999 * 100,100)}%` }} /></div></div><div className="summary-row"><span>Subtotal</span><strong>{money(subtotal)}</strong></div>{discount > 0 && <div className="summary-row"><span>MENVI10 discount</span><strong>−{money(discount)}</strong></div>}<div className="summary-row"><span>Delivery</span><strong>{shipping === 0 ? "Complimentary" : money(shipping)}</strong></div><form className="coupon-form" onSubmit={applyCoupon}><label className="sr-only" htmlFor="coupon-code">Promo code</label><input id="coupon-code" value={couponInput} onChange={(event) => setCouponInput(event.target.value)} placeholder="Promo code" /><button type="submit">Apply</button></form>{couponMessage && <p className={`coupon-message ${coupon ? "success" : ""}`} role="status">{couponMessage}{coupon && <button aria-label="Remove discount" onClick={() => { setCoupon(""); setCouponInput(""); setCouponMessage(""); }}><X size={12} /></button>}</p>}<div className="summary-row summary-total"><span>Total</span><strong>{money(total)}</strong></div><Link href="/checkout" className="button button-primary">Continue to checkout <ArrowRight size={15} /></Link><p className="form-note">Secure checkout preview · No payment is taken.</p></aside></div>}
  </div>;
}
