import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import type { Product, Size } from "@/lib/products";

export type CartLine = {
  key: string;
  productId: string;
  slug: string;
  name: string;
  image: string;
  price: number;
  size: Size;
  color: { name: string; hex: string };
  quantity: number;
  customNote?: string;
};

type MenviStore = {
  hydrated: boolean;
  cartOpen: boolean;
  cart: CartLine[];
  wishlist: string[];
  coupon: string;
  toast: string | null;
  setHydrated: () => void;
  setCartOpen: (open: boolean) => void;
  addItem: (product: Product, size: Size, colorIndex: number, customNote?: string, quantity?: number) => void;
  setQuantity: (key: string, quantity: number) => void;
  removeItem: (key: string) => void;
  toggleWishlist: (productId: string) => void;
  clearCart: () => void;
  setCoupon: (coupon: string) => void;
  clearToast: () => void;
};

export const useMenviStore = create<MenviStore>()(persist(
  (set) => ({
    hydrated: false,
    cartOpen: false,
    cart: [],
    wishlist: [],
    coupon: "",
    toast: null,
    setHydrated: () => set({ hydrated: true }),
    setCartOpen: (cartOpen) => set({ cartOpen }),
    addItem: (product, size, colorIndex, customNote, quantity = 1) => set((state) => {
      const color = product.colors[colorIndex] ?? product.colors[0];
      const key = [product.id, size, color.name, customNote?.trim() ?? ""].join(":");
      const current = state.cart.find((line) => line.key === key);
      return { toast: `${product.name} added to your bag.`, cart: current ? state.cart.map((line) => line.key === key ? { ...line, quantity: Math.min(line.quantity + quantity, Math.min(product.inStock, 10)) } : line) : [...state.cart, {
        key, productId: product.id, slug: product.slug, name: product.name, image: product.image,
        price: product.price, size, color, quantity: Math.min(quantity, Math.min(product.inStock, 10)), customNote: customNote?.trim() || undefined,
      }] };
    }),
    setQuantity: (key, quantity) => set((state) => ({ cart: quantity <= 0 ? state.cart.filter((line) => line.key !== key) : state.cart.map((line) => line.key === key ? { ...line, quantity: Math.min(quantity, 10) } : line) })),
    removeItem: (key) => set((state) => ({ cart: state.cart.filter((line) => line.key !== key) })),
    toggleWishlist: (productId) => set((state) => {
      const saved = state.wishlist.includes(productId);
      return { wishlist: saved ? state.wishlist.filter((id) => id !== productId) : [...state.wishlist, productId], toast: saved ? "Removed from your saved pieces." : "Saved for later." };
    }),
    clearCart: () => set({ cart: [], coupon: "" }),
    setCoupon: (coupon) => set({ coupon }),
    clearToast: () => set({ toast: null }),
  }),
  { name: "menvi-storefront-v1", storage: createJSONStorage(() => localStorage), partialize: (state) => ({ cart: state.cart, wishlist: state.wishlist, coupon: state.coupon }) as MenviStore },
));

export const cartCount = (lines: CartLine[]) => lines.reduce((count, line) => count + line.quantity, 0);
export const cartSubtotal = (lines: CartLine[]) => lines.reduce((sum, line) => sum + line.price * line.quantity, 0);
