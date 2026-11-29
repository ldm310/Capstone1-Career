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

// 공고 줄 매핑의 점검 숫자(작업자가 쓴 lines/report.json, 수뿐이고 글은 없다)를 로그인한 회원에게 준다
// (lv-stat/service/CONTRACT.md '매핑 점검 (웹)'). 숫자뿐이라 데모 계정도 읽는다. 약속 C2의 칸만 옮긴 것
// (readMappingReport)을 그대로 주고, 파일이 없거나 모양이 틀리면 report는 null이다. 스테이징 스위치가 꺼진
// 서버(운영)에서는 세션을 읽기 전에 404다.
export const runtime = "nodejs";

export async function GET() {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    return reply(200, { report: await readMappingReport() });
  } catch (error) {
    return unexpected(
      "LV mapping report failed",
      error,
      "매핑 점검 숫자를 불러오지 못했어요.",
    );
  }
}
