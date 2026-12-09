import { demoAccount } from "@/lib/server/demo-account";
import { memberRole } from "@/lib/server/notices";
import { readMappingReport } from "@/lib/server/lv-lines";
import {
  refuse,
  reply,
  signIn,
  switchedOff,
  unexpected,
} from "@/lib/server/lv-route";
import { lvStatEnabled } from "@/lib/server/lv-stat";
import { isGuest, user } from "@/lib/server/store";

// 스테이징의 관리자만 매핑 점검 숫자를 읽는다. 세션과 역할을 확인한 뒤에 보고서 파일을 연다.
export const runtime = "nodejs";

export async function GET() {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    if (
      current.email === demoAccount.email ||
      (await memberRole(current.id)) !== "ADMIN"
    )
      return refuse(403, "관리자만 접근할 수 있습니다.");
    return reply(200, { report: await readMappingReport() });
  } catch (error) {
    return unexpected(
      "LV mapping report failed",
      error,
      "매핑 점검 숫자를 불러오지 못했어요.",
    );
  }
}
