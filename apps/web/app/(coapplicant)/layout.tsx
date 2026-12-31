import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";

/** These screens get every text. The root layout sends the others only what they show. */
export default function Layout({ children }: { children: ReactNode }) {
  return <NextIntlClientProvider>{children}</NextIntlClientProvider>;
}
