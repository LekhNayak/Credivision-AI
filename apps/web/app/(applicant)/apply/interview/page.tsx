import { InterviewScreen } from "@/components/applicant/interview";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("interview");

export default function Page() {
  return <InterviewScreen />;
}
