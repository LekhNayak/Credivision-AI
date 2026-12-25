"use client";

import { createContext, useContext } from "react";
import type { Language } from "@/i18n/locales";
import type { applicantApi, Schemas } from "@/lib/api/client";

export type Application = Schemas["ApplicationView"];

export type Current = {
  /** The client for this person's own session: applicant or co-applicant. */
  api: typeof applicantApi;
  application: Application;
  /** Fetch it again and stay here. */
  reload: () => Promise<void>;
  /** Use this view, or fetch one, and go to the page of its next step. */
  advance: (view?: Application) => Promise<void>;
  chooseLanguage: (language: Language) => Promise<void>;
};
export const ApplicationContext = createContext<Current | null>(null);

export function useApplication(): Current {
  const current = useContext(ApplicationContext);
  if (!current) throw new Error("useApplication needs an ApplicationFrame");
  return current;
}

/** The API client adds this header by itself, but the generated types ask for it. */
export const once = () => ({ header: { "idempotency-key": crypto.randomUUID() } });
