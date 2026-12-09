import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { PostingEvidence } from "@/components/jobs/posting-evidence";
import { signInUrl } from "@/lib/login-destination";
import {
  analysisEvidenceHref,
  evidenceHref,
  evidenceJobId,
} from "@/lib/lv-evidence-navigation";
import { lvStatEnabled } from "@/lib/server/lv-stat";
import { isGuest, user } from "@/lib/server/store";
import "../../../member-evidence.css";
import "../../../posting-evidence.css";

export const metadata = { title: "공고별 역량 근거" };
export const dynamic = "force-dynamic";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ job?: string | string[] }>;
}) {
  if (!lvStatEnabled()) notFound();
  const current = await user();
  const { job } = await searchParams;
  const jobId = evidenceJobId(job);
  if (!current || isGuest(current.id)) {
    const next = jobId
      ? evidenceHref(jobId)
      : job === undefined
        ? analysisEvidenceHref
        : "/comparison";
    redirect(signInUrl(next));
  }
  if (job === undefined) redirect(analysisEvidenceHref);
  if (!jobId)
    return (
      <div className="member-evidence evidence-message">
        <p>역량 근거를 확인할 공고를 선택해 주세요.</p>
        <Link href="/comparison">공고 선택하기</Link>
      </div>
    );
  return <PostingEvidence key={current.id + "/" + jobId} jobId={jobId} />;
}
