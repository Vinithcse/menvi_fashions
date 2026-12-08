import type { Metadata } from "next";
import { CheckoutSuccess } from "@/components/checkout-success";

export const metadata: Metadata = { title: "Order preview", robots: { index: false, follow: false } };
export default async function CheckoutSuccessPage({ searchParams }: { searchParams: Promise<{ reference?: string }> }) { const { reference } = await searchParams; return <CheckoutSuccess reference={reference} />; }
