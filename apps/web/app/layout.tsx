import type { Metadata, Viewport } from "next";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getMessages } from "next-intl/server";
import type { ReactNode } from "react";
import "@/styles/globals.css";

export const metadata: Metadata = {
  title: "Credivision AI (demo)",
  description: "Demo only. Not a lending service.",
  robots: { index: false, follow: false },
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default async function RootLayout({ children }: { children: ReactNode }) {
  const [locale, { common, crash }] = await Promise.all([getLocale(), getMessages()]);
  return (
    <html lang={locale}>
      <body>
        {/* All that error.tsx needs. Staff pages would otherwise carry 60 KB of unused Hindi. */}
        <NextIntlClientProvider messages={{ common, crash }}>{children}</NextIntlClientProvider>
      </body>
    </html>
  );
}
