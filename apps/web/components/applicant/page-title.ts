import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import type messages from "@/messages/en.json";

/** Each page names itself in the reader's language (WCAG 2.4.2). */
export async function pageTitle(page: keyof (typeof messages)["titles"]): Promise<Metadata> {
  const t = await getTranslations("titles");
  return { title: `${t(page)} | Credivision AI (demo)` };
}
