import { LinkExchange } from "@/components/applicant/link-exchange";
import { pageTitle } from "@/components/applicant/page-title";

export const generateMetadata = () => pageTitle("link");

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  return <LinkExchange token={(await params).token} />;
}
