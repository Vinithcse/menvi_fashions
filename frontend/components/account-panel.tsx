"use client";

import Link from "next/link";
import Image from "next/image";
import { useEffect, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ArrowRight, Heart, Package, SignOut, UserCircle } from "@phosphor-icons/react";
import { loginSchema, registerSchema } from "@/lib/schemas";
import { money } from "@/lib/products";
import { useMenviStore } from "@/lib/store";

type Profile = { name: string; email: string; phone: string; address?: string; passwordHash: string };
type StoredOrder = { reference: string; placedAt: string; total: number; lines: { name: string; quantity: number; size: string }[]; payment: string };

async function passwordHash(value: string) {
  const bytes = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function AccountPanel() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [orders, setOrders] = useState<StoredOrder[]>([]);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [notice, setNotice] = useState("");
  const wishlist = useMenviStore((state) => state.wishlist);
  const hydrated = useMenviStore((state) => state.hydrated);
  const login = useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema) });
  const register = useForm<z.infer<typeof registerSchema>>({ resolver: zodResolver(registerSchema) });
  useEffect(() => {
    try {
      const saved = localStorage.getItem("menvi-account");
      if (saved) {
        // eslint-disable-next-line react-hooks/set-state-in-effect -- restore browser-only preview account.
        setProfile(JSON.parse(saved));
      }
      setOrders(JSON.parse(localStorage.getItem("menvi-orders") ?? "[]"));
    } catch {
      setProfile(null);
      setOrders([]);
    }
  }, []);
  async function signUp(values: z.infer<typeof registerSchema>) {
    const customer: Profile = { name: values.name, email: values.email.toLowerCase(), phone: values.phone, passwordHash: await passwordHash(values.password) };
    localStorage.setItem("menvi-account", JSON.stringify(customer)); setProfile(customer); setNotice("Your preview account is ready."); register.reset();
  }
  async function signIn(values: z.infer<typeof loginSchema>) {
    const saved = localStorage.getItem("menvi-account");
    if (!saved) { setNotice("Create a preview account on this browser first."); return; }
    const customer = JSON.parse(saved) as Profile;
    if (customer.phone !== values.phone || customer.passwordHash !== await passwordHash(values.password)) { setNotice("That mobile number and password don’t match this browser’s preview account."); return; }
    setProfile(customer); setNotice("You’re signed in to this preview."); login.reset();
  }
  if (!hydrated) return <div className="account-state-skeleton" aria-label="Loading account" />;
  if (profile) return <div className="account-dashboard"><div className="account-welcome"><p className="overline">YOUR MENVI ACCOUNT</p><h2>Hello, {profile.name.split(" ")[0]}.</h2><p>{profile.email} · +91 {profile.phone}</p><button className="text-link" onClick={() => { setProfile(null); setNotice("You’re signed out of this browser preview."); }}><SignOut size={14} /> Sign out</button></div><div className="account-dashboard-grid"><section className="account-info-panel"><div className="account-panel-heading"><Package size={19} /><h3>Your orders</h3></div>{orders.length ? <ul className="account-orders">{orders.map((order) => <li key={order.reference}><span><strong>{order.reference}</strong><small>{new Date(order.placedAt).toLocaleDateString("en-IN")} · {order.lines.reduce((sum,line)=>sum+line.quantity,0)} items</small></span><strong>{money(order.total)}</strong></li>)}</ul> : <div className="account-empty"><p>Your order history will find its home here.</p><Link href="/shop" className="text-link">Find something good <ArrowRight size={14} /></Link></div>}</section><section className="account-info-panel"><div className="account-panel-heading"><Heart size={19} /><h3>Saved pieces</h3><span>{wishlist.length}</span></div>{wishlist.length ? <Link className="text-link" href="/wishlist">See your saved pieces <ArrowRight size={14} /></Link> : <div className="account-empty"><p>Save the pieces you want to come back to.</p><Link href="/shop" className="text-link">Browse the collection <ArrowRight size={14} /></Link></div>}</section><section className="account-info-panel address-panel"><div className="account-panel-heading"><UserCircle size={19} /><h3>Saved address</h3></div><AddressEditor profile={profile} onSave={(address) => { const updated = { ...profile, address }; setProfile(updated); localStorage.setItem("menvi-account", JSON.stringify(updated)); setNotice("Your address has been saved in this browser."); }} /></section></div><p className="form-note">Your preview account and orders are stored in this browser only. This is not a secure production account.</p>{notice && <p className="form-success" role="status">{notice}</p>}</div>;
  return <div className="account-layout"><section className="account-form-panel"><div className="account-switch" role="tablist" aria-label="Account access"><button role="tab" aria-selected={mode === "login"} onClick={() => { setMode("login"); setNotice(""); }}>Sign in</button><button role="tab" aria-selected={mode === "register"} onClick={() => { setMode("register"); setNotice(""); }}>Create an account</button></div>{mode === "login" ? <><h2>Welcome back.</h2><p>Sign in to this browser’s preview account.</p><form onSubmit={login.handleSubmit(signIn)} noValidate><Field name="phone" label="Mobile number" type="tel" placeholder="10-digit mobile number" register={login.register} error={login.formState.errors.phone?.message} /><Field name="password" label="Password" type="password" register={login.register} error={login.formState.errors.password?.message} /><button className="button button-primary" style={{ width: "100%" }}>Sign in <ArrowRight size={15} /></button></form></> : <><h2>Make it yours.</h2><p>Create a local preview account. No account is sent to a server.</p><form onSubmit={register.handleSubmit(signUp)} noValidate><Field name="name" label="Your name" register={register.register} error={register.formState.errors.name?.message} /><Field name="email" label="Email address" type="email" register={register.register} error={register.formState.errors.email?.message} /><Field name="phone" label="Mobile number" type="tel" placeholder="10-digit mobile number" register={register.register} error={register.formState.errors.phone?.message} /><Field name="password" label="Password" type="password" register={register.register} error={register.formState.errors.password?.message} /><button className="button button-primary" style={{ width: "100%" }}>Create preview account <ArrowRight size={15} /></button></form></>}{notice && <p className="field-error" role="status">{notice}</p>}<div className="inline-notice"><UserCircle size={16} /><span>This account is for the local storefront preview. A live store needs a secure account API.</span></div></section><aside className="account-promise"><Image src="/brand/menvi-monogram.png" alt="MENVI Fashions monogram" width={170} height={115} /><h2>A little more personal.</h2><p>Keep your saved pieces close and see preview orders from one place. Your information stays in this browser.</p></aside></div>;
}

function Field({ name, label, type = "text", placeholder, register, error }: { name: string; label: string; type?: string; placeholder?: string; register: (name: never) => object; error?: string }) {
  return <div className="form-field"><label htmlFor={`account-${name}`}>{label}</label><input id={`account-${name}`} type={type} placeholder={placeholder} aria-invalid={!!error} {...register(name as never)} />{error && <small className="field-error">{error}</small>}</div>;
}

function AddressEditor({ profile, onSave }: { profile: Profile; onSave: (address: string) => void }) {
  const [value, setValue] = useState(profile.address ?? "");
  const [editing, setEditing] = useState(!profile.address);
  return editing ? <form onSubmit={(event) => { event.preventDefault(); if (value.trim().length > 8) { onSave(value.trim()); setEditing(false); } }}><label className="form-field"><span className="sr-only">Saved delivery address</span><textarea required minLength={9} value={value} onChange={(event) => setValue(event.target.value)} placeholder="House, street, area, city and PIN code" /></label><button className="button button-secondary button-sm">Save address</button></form> : <><p className="saved-address">{profile.address}</p><button className="text-link" onClick={() => setEditing(true)}>Edit address <ArrowRight size={13} /></button></>;
}
