import type { Metadata, Viewport } from "next";
import "./globals.css";
import { StoreProvider } from "@/components/store-provider";
import { Header } from "@/components/header";
import { Footer } from "@/components/footer";

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL;
export const metadata: Metadata = {
  metadataBase: new URL(siteUrl ?? "http://localhost:3000"),
  title: { default: "MENVI Fashions — Good clothes. Better days.", template: "%s | MENVI Fashions" },
  description: "Considered menswear for the everyday. Discover tees, hoodies, graphic pieces and the MENVI Custom Studio.",
  applicationName: "MENVI Fashions",
  openGraph: { type: "website", siteName: "MENVI Fashions", title: "MENVI Fashions — Good clothes. Better days.", description: "Considered menswear for the everyday.", images: ["/brand/menvi-monogram.png"] },
  twitter: { card: "summary_large_image", title: "MENVI Fashions", description: "Considered menswear for the everyday.", images: ["/brand/menvi-monogram.png"] },
  robots: { index: true, follow: true },
};
export const viewport: Viewport = { themeColor: [{ media: "(prefers-color-scheme: light)", color: "#faf9f6" }, { media: "(prefers-color-scheme: dark)", color: "#131311" }], colorScheme: "light dark" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" suppressHydrationWarning><body id="top"><StoreProvider><a href="#main" className="skip-link">Skip to content</a><Header /><main id="main">{children}</main><Footer /></StoreProvider></body></html>;
}
