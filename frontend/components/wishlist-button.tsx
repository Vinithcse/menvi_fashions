"use client";

import { Heart } from "@phosphor-icons/react";
import { useMenviStore } from "@/lib/store";

export function WishlistButton({ productId, label = "Save to wishlist", className = "" }: { productId: string; label?: string; className?: string }) {
  const saved = useMenviStore((state) => state.wishlist.includes(productId));
  const toggle = useMenviStore((state) => state.toggleWishlist);
  return <button className={`icon-button wishlist-toggle ${saved ? "is-saved" : ""} ${className}`} type="button" aria-label={saved ? "Remove from wishlist" : label} aria-pressed={saved} onClick={(event) => { event.preventDefault(); event.stopPropagation(); toggle(productId); }}>
    <Heart size={19} weight={saved ? "fill" : "regular"} />
  </button>;
}
