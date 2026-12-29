import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";

// Bundled variable fonts (SIL OFL, see app/fonts): builds need no network access.
const sans = localFont({ src: "./fonts/geist.woff2", variable: "--font-geist-sans", weight: "100 900" });
const mono = localFont({ src: "./fonts/geist-mono.woff2", variable: "--font-geist-mono", weight: "100 900" });
const display = localFont({
  src: [
    { path: "./fonts/source-serif-4.woff2", weight: "200 900", style: "normal" },
    { path: "./fonts/source-serif-4-italic.woff2", weight: "200 900", style: "italic" },
  ],
  variable: "--font-display",
});

export const metadata: Metadata = {
  title: "QuantPair — Statistical arbitrage research",
  description: "Cointegration pairs research with FDR-controlled discovery, a custom backtester and walk-forward validation.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="dark">
      <body className={`${sans.variable} ${mono.variable} ${display.variable} min-h-screen bg-background font-sans text-foreground antialiased`}>
        {children}
      </body>
    </html>
  );
}
