"use client";

import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ArrowRight, Check } from "@phosphor-icons/react";
import { newsletterSchema } from "@/lib/schemas";

export function Newsletter() {
  const [done, setDone] = useState(false);
  const form = useForm<z.infer<typeof newsletterSchema>>({ resolver: zodResolver(newsletterSchema) });
  return <div className="newsletter-block"><div><p className="overline">A note from MENVI</p><h2>Good things,<br /><em>occasionally.</em></h2><p>New drops, considered styling, and first access when something special lands.</p></div>
    {done ? <p className="form-success"><Check size={18} /> You’re on the list for this preview.</p> : <form className="newsletter-form" onSubmit={form.handleSubmit(() => { setDone(true); form.reset(); })} noValidate><label className="sr-only" htmlFor="newsletter-email">Your email address</label><input id="newsletter-email" type="email" placeholder="Your email address" {...form.register("email")} aria-invalid={!!form.formState.errors.email} /><button aria-label="Join the MENVI newsletter"><ArrowRight size={17} /></button>{form.formState.errors.email && <small className="field-error">{form.formState.errors.email.message}</small>}<small className="newsletter-note">A demo signup. Your details stay in this browser.</small></form>}
  </div>;
}
