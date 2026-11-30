import { notFound, redirect } from "next/navigation";
import { MemberEvidence } from "@/components/analysis/member-evidence";
import { signInUrl } from "@/lib/login-destination";
import { evidenceHref } from "@/lib/lv-evidence-navigation";
import { lvStatEnabled } from "@/lib/server/lv-stat";
import { isGuest, user } from "@/lib/server/store";
import "../../../member-evidence.css";

export const metadata = { title: "역량 근거" };
export const dynamic = "force-dynamic";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ job?: string | string[] }>;
}) {
  if (!lvStatEnabled()) notFound();
  const current = await user();
  if (!current || isGuest(current.id))
    redirect(signInUrl(evidenceHref((await searchParams).job)));
  return <MemberEvidence />;
}
