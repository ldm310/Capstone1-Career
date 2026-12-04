import type { LvCategoryCode, LvPhase2 } from "@/types/lv-stat";

export interface SavedPostingLevel {
  keywordId: string;
  text: string;
  categoryCodes: string[];
  // LV_STAT만 준다: categoryCodes 중 값을 낸 카테고리(레이더는 이 축에만 값을 놓는다).
  usedCodes?: string[];
  score: number;
  referenceScore: number | null;
  referenceKind:
    "SYNTHETIC_APPLICANTS" | "VERIFIED_APPLICANTS" | "REQUIREMENT" | null;
  evaluationKind: "DEMO" | "CONFIRMED";
  evaluatedAt: string;
  // 아래 둘은 LV_STAT 행만 준다(공고 줄 점수, lib/lv-stat/lines.ts의 lineRow). LV_STAT 행의 keywordId는 줄 키,
  // text는 빈 글, categoryCodes는 그 줄에서 재는 카테고리, usedCodes는 그중 값을 낸 카테고리다.
  // categoryValues: 카테고리마다 그 줄의 값 × 20(0~100 정수, 모름이면 null). unknownCodes: 값이 모름인 카테고리.
  categoryValues?: Partial<Record<string, number | null>>;
  unknownCodes?: string[];
}
// LV_STAT 2판 공고의 축 하나: 그 카테고리 값을 아는 줄의 평균 × 20(0~100 정수), 아는 줄 수, 모름인 줄 수.
export interface LvAxis {
  score: number;
  lines: number;
  unknownLines: number;
}
// LV_STAT 2판 공고의 경쟁자 평균(약속 C5): 그 공고에 지원한 다른 회원 count명(3명 이상)의 축마다 정수 평균(0~100).
// 다른 회원의 id·계정·사람마다의 값은 없다.
export type LvReferenceKind = "APPLIED_MEMBERS" | "ACCEPTED_MEMBERS";
export interface LvReference<Kind extends LvReferenceKind = "APPLIED_MEMBERS"> {
  kind: Kind;
  count: number;
  axes: Partial<Record<LvCategoryCode, number>>;
}
export interface PostingLevels {
  jobId: string;
  // RDS: 물은 분류 버전. LV_STAT: 물은 분류 버전을 그대로 돌려준다(없으면 빈 글). 계산에는 쓰지 않는다.
  taxonomyVersion: string;
  // RDS: 저장된 LV(career_lv_* 표). LV_STAT: 스테이징 LV 서비스의 분석 결과와 우리 줄 기록으로 그 자리에서 계산한 LV.
  source: "RDS" | "LV_STAT";
  levels: SavedPostingLevel[];
  sources: {
    id: string;
    kind: "GITHUB" | "PDF";
    title: string;
    simulated: boolean;
  }[];
  // 아래는 LV_STAT만 준다. labels: 화면에 한 줄로 보일 결과 라벨, identityVerified: 본인 계정 확인 여부,
  // methodVersion: 계산 방식 판(결과 파일의 method).
  labels?: string[];
  identityVerified?: boolean;
  methodVersion?: string;
  // axes: 그 공고 줄에서 재는 카테고리 중 값을 아는 줄이 있는 것의 축(lib/lv-stat/lines.ts의 postingAxes).
  // unknownAxes: 그 공고 줄의 값이 모두 모름인 카테고리의 모름인 줄 수. 그 공고의 축은 두 칸의 키를 합친 것이다.
  axes?: Partial<Record<LvCategoryCode, LvAxis>>;
  unknownAxes?: Partial<Record<LvCategoryCode, number>>;
  // 경쟁자 평균. 모든 축에 값이 있는 다른 지원자가 3명 미만이거나 공고에 축이 없으면 null이다.
  reference?: LvReference | null;
  // 같은 공고의 합격이 기록된 다른 회원 3명 이상이 평가된 경우에만 제공한다.
  acceptedReference?: LvReference<"ACCEPTED_MEMBERS"> | null;
  // 공고 줄 매핑: 줄 색인에 있으면 mapped(lines = 그 공고의 서로 다른 줄 키 수, 뺀 줄 포함), 없으면 not_mapped_yet(0).
  mapping?: { status: "mapped" | "not_mapped_yet"; lines: number };
  // 점수를 낸 프로필의 판과, 2판 프로필의 기술별 계산 상태(1판은 null).
  profileVersion?: 1 | 2;
  phase2?: LvPhase2 | null;
}
