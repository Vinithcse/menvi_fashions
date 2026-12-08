import type { Metadata } from "next";
import { ShippingPage } from "@/components/editorial-pages";
export const metadata: Metadata = { title: "Shipping & Returns", description: "MENVI shipping charges and size exchange information." };
export default function Shipping(){return <ShippingPage/>}
