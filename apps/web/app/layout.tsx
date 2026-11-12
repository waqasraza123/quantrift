import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import localFont from "next/font/local";
import { getProductConfig } from "@/config/product";
import "./globals.css";
import "./marketing.css";
import "./chart-setup.css";

const product = getProductConfig();
const inter = localFont({
  src: "./fonts/InterVariable.woff2",
  variable: "--font-inter",
  weight: "100 900",
  style: "normal",
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL(product.siteUrl),
  title: {
    default: product.name,
    template: `%s · ${product.name}`,
  },
  description: product.description,
  applicationName: product.name,
  keywords: [
    "QuantRift",
    "agentic AI",
    "AI agents",
    "quantitative finance",
    "market intelligence",
    "signal analysis",
    "evidence-based research",
    "FastAPI",
    "Next.js",
  ],
  authors: [{ name: "Waqas Raza" }],
  creator: "Waqas Raza",
  alternates: { canonical: "/" },
  openGraph: {
    type: "website",
    url: "/",
    title: product.name,
    description: product.description,
    siteName: product.name,
    images: [{ url: "/quantrift-evidence.png", width: 1672, height: 941, alt: "QuantRift evidence-based market intelligence" }],
  },
  twitter: {
    card: "summary_large_image",
    title: product.name,
    description: product.description,
    images: ["/quantrift-evidence.png"],
  },
  icons: { icon: "/icon.svg" },
};

export const viewport: Viewport = {
  colorScheme: "light",
  themeColor: "#ffffff",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return <html lang="en" className={inter.variable}><body>{children}</body></html>;
}
