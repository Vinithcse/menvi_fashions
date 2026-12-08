"use client";

import Link from "next/link";
import Image from "next/image";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { ArrowRight, Minus, Plus, ShoppingBag, Trash, X } from "@phosphor-icons/react";
import { money } from "@/lib/products";
import { cartCount, cartSubtotal, useMenviStore } from "@/lib/store";

export function CartDrawer() {
  const open = useMenviStore((state) => state.cartOpen);
  const setOpen = useMenviStore((state) => state.setCartOpen);
  const lines = useMenviStore((state) => state.cart);
  const setQuantity = useMenviStore((state) => state.setQuantity);
  const removeItem = useMenviStore((state) => state.removeItem);
  const subtotal = cartSubtotal(lines);
  const freeShippingLeft = Math.max(999 - subtotal, 0);

  return <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="dialog-overlay" />
      <DialogPrimitive.Content className="cart-drawer" aria-describedby="cart-drawer-description">
        <div className="drawer-head"><div><DialogPrimitive.Title className="drawer-title">Your bag <span>({cartCount(lines)})</span></DialogPrimitive.Title><DialogPrimitive.Description id="cart-drawer-description" className="sr-only">Shopping bag contents and subtotal</DialogPrimitive.Description></div><DialogPrimitive.Close className="icon-button" aria-label="Close bag"><X size={20} /></DialogPrimitive.Close></div>
        {lines.length > 0 && <div className="shipping-progress"><p>{freeShippingLeft > 0 ? <>You’re <strong>{money(freeShippingLeft)}</strong> away from free shipping.</> : <>You’ve unlocked <strong>free shipping.</strong></>}</p><div className="shipping-progress-track"><span style={{ width: `${Math.min((subtotal / 999) * 100, 100)}%` }} /></div></div>}
        {lines.length === 0 ? <div className="drawer-empty"><span className="empty-icon"><ShoppingBag size={25} /></span><h3>Your bag is waiting.</h3><p>Find something that feels like you.</p><DialogPrimitive.Close asChild><Link className="button button-primary" href="/shop">Explore the collection <ArrowRight size={15} /></Link></DialogPrimitive.Close></div> : <>
          <ul className="drawer-lines">
            {lines.map((line) => <li className="drawer-line" key={line.key}>
              <Link href={`/product/${line.slug}`} onClick={() => setOpen(false)} className="drawer-line-image"><Image src={line.image} alt={line.name} fill sizes="96px" /></Link>
              <div className="drawer-line-details"><div className="drawer-line-top"><Link href={`/product/${line.slug}`} onClick={() => setOpen(false)}>{line.name}</Link><strong>{money(line.price * line.quantity)}</strong></div><p>{line.color.name} · {line.size}{line.customNote ? ` · “${line.customNote}”` : ""}</p><div className="drawer-line-bottom"><div className="quantity-stepper"><button aria-label="Reduce quantity" onClick={() => setQuantity(line.key, line.quantity - 1)}><Minus size={12} /></button><span>{line.quantity}</span><button aria-label="Increase quantity" onClick={() => setQuantity(line.key, line.quantity + 1)}><Plus size={12} /></button></div><button className="text-button" onClick={() => removeItem(line.key)}><Trash size={14} /> Remove</button></div></div>
            </li>)}
          </ul>
          <div className="drawer-summary"><div><span>Subtotal</span><strong>{money(subtotal)}</strong></div><p>Taxes and delivery are calculated at checkout.</p><Link className="button button-primary checkout-link" href="/checkout" onClick={() => setOpen(false)}>Continue to checkout <ArrowRight size={15} /></Link><Link className="continue-shopping" href="/cart" onClick={() => setOpen(false)}>View full bag</Link></div>
        </>}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  </DialogPrimitive.Root>;
}
