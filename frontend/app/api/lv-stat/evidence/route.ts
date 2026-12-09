import { demoAccount } from "@/lib/server/demo-account";
import { memberEvidence } from "@/lib/server/lv-evidence";
import {
  refuse,
  reply,
  signIn,
  switchedOff,
  unexpected,
} from "@/lib/server/lv-route";
import { latestJob, lvStatEnabled, readProfile } from "@/lib/server/lv-stat";
import { profileNamespace } from "@/lib/server/notices";
import { isGuest, user } from "@/lib/server/store";

export const runtime = "nodejs";

export async function GET() {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  const unavailable = "역량 근거를 불러오지 못했어요.";
  try {
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    if (current.email === demoAccount.email)
      return reply(200, { evidence: null });
    const namespace = profileNamespace();
    let profile = await readProfile(namespace, current.id);
    if (!profile) {
      const job = await latestJob(namespace, current.id);
      if (job?.status !== "done") return reply(200, { evidence: null });
      // 첫 조회와 완료 표시 사이에 작업자가 프로필을 게시했을 수 있다.
      profile = await readProfile(namespace, current.id);
      if (!profile) return refuse(500, unavailable);
    }
    return reply(200, { evidence: memberEvidence(profile) });
  } catch (error) {
    return unexpected("LV evidence lookup failed", error, unavailable);
  }
}
