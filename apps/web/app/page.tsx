import Link from "next/link";
import { getTranslations } from "next-intl/server";
import { ApplicantShell } from "@/components/shell/applicant-shell";
import { buttonClass } from "@/components/ui/button";

export default async function Home() {
  const t = await getTranslations();
  return (
    <ApplicantShell notice={t("common.demoNotice")} skipLabel={t("common.skip")}>
      <div className="flex flex-col items-start gap-4 py-8">
        <h1 className="text-3xl font-bold">{t("home.title")}</h1>
        <p className="text-text-muted">{t("home.body")}</p>
        <Link href="/staff/login" className={buttonClass({ variant: "outline" })}>
          {t("home.staff")}
        </Link>
      </div>
    </ApplicantShell>
  );
}
