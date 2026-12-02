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
  // 선택적 근거 스냅샷. 회원 API가 프로필 결속과 공개 필드를 검사한다.
  memberEvidence?: unknown;
  dictVersion: string;
  phase2: LvPhase2;
  categories: Record<Exclude<LvCategoryCode, "L">, LvCategoryV2> & {
    L: LvProgrammingCategoryV2;
  };
  // 내 줄에서 쓴 기술(정의 파일의 이름). 값을 냈는지와 상관없다.
  usedTechs: string[];
  // 카테고리마다 작업자가 잴 수 있는 기술 이름.
  detectable: Partial<Record<LvCategoryCode, string[]>>;
  // prStage: 검증된 AI PR 수의 단계(0~5 정수), trace: AI 도구 흔적이 있는지. 작업자가 흔적을 확인하지
  // 못했으면(약한 흔적만 있어 LLM 확인을 기다림 등) trace는 null이다(약속 C3 고침, 2026-11-29).
  aiTool: { prStage: number; trace: boolean | null };
}

// 웹은 1판과 2판을 모두 읽는다(readProfile).
export type LvAnyProfile = LvProfile | LvProfileV2;

export type LvJobStatus = "queued" | "running" | "done" | "failed";
export type LvJobStage =
  | "대기"
  | "분석 재개 대기"
  | "GitHub 호출 한도 대기"
  | "기술별 계산"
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
  // 회원 화면이 보낸 접수 확인용 UUID. 작업 파일 이름과 작업 선택에는 사용하지 않는다.
  clientRequestId?: string;
  // 아래는 작업자가 더하는 칸이다.
  stage?: LvJobStage;
  progress?: { done: number; total: number } | null;
  startedAt?: string;
  finishedAt?: string;
  error?: string;
  profileKey?: string;
}

// 공고 줄 기록(약속 C2). 작업자가 <CAREER_DATA_DIR>/lv-stat/lines/ 아래에 쓰고 웹은 읽기만 한다.
// lineKey는 줄 글의 sha256(소문자 16진수 64자)이고, 어느 파일에도 줄 글·공고 글은 없다.
export type LvLineStatus = "mapped" | "excluded" | "undecided" | "failed";
// 팀 요건의 관계: 예시 → example, 택1 → choose, 모두 → all, 능력만·관계 없음 → none.
export type LvLineRelation = "example" | "choose" | "all" | "none";
// 줄을 정한 곳: 팀 요건(team), 규칙(rule), LLM(llm).
export type LvLineSource = "team" | "rule" | "llm";

// 줄에 적힌 이름 하나(정의 파일의 정규 이름)와 그 종류·카테고리.
export interface LvLineName {
  name: string;
  kind: string;
  category: string;
  relation: LvLineRelation;
}

// lines/<lineKey>.json
export interface LvLineRecord {
  schema: "lv-stat-line/1";
  lineKey: string;
  mapVersion: string;
  status: LvLineStatus;
  // excluded일 때 까닭: Q·S·H(qsh) 또는 카테고리 변수에 해당하지 못함(none). 그 밖은 null.
  reason: "qsh" | "none" | null;
  categories: string[];
  names: LvLineName[];
  kinds: { kind: string; category: string }[];
  branches: { branch: string; category: string }[];
  aiTool: boolean;
  source: LvLineSource;
  mappedAt: string;
  // Task A2가 쓰는 칸: 규칙 대체 답·못 정함·실패의 까닭(null | llm_off | no_key | …). 웹은 점수에 쓰지 않는다.
  cause: string | null;
}

// lines/postings.json: 공고 번호 → 그 공고 필수·우대 줄의 키(중복 없음).
export interface LvPostingIndex {
  schema: "lv-stat-postings/1";
  updatedAt: string;
  postings: Record<
    string,
    { jobId: string; lineKeys: string[]; mappedAt: string }
  >;
}

// 관리자 줄 목록(GET /api/lv-stat/mapping/lines)의 종류: 카테고리 변수에 해당하지 못함(excluded·reason none),
// 못 정함(undecided), 실패(failed).
export type LvLineListStatus = "excluded_none" | "undecided" | "failed";

// 관리자 줄 목록의 한 쪽. total은 그 종류의 줄 수, offset은 이 쪽의 시작이다. 줄마다 그 줄이 있는 공고 수
// (postingCount)와 앞 공고 몇 개의 링크, 첫 공고 상세에서 그때 찾은 줄 글(text, 못 찾으면 null)이다.
export interface LvMappingLines {
  status: LvLineListStatus;
  total: number;
  offset: number;
  items: {
    lineKey: string;
    source: LvLineSource;
    postingCount: number;
    postings: { jobId: string; href: string }[];
    text: string | null;
  }[];
}

// report.json의 llm과 byModel 칸마다 같은 일곱 칸이다(Task A7·A9가 씀). usd 말고는 0 이상 정수다.
// timeouts = 답이 없는 클라이언트 시간 초과 수, cacheWriteTokens·cacheReadTokens = 프롬프트 캐시 토큰 수.
export interface LvSpend {
  calls: number;
  timeouts: number;
  inputTokens: number;
  outputTokens: number;
  cacheWriteTokens: number;
  cacheReadTokens: number;
  usd: number;
}

// lines/report.json: 공고 줄 매핑의 점검 숫자(수뿐이고 글은 없다).
export interface LvMappingReport {
  schema: "lv-stat-report/1";
  updatedAt: string;
  // 색인의 공고 수와 서로 다른 줄 키 수
  postings: number;
  lines: number;
  // 백엔드 목록의 공고 수와, 목록을 끝까지 받았는지
  listed: number;
  listComplete: boolean;
  // 이번 실행에서 상세를 받지 못한 공고, 시간 상한·연속 실패·끊김으로 받지 않은 공고
  postingsFailed: number;
  postingsPending: number;
  byStatus: {
    mapped: number;
    excluded_qsh: number;
    excluded_none: number;
    undecided: number;
    failed: number;
  };
  // bySource·byCategory·topNames([이름, 줄 수])는 mapped 줄만 센다.
  bySource: { team: number; rule: number; llm: number };
  byCategory: Record<LvCategoryCode, number>;
  byCause: Record<string, number>;
  topNames: [string, number][];
  // pendingLines: 다음 실행이 LLM을 쓸 수 있으면 보낼 줄 수, estimateUsd: 그 줄의 추정 금액
  llm: LvSpend & {
    capUsd: number;
    capReached: boolean;
    byModel: Record<string, LvSpend>;
    pendingLines: number;
    estimateUsd: number;
  };
  // complete는 목록이 완전하고 남은 공고·실패한 공고가 없고 끊기지 않았을 때만 참이다.
  run: { startedAt: string; finishedAt: string; complete: boolean };
}
