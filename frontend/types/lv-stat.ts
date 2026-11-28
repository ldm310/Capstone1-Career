// 스테이징 LV 서비스가 웹과 분석 작업자 사이에 주고받는 파일 형식(lv-stat/service/CONTRACT.md).

// 이 서비스가 재는 카테고리. 팀 코드 Q·S·H는 재지 않는다.
export type LvCategoryCode = "L" | "B" | "D" | "E" | "O" | "F" | "A";

export interface LvCategory {
  name: string;
  // 0.0~5.0(소수 첫째 자리). 그 카테고리의 변수가 모두 모름이면 null(판정 불가).
  lv: number | null;
  // 확인하지 못한 변수·항목 수('모름 n개').
  unknown: number;
}

export interface LvProgrammingCategory extends LvCategory {
  // GitHub Linguist 언어 이름 → 그 언어의 LV.
  languages: Record<string, number>;
  // 가장 높은 언어. 언어가 하나도 없으면 null.
  best: string | null;
}

// profiles/<profileKey>.json
export interface LvProfile {
  schema: "lv-stat-profile/1";
  method: string;
  labels: string[];
  namespace: string;
  subjectId: string;
  login: string;
  jobId: string;
  analyzedAt: string;
  repos: { found: number; analyzed: number; failed: number; notes: string[] };
  categories: Record<LvCategoryCode, LvCategory> & {
    L: LvProgrammingCategory;
  };
}

// 기술별 계산 2단계(작업자 phase2)의 상태.
export type LvPhase2 = "done" | "running" | "cut" | "skipped";

// 기술·종류·갈래·언어 하나의 LV(판정 불가면 null). 작업자는 모름 수(unknown)와 그 값을 낸 레포 수(repos)도 쓴다(약속 C3).
export interface LvSubLevel {
  lv: number | null;
  // readProfile이 모양을 보지 않아 타입도 unknown이다. 읽는 쪽이 쓰기 전에 먼저 확인해야 한다.
  unknown?: unknown;
  repos?: unknown;
}

// 작업자가 variables에 쓰는 변수 하나의 모양(약속 C3)을 적어 둔 것이다: 잰 값, 단계(0~5), 모름인지. 웹은 확인하지 않는다.
export interface LvVariable {
  value: number | null;
  stage: number | null;
  unknown: boolean;
}

// 2판 카테고리에 더한 칸: 변수와, 기술·종류·갈래마다 그것만으로 다시 센 LV.
export interface LvBreakdown {
  // readProfile이 모양을 보지 않아 타입도 unknown이다. 읽는 쪽이 쓰기 전에 먼저 확인해야 한다(작업자 모양은 LvVariable).
  variables?: unknown;
  byTech: Record<string, LvSubLevel>;
  byKind: Record<string, LvSubLevel>; // 키는 정의 파일의 종류 이름(backend_framework·rdbms·cloud …)
  byBranch: Record<string, LvSubLevel>;
}

// L이 아닌 카테고리는 언어마다 값(byLanguage)이 더 있다. L은 1판의 languages를 쓴다.
export interface LvCategoryV2 extends LvCategory, LvBreakdown {
  byLanguage: Record<string, LvSubLevel>;
}

export interface LvProgrammingCategoryV2
  extends LvProgrammingCategory, LvBreakdown {}

// profiles/<profileKey>.json 2판(약속 C3). 1판 칸은 그대로이고 아래 칸이 더 있다.
export interface LvProfileV2 extends Omit<LvProfile, "schema" | "categories"> {
  schema: "lv-stat-profile/2";
  dictVersion: string;
  phase2: LvPhase2;
  categories: Record<Exclude<LvCategoryCode, "L">, LvCategoryV2> & {
    L: LvProgrammingCategoryV2;
  };
  // 내 줄에서 쓴 기술(정의 파일의 이름). 값을 냈는지와 상관없다.
  usedTechs: string[];
  // 카테고리마다 작업자가 잴 수 있는 기술 이름.
  detectable: Partial<Record<LvCategoryCode, string[]>>;
  // prStage: 검증된 AI PR 수의 단계(0~5 정수), trace: AI 도구 흔적이 있는지.
  aiTool: { prStage: number; trace: boolean };
}

// 웹은 1판과 2판을 모두 읽는다(readProfile).
export type LvAnyProfile = LvProfile | LvProfileV2;

export type LvJobStatus = "queued" | "running" | "done" | "failed";
export type LvJobStage =
  | "대기"
  | "레포 찾기"
  | "레포 받기"
  | "색인"
  | "규칙 적용"
  | "계산"
  | "끝"
  | "실패";

// jobs/<jobId>.json. 웹이 queued로 만들고, 그 뒤로는 작업자만 고친다.
export interface LvJob {
  id: string;
  namespace: string;
  subjectId: string;
  login: string;
  input: string;
  status: LvJobStatus;
  createdAt: string;
  // 아래는 작업자가 더하는 칸이다.
  stage?: LvJobStage;
  progress?: { done: number; total: number } | null;
  startedAt?: string;
  finishedAt?: string;
  error?: string;
  profileKey?: string;
}
