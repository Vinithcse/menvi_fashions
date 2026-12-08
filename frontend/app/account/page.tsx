import type { Metadata } from "next";
import { Breadcrumbs, PageHeading } from "@/components/page-heading";
import { AccountPanel } from "@/components/account-panel";

export const metadata: Metadata = { title: "Your account", robots: { index: false, follow: false } };
export default function AccountPage() { return <div className="site-container account-page"><div className="page-band"><Breadcrumbs items={[{ label: "Account" }]} /><PageHeading title="Your account." body="Keep your MENVI details and saved pieces together." /></div><AccountPanel /></div>; }
