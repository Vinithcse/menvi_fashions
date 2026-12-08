import type { Metadata } from "next";
import { FaqPage } from "@/components/editorial-pages";
export const metadata: Metadata = { title: "Help & FAQs", description: "Answers about shipping, exchanges, fit and custom orders." };
export default function Faq(){return <FaqPage/>}
