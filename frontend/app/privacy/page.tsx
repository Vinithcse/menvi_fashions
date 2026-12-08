import type { Metadata } from "next";
import { PrivacyPage } from "@/components/editorial-pages";
export const metadata: Metadata = { title: "Privacy", description: "How the MENVI storefront preview handles your information." };
export default function Privacy(){return <PrivacyPage/>}
