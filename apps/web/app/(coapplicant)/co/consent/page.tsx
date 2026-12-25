import { CoapplicantScreen } from "@/components/applicant/coapplicant";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("co");

export default function Page() {
  return <CoapplicantScreen />;
}
