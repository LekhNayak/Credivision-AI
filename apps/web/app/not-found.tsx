import { getTranslations } from "next-intl/server";
import { ApplicantShell } from "@/components/shell/applicant-shell";
import { EmptyState } from "@/components/ui/states";

export default async function NotFound() {
  const t = await getTranslations();
  return (
    <ApplicantShell notice={t("common.demoNotice")} skipLabel={t("common.skip")}>
      <h1 className="sr-only">{t("notFound.title")}</h1>
      <EmptyState title={t("notFound.title")} hint={t("notFound.body")} />
    </ApplicantShell>
  );
}
