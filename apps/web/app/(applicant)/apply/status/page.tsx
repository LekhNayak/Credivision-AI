import { StatusScreen } from "@/components/applicant/status";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("status");

export default function Page() {
  return <StatusScreen />;
}
