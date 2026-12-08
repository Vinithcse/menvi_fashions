import type { Metadata } from "next";
import { AboutPage } from "@/components/editorial-pages";
export const metadata: Metadata = { title: "Our Point of View", description: "Everyday menswear, expressive graphics and pieces made personal." };
export default function About(){return <AboutPage/>}
