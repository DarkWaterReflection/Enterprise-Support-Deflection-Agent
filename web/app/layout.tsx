import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "Support Deflection Agent",
  description:
    "AI support agent with RAG, confidence gating, and human-in-the-loop approval.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
