import { PostingAccessDenied } from "@/lib/server/backend-jobs";
import { demoAccount } from "@/lib/server/demo-account";
import { readPostingEvidence } from "@/lib/server/lv-posting-evidence";
import { refuse, reply, signIn, switchedOff } from "@/lib/server/lv-route";
import { lvStatEnabled } from "@/lib/server/lv-stat";
import { profileNamespace } from "@/lib/server/notices";
import { isGuest, user } from "@/lib/server/store";

export const runtime = "nodejs";
const missingPosting = "공고를 찾을 수 없어요.";
export async function GET(request: Request) {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    if (current.email === demoAccount.email)
      return refuse(403, "데모 계정은 공고별 역량 근거를 볼 수 없어요.");
    const query = new URL(request.url).searchParams;
    const ids = query.getAll("jobId");
    const jobId = ids[0];
    if (
      ids.length !== 1 ||
      !/^be:[1-9]\d*$/.test(jobId) ||
      !Number.isSafeInteger(Number(jobId.slice(3)))
    )
      return refuse(400, "올바른 공고 번호가 필요해요.");
    const evidence = await readPostingEvidence(
      jobId,
      profileNamespace(),
      current.id,
      query.get("view") === "radar",
    );
    return evidence ? reply(200, { evidence }) : refuse(404, missingPosting);
  } catch (error) {
    if (error instanceof PostingAccessDenied)
      return refuse(404, missingPosting);
    return refuse(502, "공고별 역량 근거를 불러오지 못했어요.");
  }
}
