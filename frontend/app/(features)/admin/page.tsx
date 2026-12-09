import { redirect, notFound } from "next/navigation";
import { user, isGuest } from "@/lib/server/store";
import { memberRole } from "@/lib/server/notices";
import { lvStatEnabled } from "@/lib/server/lv-stat";
import { ExtractionReviewBoard } from "@/components/admin/extraction-review-board";
import { NoticeBoard } from "@/components/notices/notice-board";
import { ClosedPostingsBoard } from "@/components/admin/closed-postings-board";
import { PostingPublicationBoard } from "@/components/admin/posting-publication-board";
import { demoAccount } from "@/lib/server/demo-account";
import { LvReviewBoard } from "@/components/admin/lv-review-board";
import { LvMappingBoard } from "@/components/admin/lv-mapping-board";
import "../../admin-review.css";
import "../../notices.css";

export default async function Admin({
  searchParams,
}: {
  searchParams: Promise<{ tab?: string }>;
}) {
  const current = await user();
  if (!current || isGuest(current.id)) redirect("/sign-in");
  if ((await memberRole(current.id)) !== "ADMIN") notFound();
  const { tab } = await searchParams;
  // LV 공고 줄 매핑(스테이징 LV 서비스)은 스테이징 스위치가 켜진 서버에서만 연다. 운영에 죽은 탭이 보이지 않게
  // 탭 목록(featureSections.admin.tabs)에는 넣지 않는다.
  if (tab === "lv-mapping" && !lvStatEnabled()) notFound();
  const showReview = lvStatEnabled() && current.email !== demoAccount.email;
  if (tab === "lv-review") {
    if (!showReview) notFound();
    return <LvReviewBoard />;
  }
  return tab === "postings" ? (
    <PostingPublicationBoard />
  ) : tab === "skipped" ? (
    <ExtractionReviewBoard archive />
  ) : tab === "closed" ? (
    <ClosedPostingsBoard />
  ) : tab === "notices" ? (
    <NoticeBoard />
  ) : tab === "lv-mapping" ? (
    <LvMappingBoard />
  ) : (
    <div className="admin-extraction">
      {showReview && (
        <p className="admin-review-shortcut">
          <a className="review-compare-button" href="?tab=lv-review">
            회원별 미확인 근거
          </a>
        </p>
      )}
      <ExtractionReviewBoard />
    </div>
  );
}
