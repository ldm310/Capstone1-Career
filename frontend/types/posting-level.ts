import type { LvCategoryCode } from "@/types/lv-stat";

export interface SavedPostingLevel {
  keywordId: string;
  text: string;
  categoryCodes: string[];
  // LV_STAT만 준다: 점수를 낸 카테고리(scoreKeyword의 used). 재지 않는 코드(Q·S·H)와 LV가 없는(판정 불가)
  // 카테고리는 빠진다. categoryCodes는 화면이 문장과 맞추는 키라 문장 그대로 둔다.
  usedCodes?: string[];
  score: number;
  referenceScore: number | null;
  referenceKind:
    "SYNTHETIC_APPLICANTS" | "VERIFIED_APPLICANTS" | "REQUIREMENT" | null;
  evaluationKind: "DEMO" | "CONFIRMED";
  evaluatedAt: string;
  // 아래 둘은 LV_STAT 2판 행만 준다(공고 줄 점수, lib/lv-stat/lines.ts의 lineRow). 2판 행의 keywordId는 줄 키,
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
// LV_STAT 2판 공고의 경쟁자 평균(약속 C5): 그 공고를 ★한 다른 회원 count명(3명 이상)의 축마다 정수 평균(0~100).
// 다른 회원의 id·계정·사람마다의 값은 없다.
export interface LvReference {
  kind: "SAVED_MEMBERS";
  count: number;
  axes: Partial<Record<LvCategoryCode, number>>;
}
export interface PostingLevels {
  jobId: string;
  taxonomyVersion: string;
  // RDS: 저장된 LV(career_lv_* 표). LV_STAT: 스테이징 LV 서비스의 분석 결과로 그 자리에서 계산한 LV.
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
}
