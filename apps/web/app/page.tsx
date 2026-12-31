import Link from "next/link";
import { getTranslations } from "next-intl/server";
import { ApplicantShell } from "@/components/shell/applicant-shell";
import { buttonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/status";
import { rupees } from "@/lib/format";

/** Made-up speech in the three interview languages. It is a sample, so it is never translated. */
const SAID = {
  loan: { lang: "hi", text: "मुझे पाँच लाख चाहिए" },
  income: { lang: "mr", text: "वडील महिन्याला साठ हजार कमावतात" },
  tenure: { lang: "en", text: "I'll pay it back in five years" },
} as const;
const BEAT_MS = 300;

export default async function Home() {
  const t = await getTranslations();
  const examples = [
    { ...SAID.loan, label: t("fields.requested_amount_paise"), value: rupees(500_000_00) },
    { ...SAID.income, label: t("fields.coapplicant_income_monthly_paise"), value: rupees(60_000_00) },
    { ...SAID.tenure, label: t("fields.tenure_months"), value: t("confirm.months", { count: 60 }) },
  ];
  return (
    <ApplicantShell skipLabel={t("common.skip")}>
      <div className="grid w-full items-center gap-8 lg:grid-cols-2 lg:gap-12">
        <div className="flex flex-col items-start gap-5">
          <h1 className="text-4xl font-bold text-balance lg:text-5xl">{t("home.title")}</h1>
          <p className="max-w-content text-base text-text-muted lg:text-lg">{t("home.body")}</p>
          <Link href="/staff/login" className={buttonClass({ variant: "outline", size: "lg" })}>
            {t("home.staff")}
          </Link>
        </div>
        <Card aria-labelledby="example">
          <h2 id="example" className="text-sm font-semibold">
            {t("home.exampleTitle")}
          </h2>
          <ul className="my-4 flex flex-col">
            {/* Once, on arrival: each sentence is spoken, then its answer appears. */}
            {examples.map(({ lang, text, label, value }, index) => (
              <li
                key={lang}
                className="grid items-center gap-3 border-t border-border py-4 sm:grid-cols-2 sm:gap-6"
              >
                <p
                  lang={lang}
                  style={{ animationDelay: `${(2 * index + 1) * BEAT_MS}ms` }}
                  className="animate-arrive justify-self-start rounded-md bg-primary p-3 text-sm text-on-primary shadow-sm"
                >
                  {`“${text}”`}
                </p>
                <div
                  style={{ animationDelay: `${(2 * index + 2) * BEAT_MS}ms` }}
                  className="flex animate-step flex-col items-start gap-1"
                >
                  <p className="text-xs text-text-muted">{label}</p>
                  <p className="text-xl font-semibold tabular-nums">{value}</p>
                  <Badge tone="success">{t("confirm.status.TICKED")}</Badge>
                </div>
              </li>
            ))}
          </ul>
          <p className="border-t border-border pt-4 text-xs text-text-subtle">
            {t("home.exampleNote")}
          </p>
        </Card>
      </div>
    </ApplicantShell>
  );
}
