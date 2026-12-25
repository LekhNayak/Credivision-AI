import { DocumentsScreen } from "@/components/applicant/documents";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("documents");

export default function Page() {
  return <DocumentsScreen />;
}
