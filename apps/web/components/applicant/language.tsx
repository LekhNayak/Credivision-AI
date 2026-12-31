"use client";

import { Languages } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { type Language, LANGUAGES, type Locale, saveLocale } from "@/i18n/locales";
import { cx } from "@/lib/cx";
import { problemOf } from "./problems";

/** Saves the language in this browser and draws the page again, including <html lang>. */
export function useShowLocale() {
  const router = useRouter();
  return useCallback(
    (locale: Locale) => {
      saveLocale(locale);
      router.refresh();
    },
    [router],
  );
}

type Props = { onChoose: (language: Language) => Promise<void> };

function useChoice(onChoose: Props["onChoose"]) {
  const [problem, setProblem] = useState<unknown>();
  const choose = (locale: string) => {
    const found = LANGUAGES.find((item) => item.locale === locale);
    setProblem(undefined);
    if (found) onChoose(found.language).catch(setProblem);
  };
  return { problem, choose };
}

/** The switch in the header of every page (VOI-05). */
export function LanguageSelect({ onChoose }: Props) {
  const t = useTranslations();
  const { problem, choose } = useChoice(onChoose);
  return (
    <div className="flex flex-col items-end">
      <label className="flex items-center gap-1.5 text-text-muted">
        <Languages aria-hidden className="size-4" />
        <span className="sr-only">{t("common.language")}</span>
        <select
          value={useLocale()}
          onChange={(event) => choose(event.target.value)}
          className="min-h-9 rounded-sm border border-border-control bg-bg px-2 text-base text-text md:text-sm"
        >
          {LANGUAGES.map(({ locale, name }) => (
            <option key={locale} value={locale} lang={locale}>
              {name}
            </option>
          ))}
        </select>
      </label>
      {problem !== undefined && (
        <p role="alert" className="text-xs font-medium text-danger">
          {t(`errors.${problemOf(problem)}`)}
        </p>
      )}
    </div>
  );
}

/** The first question on the consent page. */
export function LanguageChoice({ onChoose }: Props) {
  const t = useTranslations();
  const locale = useLocale();
  const { problem, choose } = useChoice(onChoose);
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-semibold">{t("consent.language")}</legend>
      <div className="relative flex rounded-md border border-border bg-surface-sunken p-1">
        <span
          aria-hidden
          style={{
            width: `calc((100% - 8px) / ${LANGUAGES.length})`,
            transform: `translateX(${100 * LANGUAGES.findIndex((item) => item.locale === locale)}%)`,
          }}
          className="absolute inset-y-1 left-1 rounded-sm bg-bg shadow-sm transition-transform duration-(--cv-duration-normal)"
        />
        {LANGUAGES.map((item) => (
          <label
            key={item.locale}
            lang={item.locale}
            className={cx(
              "relative flex min-h-9 flex-1 cursor-pointer items-center justify-center rounded-sm px-2 text-sm font-medium transition-colors",
              "has-focus-visible:outline-3 has-focus-visible:outline-focus",
              item.locale === locale ? "text-text" : "text-text-muted hover:text-text",
            )}
          >
            <input
              type="radio"
              name="language"
              value={item.locale}
              checked={item.locale === locale}
              onChange={() => choose(item.locale)}
              className="sr-only"
            />
            {item.name}
          </label>
        ))}
      </div>
      {problem !== undefined && (
        <p role="alert" className="text-sm font-medium text-danger">
          {t(`errors.${problemOf(problem)}`)}
        </p>
      )}
    </fieldset>
  );
}
