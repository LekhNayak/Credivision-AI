import { ConsentScreen } from "@/components/applicant/consent";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("consent");

export default function Page() {
  return <ConsentScreen />;
}
