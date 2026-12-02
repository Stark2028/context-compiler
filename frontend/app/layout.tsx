import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Header } from "../components/header";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Context Compiler · Evidence under budget", template: "%s · Context Compiler" },
  description: "Compile documents into cited, recoverable context for AI agents.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en" suppressHydrationWarning><body><a className="skip" href="#main">Skip to content</a><Header />{children}</body></html>;
}
