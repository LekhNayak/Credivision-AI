import { ConfirmScreen } from "@/components/applicant/confirm";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("confirm");

export default function Page() {
  return <ConfirmScreen />;
}
