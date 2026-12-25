import { KycScreen } from "@/components/applicant/kyc";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("kyc");

export default function Page() {
  return <KycScreen />;
}
