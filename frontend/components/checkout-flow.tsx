"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { ArrowLeft, ArrowRight, CreditCard, ShieldCheck, Truck } from "@phosphor-icons/react";
import { money } from "@/lib/products";
import { cartSubtotal, useMenviStore } from "@/lib/store";
import { shippingSchema, type ShippingValues } from "@/lib/schemas";

export function CheckoutFlow() {
  const router = useRouter();
  const lines = useMenviStore((state) => state.cart);
  const coupon = useMenviStore((state) => state.coupon);
  const clearCart = useMenviStore((state) => state.clearCart);
  const [step, setStep] = useState(1);
  const [payment, setPayment] = useState<"cod" | "upi" | "card">("upi");
  const [formError, setFormError] = useState("");
  const subtotal = cartSubtotal(lines);
  const discount = coupon === "MENVI10" ? Math.round(subtotal * .1) : 0;
  const shipping = subtotal === 0 || subtotal >= 999 ? 0 : 99;
  const total = subtotal - discount + shipping;
  const form = useForm<ShippingValues>({ resolver: zodResolver(shippingSchema), defaultValues: { fullName: "", email: "", phone: "", address: "", city: "", state: "", pincode: "", addressType: "Home" } });
  const field = (name: keyof ShippingValues, label: string, props: { type?: string; placeholder?: string; full?: boolean } = {}) => <div className={`form-field ${props.full ? "full" : ""}`}><label htmlFor={name}>{label}</label><input id={name} type={props.type ?? "text"} placeholder={props.placeholder} aria-invalid={!!form.formState.errors[name]} {...form.register(name)} />{form.formState.errors[name] && <small className="field-error">{form.formState.errors[name]?.message}</small>}</div>;

  async function nextStep() {
    setFormError("");
    if (step === 1 && !(await form.trigger())) return;
    if (step < 3) setStep(step + 1);
    else form.handleSubmit(() => {
      const reference = `MV${Date.now().toString().slice(-8)}`;
      const order = { reference, placedAt: new Date().toISOString(), customer: form.getValues(), payment, lines, subtotal, discount, shipping, total };
      try { localStorage.setItem("menvi-last-order", JSON.stringify(order)); const orders = JSON.parse(localStorage.getItem("menvi-orders") ?? "[]") as typeof order[]; localStorage.setItem("menvi-orders", JSON.stringify([order, ...orders])); }
      catch { setFormError("We couldn’t save this demo order in your browser. Check available storage and try again."); return; }
      clearCart();
      router.push(`/checkout/success?reference=${reference}`);
    })();
  }

  if (!lines.length) return <div className="empty-cart"><span className="empty-icon"><Truck size={24} /></span><h2>Your bag is empty.</h2><p>Add a piece before heading to checkout.</p><Link className="button button-primary" href="/shop">Explore the collection <ArrowRight size={15} /></Link></div>;

  return <div className="site-container checkout-page"><div className="page-band"><div className="breadcrumbs"><Link href="/">Home</Link><span className="breadcrumb-piece">› <Link href="/cart">Your bag</Link></span><span className="breadcrumb-piece">› <span>Checkout</span></span></div><div className="page-heading"><div><h1>Checkout.</h1><p>A few details and these pieces are on their way in this preview.</p></div></div></div>
    <div className="checkout-layout"><div className="checkout-main"><div className="checkout-steps" aria-label="Checkout steps">{["Delivery", "Payment", "Review"].map((label, index) => <span key={label} aria-current={step === index + 1 ? "step" : undefined}>{index + 1} · {label}</span>)}</div>
      <div className="inline-notice"><ShieldCheck size={17} /><span>This is a checkout preview. It won’t charge a payment method or create a live order.</span></div>
      {step === 1 && <section aria-labelledby="delivery-title"><h2 id="delivery-title">Where should we send it?</h2><p>Delivery in India · enter a 10-digit mobile number.</p><div className="form-grid">{field("fullName","Full name",{full:true})}{field("email","Email address",{type:"email"})}{field("phone","Mobile number",{type:"tel",placeholder:"10-digit mobile number"})}{field("address","House, street and area",{full:true})}{field("city","City")}{field("state","State")}{field("pincode","PIN code",{type:"text",placeholder:"6-digit PIN code"})}<div className="form-field"><label htmlFor="addressType">Address type</label><select id="addressType" {...form.register("addressType")}><option>Home</option><option>Work</option><option>Other</option></select></div></div></section>}
      {step === 2 && <section aria-labelledby="payment-title"><h2 id="payment-title">How would you like to pay?</h2><p>Choose a preview option. No payment will be collected.</p><label className="payment-choice"><input type="radio" name="payment" value="upi" checked={payment === "upi"} onChange={() => setPayment("upi")} /><CreditCard size={19} /><span>UPI<small>Payment experience preview</small></span></label><label className="payment-choice"><input type="radio" name="payment" value="card" checked={payment === "card"} onChange={() => setPayment("card")} /><CreditCard size={19} /><span>Card<small>Payment provider placeholder is not connected</small></span></label><label className="payment-choice"><input type="radio" name="payment" value="cod" checked={payment === "cod"} onChange={() => setPayment("cod")} /><Truck size={19} /><span>Cash on delivery<small>Preview only · no order will be sent</small></span></label><div className="inline-notice"><ShieldCheck size={16} /><span>Live UPI, card and COD payment processing requires a connected commerce backend.</span></div></section>}
      {step === 3 && <section aria-labelledby="review-title"><h2 id="review-title">Take one last look.</h2><p>Check your delivery details and pieces.</p><div className="review-address">{form.getValues("fullName")}<br />{form.getValues("address")}<br />{form.getValues("city")}, {form.getValues("state")} {form.getValues("pincode")}<br />+91 {form.getValues("phone")} · {form.getValues("email")}</div><div className="review-address" style={{ marginTop: 11 }}>Payment preview: {payment === "upi" ? "UPI" : payment === "card" ? "Card" : "Cash on delivery"}</div><ul className="review-items">{lines.map((line) => <li key={line.key}><span>{line.quantity} × {line.name} · {line.size}</span><strong>{money(line.quantity * line.price)}</strong></li>)}</ul></section>}
      {formError && <p className="field-error" role="alert">{formError}</p>}
      <div className="checkout-actions"><button className="button button-secondary" onClick={() => step === 1 ? router.push("/cart") : setStep(step - 1)}><ArrowLeft size={14} /> {step === 1 ? "Back to bag" : "Back"}</button><button className="button button-primary" onClick={nextStep}>{step === 3 ? "Place preview order" : "Continue"} <ArrowRight size={14} /></button></div>
    </div><aside className="summary-panel"><h2>Your pieces</h2>{lines.map((line) => <div className="summary-row" key={line.key}><span>{line.quantity} × {line.name}</span><strong>{money(line.quantity * line.price)}</strong></div>)}<div className="summary-row"><span>Subtotal</span><strong>{money(subtotal)}</strong></div>{discount > 0 && <div className="summary-row"><span>MENVI10 discount</span><strong>−{money(discount)}</strong></div>}<div className="summary-row"><span>Delivery</span><strong>{shipping ? money(shipping) : "Complimentary"}</strong></div><div className="summary-row summary-total"><span>Total</span><strong>{money(total)}</strong></div><p className="form-note">Prices are shown in Indian rupees. No payment is taken here.</p></aside></div>
  </div>;
}
