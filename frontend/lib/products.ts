export type Category = "T-Shirts" | "Oversized" | "Hoodies" | "Prints" | "Custom Studio";
export type Size = "S" | "M" | "L" | "XL" | "XXL";

export type Product = {
  id: string;
  slug: string;
  name: string;
  category: Category;
  price: number;
  compareAt?: number;
  description: string;
  image: string;
  gallery: string[];
  colors: { name: string; hex: string }[];
  sizes: Size[];
  fit: string;
  material: string;
  rating: number | null;
  reviewCount: number;
  inStock: number;
  badge?: string;
  customizable?: "print" | "embroidery";
  featured?: boolean;
  newArrival?: boolean;
};

const black = { name: "Obsidian", hex: "#171715" };
const chalk = { name: "Chalk", hex: "#eeece6" };
const olive = { name: "Field olive", hex: "#686b50" };
const colors = [black, chalk, { name: "Vintage charcoal", hex: "#595954" }];
const image = (id: string, width = 1000) => `https://images.unsplash.com/${id}?auto=format&fit=crop&w=${width}&q=85`;

// This fixture mirrors MENVI's current catalog where available. Additional custom-studio entries and ratings are illustrative demo data until an API supplies production records.
export const products: Product[] = [
  {
    id: "p-01", slug: "broken-theme-tee", name: "Broken Theme Tee", category: "Prints", price: 399,
    description: "A graphic tee with a front-and-back print, cut for an easy everyday fit.",
    image: "/products/unbroken-tee.jpg", gallery: ["/products/unbroken-tee.jpg", image("photo-1521572163474-6864f9cf17ab", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Relaxed fit", material: "Cotton jersey",
    rating: null, reviewCount: 0, inStock: 18, badge: "Graphic", featured: true,
  },
  {
    id: "p-02", slug: "menvi-oversized-black-tee", name: "MENVI Oversized Tee", category: "Oversized", price: 399,
    description: "The MENVI signature tee in an easy, generous silhouette.",
    image: "/products/menvi-oversized.jpg", gallery: ["/products/menvi-oversized.jpg", image("photo-1523398002811-999ca8dec234", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Oversized", material: "Cotton jersey",
    rating: null, reviewCount: 0, inStock: 24, featured: true,
  },
  {
    id: "p-03", slug: "dragon-katana-oversized-tee", name: "Dragon Katana Tee", category: "Oversized", price: 449,
    description: "A bold back graphic on the relaxed shape of an oversized tee.",
    image: image("photo-1521572163474-6864f9cf17ab"), gallery: [image("photo-1521572163474-6864f9cf17ab", 1200), image("photo-1521572163474-6864f9cf17ab", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Oversized", material: "Cotton jersey",
    rating: 4.7, reviewCount: 8, inStock: 14, badge: "Graphic", featured: true,
  },
  {
    id: "p-04", slug: "samurai-cyberpunk-tee", name: "Samurai Graphic Tee", category: "Prints", price: 429,
    description: "A statement print with a clean, easy-to-style base.",
    image: image("photo-1503342217505-b0a15ec3261c"), gallery: [image("photo-1503342217505-b0a15ec3261c", 1200), image("photo-1521572163474-6864f9cf17ab", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Regular fit", material: "Cotton jersey",
    rating: 4.8, reviewCount: 12, inStock: 11, badge: "Print", featured: true, newArrival: true,
  },
  {
    id: "p-05", slug: "love-theme-hoodie", name: "Love Theme Hoodie", category: "Hoodies", price: 799,
    description: "A graphic hoodie in a relaxed shape for cooler days.",
    image: "/products/love-hoodie.jpg", gallery: ["/products/love-hoodie.jpg", image("photo-1556821840-3a63f95609a7", 1200)],
    colors: [black, chalk, olive], sizes: ["S", "M", "L", "XL", "XXL"], fit: "Relaxed fit", material: "Cotton blend",
    rating: null, reviewCount: 0, inStock: 9, featured: true,
  },
  {
    id: "p-06", slug: "midnight-monochrome-hoodie", name: "Midnight Hoodie", category: "Hoodies", price: 899,
    description: "A simple layer with a roomy hood and everyday proportions.",
    image: image("photo-1556821840-3a63f95609a7"), gallery: [image("photo-1556821840-3a63f95609a7", 1200), image("photo-1551488831-00ddcb6c6bd3", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Relaxed fit", material: "Cotton blend",
    rating: 4.6, reviewCount: 6, inStock: 7, badge: "New", featured: true, newArrival: true,
  },
  {
    id: "p-07", slug: "daily-form-tee", name: "Daily Form Tee", category: "T-Shirts", price: 549,
    description: "A considered base layer with a balanced, regular silhouette.",
    image: image("photo-1521572163474-6864f9cf17ab"), gallery: [image("photo-1521572163474-6864f9cf17ab", 1200), image("photo-1523381210434-271e8be1f52b", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Regular fit", material: "Cotton jersey",
    rating: 4.5, reviewCount: 4, inStock: 32, newArrival: true,
  },
  {
    id: "p-08", slug: "washed-charcoal-tee", name: "Washed Charcoal Tee", category: "T-Shirts", price: 599,
    description: "A soft-looking neutral tee, easy to wear on its own or under a layer.",
    image: image("photo-1523381210434-271e8be1f52b"), gallery: [image("photo-1523381210434-271e8be1f52b", 1200), image("photo-1521572163474-6864f9cf17ab", 1200)],
    colors: [{ name: "Vintage charcoal", hex: "#595954" }, black, chalk], sizes: ["S", "M", "L", "XL", "XXL"], fit: "Regular fit", material: "Cotton jersey",
    rating: null, reviewCount: 0, inStock: 16,
  },
  {
    id: "p-09", slug: "relaxed-graphic-hoodie", name: "After Hours Hoodie", category: "Hoodies", price: 1099,
    description: "A relaxed hoodie with a graphic-led, after-dark point of view.",
    image: image("photo-1551488831-00ddcb6c6bd3"), gallery: [image("photo-1551488831-00ddcb6c6bd3", 1200), image("photo-1556821840-3a63f95609a7", 1200)],
    colors: [black, olive], sizes: ["S", "M", "L", "XL", "XXL"], fit: "Oversized", material: "Cotton blend",
    rating: 4.9, reviewCount: 17, inStock: 4, badge: "Few left",
  },
  {
    id: "p-10", slug: "custom-print-studio-tee", name: "Your Print Tee", category: "Custom Studio", price: 849,
    description: "Start with a MENVI tee and add a print idea of your own.",
    image: image("photo-1521572163474-6864f9cf17ab"), gallery: [image("photo-1521572163474-6864f9cf17ab", 1200), image("photo-1521572163474-6864f9cf17ab", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Your choice", material: "Cotton jersey",
    rating: null, reviewCount: 0, inStock: 20, customizable: "print", badge: "Make it yours",
  },
  {
    id: "p-11", slug: "embroidered-crest-hoodie", name: "Your Embroidered Hoodie", category: "Custom Studio", price: 1499,
    description: "Choose an embroidered detail to make this hoodie your own.",
    image: image("photo-1556821840-3a63f95609a7"), gallery: [image("photo-1556821840-3a63f95609a7", 1200), image("photo-1551488831-00ddcb6c6bd3", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Relaxed fit", material: "Cotton blend",
    rating: null, reviewCount: 0, inStock: 12, customizable: "embroidery", badge: "Make it yours",
  },
  {
    id: "p-12", slug: "studio-embroidered-tee", name: "Studio Embroidered Tee", category: "Custom Studio", price: 999,
    description: "A clean everyday tee, finished with a small embroidered detail.",
    image: image("photo-1503342217505-b0a15ec3261c"), gallery: [image("photo-1503342217505-b0a15ec3261c", 1200), image("photo-1523381210434-271e8be1f52b", 1200)],
    colors, sizes: ["S", "M", "L", "XL", "XXL"], fit: "Regular fit", material: "Cotton jersey",
    rating: null, reviewCount: 0, inStock: 10, customizable: "embroidery", newArrival: true,
  },
];

export const categories: { name: Category; slug: string; count: number; image: string; note: string }[] = [
  { name: "T-Shirts", slug: "t-shirts", count: 2, image: image("photo-1521572163474-6864f9cf17ab", 1200), note: "The everyday, considered." },
  { name: "Oversized", slug: "oversized", count: 2, image: image("photo-1523398002811-999ca8dec234", 1200), note: "Room to move." },
  { name: "Hoodies", slug: "hoodies", count: 3, image: image("photo-1556821840-3a63f95609a7", 1200), note: "Your next good layer." },
  { name: "Prints", slug: "prints", count: 2, image: image("photo-1521572163474-6864f9cf17ab", 1200), note: "Made to make a point." },
  { name: "Custom Studio", slug: "custom-studio", count: 3, image: image("photo-1523381210434-271e8be1f52b", 1200), note: "Make it unmistakably yours." },
];

export const money = (amount: number) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(amount);
export const findProduct = (slug: string) => products.find((product) => product.slug === slug);
