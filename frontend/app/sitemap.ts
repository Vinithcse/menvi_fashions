import type { MetadataRoute } from "next";

export default function sitemap(): MetadataRoute.Sitemap {
  const base = process.env.NEXT_PUBLIC_SITE_URL;
  if (!base) return [];
  const routes = ["", "/shop", "/about", "/contact", "/faq", "/shipping-returns", "/privacy"];
  return routes.map((route) => ({ url: new URL(route, base).toString(), lastModified: new Date(), changeFrequency: route === "" ? "daily" : "monthly", priority: route === "" ? 1 : route === "/shop" ? 0.9 : 0.5 }));
}
