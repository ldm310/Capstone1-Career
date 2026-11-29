import { lvScoredCodes } from "@/lib/lv-stat/lines";
import type {
  LvCategoryCode,
  LvLineListStatus,
  LvLineSource,
  LvMappingReport,
} from "@/types/lv-stat";

// 관리자 매핑 화면(/admin?tab=lv-mapping)의 글(lv-stat/service/CONTRACT.md '사용자에게 보이는 글' '관리자 매핑 화면').
// 점검 숫자(약속 C2 report.json)만 보고 줄 글은 없다.

// 관리자 줄 목록의 상태 단추
export const lineStatusLabels: Record<LvLineListStatus, string> = {
  excluded_none: "카테고리 변수에 해당하지 못함",
  undecided: "못 정한 줄",
  failed: "실패한 줄",
};

// 줄을 규칙으로만 정했거나 정하지 못한 까닭(줄 기록 cause). 이유별 줄은 이 차례로 쓴다.
export const lineCauseLabels: Record<string, string> = {
  llm_off: "LLM 꺼짐",
  no_key: "키 없음",
  no_sdk: "SDK 없음",
  cap_reached: "$10 상한",
  key_rejected: "키 거절",
  api_error: "호출 실패",
  bad_output: "답 모양이 틀림",
  refusal: "LLM 거절",
};

// 줄을 정한 곳
export const lineSourceLabels: Record<LvLineSource, string> = {
  team: "팀 자료",
  rule: "규칙",
  llm: "LLM",
};

// 우리 카테고리 이름(s2/calc.py NAMES). 팀 카테고리 이름(lib/skill-categories.ts)과 다르다.
const categoryNames: Record<LvCategoryCode, string> = {
  L: "프로그래밍 활용",
  O: "운영 배포",
  B: "백엔드 개발",
  E: "데이터 엔지니어",
  D: "데이터베이스",
  F: "프론트엔드 앱",
  A: "AI 기술",
};

const joined = (items: string[]) => (items.length ? items.join(" · ") : "없음");

// 매핑률 = mapped ÷ (mapped + undecided + failed), 소수 첫째 자리. 0.1 단위 정수로 반올림해 정확한 x.x5가
// 부동소수 오차로 내림되지 않는다. 분모가 0이면 —.
function mappingRate({
  mapped,
  undecided,
  failed,
}: LvMappingReport["byStatus"]) {
  const counted = mapped + undecided + failed;
  return counted
    ? `${(Math.round((mapped * 1000) / counted) / 10).toFixed(1)}%`
    : "—";
}

// 0이 아닌 이유: 이름 있는 이유는 lineCauseLabels 차례로 그 이름, 모르는 키는 그 뒤에 report의 키 차례로 키 그대로.
function causeCounts(byCause: Record<string, number>): string[] {
  const known = Object.entries(lineCauseLabels).map(
    ([cause, label]): [string, number] => [label, byCause[cause] ?? 0],
  );
  const unknown = Object.entries(byCause).filter(
    ([cause]) => !Object.hasOwn(lineCauseLabels, cause),
  );
  return [...known, ...unknown]
    .filter(([, count]) => count > 0)
    .map(([label, count]) => `${label} ${count}`);
}

// byModel 중 이름이 prefix로 시작하는 모델의 호출 수 합
function modelCalls(
  byModel: LvMappingReport["llm"]["byModel"],
  prefix: string,
) {
  return Object.entries(byModel)
    .filter(([model]) => model.startsWith(prefix))
    .reduce((sum, [, spend]) => sum + spend.calls, 0);
}

// 점검 숫자 11줄(차례 고정).
export function mappingSummaryLines(report: LvMappingReport): string[] {
  const { byStatus, bySource, byCategory, llm, run } = report;
  return [
    `공고 ${report.postings}개 · 줄 ${report.lines}개`,
    `매핑 ${byStatus.mapped}줄 (${mappingRate(byStatus)}) · 뺀 줄 ${byStatus.excluded_qsh + byStatus.excluded_none}줄은 매핑률 분모에서 뺌`,
    `뺀 줄: 코드 품질·보안·임베디드 ${byStatus.excluded_qsh} · 카테고리 변수에 해당하지 못함 ${byStatus.excluded_none}`,
    `못 정한 줄 ${byStatus.undecided} · 실패한 줄 ${byStatus.failed}`,
    `이유별 줄: ${joined(causeCounts(report.byCause))}`,
    `출처: ${(Object.keys(lineSourceLabels) as LvLineSource[]).map((source) => `${lineSourceLabels[source]} ${bySource[source]}`).join(" · ")}`,
    `카테고리별 줄: ${lvScoredCodes.map((code) => `${categoryNames[code]} ${byCategory[code]}`).join(" · ")}`,
    `자주 나온 이름: ${joined(report.topNames.map(([name, count]) => `${name} ${count}`))}`,
    // 끝 글은 run.complete만 본다. 끝까지 돌았어도 상세 실패가 있으면 거짓이다(Task A9).
    `마지막 실행: 목록 ${report.listed}개(${report.listComplete ? "다 받음" : "일부만 받음"}) · 상세 실패 ${report.postingsFailed}개 · 남은 공고 ${report.postingsPending}개 · ${run.complete ? "다 끝남" : "다 끝나지 않음"}`,
    `LLM ${llm.calls}번(Sonnet ${modelCalls(llm.byModel, "claude-sonnet-")} · Haiku ${modelCalls(llm.byModel, "claude-haiku-")}) · $${llm.usd.toFixed(4)} / $${llm.capUsd}${llm.capReached ? " · 상한에 닿아 멈춤" : ""}`,
    `LLM을 기다리는 줄 ${llm.pendingLines} · 예상 $${llm.estimateUsd.toFixed(4)}`,
  ];
}
