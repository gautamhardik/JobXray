import type { Metadata, Viewport } from "next";
import { Archivo, IBM_Plex_Mono } from "next/font/google";
import { connection } from "next/server";
import "./globals.css";

import Effects from "@/components/Effects";
import Footer from "@/components/Footer";
import Nav from "@/components/Nav";
import SceneHost from "@/components/scene/SceneHost";

// One family for everything that is said, pressed narrow and heavy for headlines; a typewriter face for the evidence.
const archivo = Archivo({ variable: "--font-archivo", subsets: ["latin"], axes: ["wdth"] });
const plexMono = IBM_Plex_Mono({ variable: "--font-plex-mono", subsets: ["latin"], weight: ["400", "500", "600"] });

const description = "Check a job or internship offer before you pay, apply, or share anything.";

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL ?? (process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : "http://localhost:3000")),
  title: { default: "JobXray: X-ray the job before you apply", template: "%s · JobXray" },
  description,
  openGraph: { title: "JobXray", description, type: "website", siteName: "JobXray" },
  twitter: { card: "summary_large_image", title: "JobXray", description },
};

export const viewport: Viewport = { themeColor: "#e3d6fe", colorScheme: "light" };

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  await connection(); // rendered per request, so every script carries that request's one-time code (middleware.ts)
  return (
    <html lang="en" className={`${archivo.variable} ${plexMono.variable}`}>
      <body>
        <a className="skip" href="#main">
          Skip to content
        </a>
        <SceneHost />
        <Nav />
        {children}
        <Footer />
        <Effects />
      </body>
    </html>
  );
}
