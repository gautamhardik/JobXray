import type { NextConfig } from "next";

// A public build with no API address would quietly call localhost from every visitor's browser.
if (process.env.VERCEL && process.env.VERCEL_ENV === "production" && !process.env.NEXT_PUBLIC_API_URL) {
  throw new Error("Set NEXT_PUBLIC_API_URL to the address of the JobXray API before building.");
}

const nextConfig: NextConfig = {
  output: process.env.STANDALONE === "1" ? "standalone" : undefined, // for the Docker image
  poweredByHeader: false,
  images: { unoptimized: true }, // no server-side image processing: it is not used, so it is not exposed
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
          { key: "Strict-Transport-Security", value: "max-age=31536000" },
        ],
      },
    ];
  },
};

export default nextConfig;
