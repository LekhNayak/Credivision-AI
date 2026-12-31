"use client";

import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import { ApplicantShell } from "@/components/shell/applicant-shell";
import { EmptyState, LoadingState } from "@/components/ui/states";
import { Alert, Badge } from "@/components/ui/status";
import { LOCALE_COOKIE, type Language, localeOf } from "@/i18n/locales";
import { applicantApi, coapplicantApi, type Schemas, unwrap } from "@/lib/api/client";
import { useResource } from "@/lib/use-resource";
import { type Application, ApplicationContext, type Current, useApplication } from "./context";
import { Journey } from "./journey";
import { LanguageSelect, useShowLocale } from "./language";
import { ProblemAlert } from "./parts";
import { isAllowed, PATHS, STAGES, stageOf, waitMs } from "./steps";

type Role = Schemas["PersonRole"];

function onConnection(change: () => void) {
  window.addEventListener("online", change);
  window.addEventListener("offline", change);
  return () => {
    window.removeEventListener("online", change);
    window.removeEventListener("offline", change);
  };
}
const useOnline = () => useSyncExternalStore(onConnection, () => navigator.onLine, () => true);

/**
 * The frame around every applicant or co-applicant page. It loads the application once, keeps the
 * person on the page of the current step, and shows what each page would otherwise repeat: the
 * journey, loading, errors, the offline notice, demo badges and the language switch.
 */
export function ApplicationFrame({ role, children }: { role: Role; children: ReactNode }) {
  const t = useTranslations("common");
  const router = useRouter();
  const path = usePathname();
  const locale = useLocale();
  const showLocale = useShowLocale();
  const online = useOnline();
  const api = role === "APPLICANT" ? applicantApi : coapplicantApi;
  const { data: application, error, reload, setData } = useResource(() =>
    unwrap(api.GET("/api/v1/me/application")),
  );
  const step = application?.next_step;
  const signedOut = error?.status === 401;
  const away = role === "APPLICANT" && step !== undefined && !isAllowed(path, step);

  useEffect(() => {
    if (away) router.replace(PATHS[step]);
  }, [away, router, step]);

  useEffect(() => {
    const every = role === "APPLICANT" && step ? waitMs(step) : undefined;
    if (!every) return;
    const timer = setInterval(() => document.visibilityState === "visible" && void reload(), every);
    return () => clearInterval(timer);
  }, [reload, role, step]);

  // The applicant's language is stored with the application. A co-applicant's is this browser's.
  const saved = application?.language;
  useEffect(() => {
    if (!saved) return;
    const follow = role === "APPLICANT" || !document.cookie.includes(`${LOCALE_COOKIE}=`);
    if (follow && localeOf(saved) !== locale) showLocale(localeOf(saved));
  }, [saved, role, locale, showLocale]);

  const advance = useCallback(
    async (view?: Application) => {
      const next = view ?? (await unwrap(api.GET("/api/v1/me/application")));
      setData(next);
      if (role === "APPLICANT") router.replace(PATHS[next.next_step]);
    },
    [api, role, router, setData],
  );
  const chooseLanguage = useCallback(
    async (language: Language) => {
      if (role === "APPLICANT")
        setData(await unwrap(api.PUT("/api/v1/me/language", { body: { language } })));
      showLocale(localeOf(language));
    },
    [api, role, setData, showLocale],
  );
  const current = useMemo<Current | undefined>(
    () => application && { api, application, reload, advance, chooseLanguage },
    [api, application, reload, advance, chooseLanguage],
  );

  const shell = (
    tools: ReactNode,
    content: ReactNode,
    rail?: { steps: ReactNode; help: ReactNode },
  ) => (
    <ApplicantShell skipLabel={t("skip")} tools={tools} rail={signedOut ? undefined : (rail ?? {})}>
      <div className="flex w-full flex-col gap-4">
        {!online && (
          <Alert tone="warning" title={t("offlineTitle")}>
            {t("offlineBody")}
          </Alert>
        )}
        {content}
      </div>
    </ApplicantShell>
  );

  if (signedOut || !current) {
    return shell(
      <LanguageSelect onChoose={async (language) => showLocale(localeOf(language))} />,
      signedOut ? (
        <EmptyState title={t("signedOutTitle")} hint={t("signedOutBody")} />
      ) : error ? (
        <ProblemAlert error={error} onRetry={() => void reload()} />
      ) : (
        <LoadingState label={t("loading")} />
      ),
    );
  }
  return (
    <ApplicationContext value={current}>
      {shell(
        <Tools />,
        <>
          {current.application.demo_location_override && role === "APPLICANT" && (
            <div>
              <Badge tone="warning">{t("demoLocation")}</Badge>
            </div>
          )}
          {online && <ProblemAlert error={error} onRetry={() => void reload()} />}
          {away ? <LoadingState label={t("loading")} /> : children}
        </>,
        {
          steps: step !== "CLOSED" && (role === "APPLICANT" ? <ApplicantJourney /> : <CoapplicantJourney />),
          help: <Help role={role} />,
        },
      )}
    </ApplicationContext>
  );
}

function Tools() {
  const { chooseLanguage } = useApplication();
  return <LanguageSelect onChoose={chooseLanguage} />;
}

function ApplicantJourney() {
  const t = useTranslations("stage");
  const { application } = useApplication();
  const current = stageOf(application.next_step);
  // The status page is where a phone shows the whole list.
  const full = usePathname() === PATHS.WAIT_CHECKS;
  return (
    <Journey
      full={full}
      steps={STAGES.map((stage, index) => ({ label: t(stage), done: index < current }))}
    />
  );
}

function CoapplicantJourney() {
  const t = useTranslations();
  const { next_step: step, coapplicant_tasks: tasks } = useApplication().application;
  const finished = step !== "CONSENT" && step !== "COAPPLICANT_TASKS";
  return (
    <Journey
      full={false}
      steps={[
        { label: t("stage.consent"), done: step !== "CONSENT" },
        { label: t("contact.title"), done: finished || Boolean(tasks?.contact) },
        { label: t("documents.PAN_CARD.title"), done: finished || Boolean(tasks?.pan_document) },
        { label: t("co.incomeTitle"), done: finished || Boolean(tasks?.income_link) },
      ]}
    />
  );
}

function Help({ role }: { role: Role }) {
  const t = useTranslations("common");
  const path = usePathname();
  const { application } = useApplication();
  const { name, email, phone } = application.grievance;
  return (
    <footer className="flex flex-col gap-3 border-t border-border pt-4 text-xs text-text-subtle lg:px-2">
      {role === "APPLICANT" && (
        <nav aria-label={t("pages")} className="flex flex-wrap gap-x-5 gap-y-1 lg:flex-col">
          {(["/apply/status", "/apply/consent"] as const).map((href) => (
            <Link
              key={href}
              href={href}
              aria-current={path === href ? "page" : undefined}
              className="self-start py-1 text-sm font-medium text-text decoration-border-control underline-offset-4 transition-colors hover:decoration-current [&:not([aria-current])]:underline"
            >
              {t(href === "/apply/status" ? "myApplication" : "myConsents")}
            </Link>
          ))}
        </nav>
      )}
      <p>{t("reference", { ref: application.public_ref })}</p>
      <address className="not-italic">
        <span>{t("help")}</span>: {name}, {email}, <span className="whitespace-nowrap">{phone}</span>
      </address>
    </footer>
  );
}
