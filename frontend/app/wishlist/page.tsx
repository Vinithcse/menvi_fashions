import type { Metadata } from "next";
import { WishlistPage } from "@/components/editorial-pages";
export const metadata: Metadata = { title: "Saved Pieces", description: "Your saved MENVI Fashions pieces." };
export default function Wishlist(){return <WishlistPage/>}
