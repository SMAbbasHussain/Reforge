import type { Metadata } from "next";
import type { ReactNode } from "react";

import "@fontsource-variable/manrope";
import "@fontsource-variable/outfit";
import "@fontsource/cormorant-garamond/latin-600.css";
import "@fontsource/cormorant-garamond/latin-600-italic.css";
import "./globals.css";
import "./coven.css";
import "./planning.css";
import "./build.css";
import "./explorer.css";
import "./auth.css";
import "./refinement.css";

export const metadata: Metadata = {
  title: "Reforge",
  description:
    "Compose working applications from existing software under your approval.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
