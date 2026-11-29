import { z } from "zod";
import { lineListStatuses, mappingLines } from "@/lib/server/lv-mapping";
import {
  refuse,
  reply,
  signIn,
  switchedOff,
  unexpected,
} from "@/lib/server/lv-route";
import { lvStatEnabled } from "@/lib/server/lv-stat";
import { memberRole } from "@/lib/server/notices";
import { isGuest, user } from "@/lib/server/store";

// 관리자 전용 매핑 줄 목록(lv-stat/service/CONTRACT.md '매핑 점검 (웹)'): '카테고리 변수에 해당하지 못함'·못 정함·실패한
// 줄을 공고 링크와, 그 줄이 있는 공고 상세에서 그때 찾은 줄 글과 함께 준다. 줄 글은 저장하지 않는다. 스테이징 스위치가 꺼진
// 서버(운영)에서는 세션을 읽기 전에 404다. 역할을 조회 조건보다 먼저 본다.
export const runtime = "nodejs";

// 403: 로그인한 회원이 관리자(ADMIN)가 아닐 때
const adminOnly = "관리자만 접근할 수 있습니다.";
// 400: status가 셋 중 하나가 아니거나 offset이 0~100000 정수가 아닐 때
const badQuery = "조회 조건을 확인해 주세요.";

const query = z.object({
  status: z.enum(lineListStatuses),
  offset: z.coerce.number().int().min(0).max(100000).default(0),
});

export async function GET(request: Request) {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    if ((await memberRole(current.id)) !== "ADMIN")
      return refuse(403, adminOnly);
    const input = query.safeParse(
      Object.fromEntries(new URL(request.url).searchParams),
    );
    if (!input.success) return refuse(400, badQuery);
    return reply(200, await mappingLines(input.data.status, input.data.offset));
  } catch (error) {
    return unexpected(
      "LV mapping lines failed",
      error,
      "매핑 줄 목록을 불러오지 못했어요.",
    );
  }
}
