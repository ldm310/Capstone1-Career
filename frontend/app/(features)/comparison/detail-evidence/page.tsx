import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { PostingDetailEvidence } from "@/components/jobs/posting-detail-evidence";
import {
  detailEvidenceHref,
  evidenceJobId,
} from "@/lib/lv-evidence-navigation";
import { signInUrl } from "@/lib/login-destination";
import { lvStatEnabled } from "@/lib/server/lv-stat";
import { isGuest, user } from "@/lib/server/store";
import "../../../member-evidence.css";
import "../../../posting-evidence.css";

export const metadata = { title: "세부 역량 근거" };
export const dynamic = "force-dynamic";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ jobId?: string | string[] }>;
}) {
  if (!lvStatEnabled()) notFound();
  const jobId = evidenceJobId((await searchParams).jobId);
  const current = await user();
  if (!current || isGuest(current.id))
    redirect(signInUrl(jobId ? detailEvidenceHref(jobId) : "/comparison"));
  if (!jobId)
    return (
      <div className="member-evidence evidence-message">
        <p>세부 역량 근거를 확인할 공고를 선택해 주세요.</p>
        <Link href="/comparison">공고 선택하기</Link>
      </div>
    );
  return (
    <PostingDetailEvidence
      key={current.id + "/" + jobId}
      jobId={jobId}
      memberId={current.id}
    />
  );
}
