import { OfferScreen } from "@/components/applicant/offer";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("offer");

export default function Page() {
  return <OfferScreen />;
}
