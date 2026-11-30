import { notFound, redirect } from "next/navigation";
import {
  MemberEvidence,
  MemberEvidencePreview,
} from "@/components/analysis/member-evidence";
import { signInUrl } from "@/lib/login-destination";
import { analysisEvidenceHref } from "@/lib/lv-evidence-navigation";
import { lvStatEnabled } from "@/lib/server/lv-stat";
import { isGuest, user } from "@/lib/server/store";
import "../../../member-evidence.css";

export const metadata = { title: "역량 근거" };
export const dynamic = "force-dynamic";

export default async function Page({
  searchParams,
}: { searchParams?: Promise<{ demo?: string | string[] }> } = {}) {
  if (
    process.env.NODE_ENV === "development" &&
    (await searchParams)?.demo === "radar"
  ) {
    const { demoMemberEvidence } = await import("@/mock/analysis-report-demo");
    return <MemberEvidencePreview evidence={demoMemberEvidence} />;
  }
  if (!lvStatEnabled()) notFound();
  const current = await user();
  if (!current || isGuest(current.id))
    redirect(signInUrl(analysisEvidenceHref));
  return <MemberEvidence key={current.id} />;
}
