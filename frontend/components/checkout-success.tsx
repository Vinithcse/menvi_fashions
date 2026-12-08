"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Check, Package, ShieldCheck } from "@phosphor-icons/react";

export function CheckoutSuccess({ reference }: { reference?: string }) {
  const [order, setOrder] = useState<{ reference: string; customer?: { fullName: string } } | null>(null);
  useEffect(() => {
    try {
      const value = localStorage.getItem("menvi-last-order");
      if (value) {
        // eslint-disable-next-line react-hooks/set-state-in-effect -- restore browser-only preview order.
        setOrder(JSON.parse(value));
      }
    } catch {
      setOrder(null);
    }
  }, []);
  return <div className="order-success"><span className="order-success-icon"><Check size={26} weight="bold" /></span><p className="overline">PREVIEW ORDER COMPLETE</p><h1>Thank you{order?.customer?.fullName ? `, ${order.customer.fullName.split(" ")[0]}` : ""}.</h1><p>This is a sample order confirmation. No payment was taken and no live order was sent to MENVI.</p>{reference && <div className="preview-reference"><Package size={16} /><span>Preview reference <strong>{reference}</strong></span></div>}<div className="inline-notice"><ShieldCheck size={16} /><span>In a connected store, shipping updates and your full order history would appear in your MENVI account.</span></div><Link href="/shop" className="button button-primary">Continue exploring</Link></div>;
}
