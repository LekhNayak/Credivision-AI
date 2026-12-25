import type { components } from "@/lib/api/schema";

export type Language = components["schemas"]["Language"];
export type Locale = "en" | "hi" | "mr";

export const LOCALE_COOKIE = "cv_locale";
export const LANGUAGES: { language: Language; locale: Locale; name: string }[] = [
  { language: "en-IN", locale: "en", name: "English" },
  { language: "hi-IN", locale: "hi", name: "हिन्दी" },
  { language: "mr-IN", locale: "mr", name: "मराठी" },
];

export function localeOf(value: string | undefined): Locale {
  return LANGUAGES.find((l) => l.locale === value || l.language === value)?.locale ?? "en";
}

/** The page reads this cookie on the server. Refresh the router after changing it. */
export function saveLocale(locale: Locale): void {
  document.cookie = `${LOCALE_COOKIE}=${locale}; path=/; max-age=31536000; samesite=lax`;
}
