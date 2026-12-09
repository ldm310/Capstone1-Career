import { programmingLanguageCategoryName } from "@/lib/skill-categories";
import type { LvCategoryCode } from "@/types/lv-stat";

export type Aggregation =
  "sum" | "union" | "period" | "average" | "maximum" | "score" | "gate";
export type EvidenceRule = {
  label: string;
  unit: string;
  explanation: string;
  aggregation: Aggregation;
  thresholds?: number[];
};

// s2/calc.py FIXED·SPEC와 subset.variables의 저장 필드. 측정값과 최종 LV는 프로필에서만 읽는다.
export const groups = {
  L: ["prog.commits", "prog.lines", "prog.period"],
  O: ["deploy.repos", "deploy.period"],
  B: [
    "backend.gate",
    "backend.login",
    "backend.was",
    "backend.api",
    "backend.log",
    "database.depth",
    "deploy.lv",
  ],
  E: ["dataeng.dags", "dataeng.period"],
  D: ["database.depth", "database.tables", "database.period"],
  F: ["api_calls", "data_io", "events"],
  A: ["ai.integrations", "ai.techniques", "ai.features"],
} as const;
export type Metric = (typeof groups)[LvCategoryCode][number];
export const names: Record<LvCategoryCode, string> = {
  L: programmingLanguageCategoryName,
  O: "운영 배포",
  B: "백엔드 개발",
  E: "데이터 엔지니어",
  D: "데이터베이스",
  F: "프론트엔드 앱",
  A: "AI 기술",
};

const activityPeriod =
  "활동일을 날짜순으로 모아 연속한 두 활동일 사이가 30일을 넘으면 구간을 나눕니다. 각 구간의 첫날과 마지막 날을 포함한 일수를 더합니다.";

export const rules: Record<Metric, EvidenceRule> = {
  "prog.commits": {
    label: "커밋 수",
    unit: "회",
    aggregation: "sum",
    thresholds: [1, 7, 30, 180, 365],
    explanation: "이 언어의 코드를 직접 변경한 커밋을 셉니다.",
  },
  "prog.lines": {
    label: "변경 줄 수",
    unit: "줄",
    aggregation: "sum",
    thresholds: [1, 200, 1000, 5000, 25000],
    explanation: "이 언어에서 직접 변경한 코드 줄을 셉니다.",
  },
  "prog.period": {
    label: "활동 기간",
    unit: "일",
    aggregation: "period",
    thresholds: [1, 7, 30, 150, 300],
    explanation: "이 언어의 " + activityPeriod,
  },
  "deploy.repos": {
    label: "배포 저장소 수",
    unit: "개",
    aggregation: "sum",
    thresholds: [1, 2, 3, 5, 8],
    explanation: "배포 작업에 참여한 저장소를 셉니다.",
  },
  "deploy.period": {
    label: "배포 기간",
    unit: "일",
    aggregation: "average",
    thresholds: [1, 7, 50, 150, 250],
    explanation: "배포한 저장소별 운영 기간의 평균을 사용합니다.",
  },
  "dataeng.dags": {
    label: "DAG 수",
    unit: "개",
    aggregation: "sum",
    thresholds: [1, 2, 5, 10, 20],
    explanation: "데이터 처리 작업의 실행 순서를 정의한 DAG를 셉니다.",
  },
  "dataeng.period": {
    label: "활동 기간",
    unit: "일",
    aggregation: "period",
    thresholds: [1, 7, 30, 100, 250],
    explanation: "데이터 엔지니어링 " + activityPeriod,
  },
  "database.depth": {
    label: "데이터베이스 깊이",
    unit: "단계",
    aggregation: "maximum",
    explanation:
      "데이터베이스 구현에서 확인된 가장 높은 깊이 단계를 사용합니다.",
  },
  "database.tables": {
    label: "설계 테이블 수",
    unit: "개",
    aggregation: "sum",
    thresholds: [1, 3, 8, 20, 50],
    explanation: "직접 설계한 테이블을 셉니다.",
  },
  "database.period": {
    label: "활동 기간",
    unit: "일",
    aggregation: "period",
    thresholds: [1, 7, 30, 120, 250],
    explanation: "데이터베이스 " + activityPeriod,
  },
  api_calls: {
    label: "API 연동 수",
    unit: "개",
    aggregation: "union",
    thresholds: [1, 3, 10, 30, 100],
    explanation: "코드에서 연동한 API를 중복 없이 셉니다.",
  },
  data_io: {
    label: "데이터 송수신 수",
    unit: "개",
    aggregation: "sum",
    thresholds: [1, 3, 10, 30, 100],
    explanation: "저장소별로 확인된 데이터 송수신 항목을 셉니다.",
  },
  events: {
    label: "이벤트 처리 수",
    unit: "개",
    aggregation: "sum",
    thresholds: [1, 10, 30, 100, 300],
    explanation: "사용자 이벤트를 처리하는 구현을 셉니다.",
  },
  "ai.integrations": {
    label: "AI 연동 수",
    unit: "개",
    aggregation: "union",
    thresholds: [1, 2, 4, 8, 15],
    explanation: "AI 연동 항목을 중복 없이 셉니다.",
  },
  "ai.techniques": {
    label: "AI 기법 수",
    unit: "개",
    aggregation: "union",
    explanation:
      "LLM과 ML 기법 수를 각각 단계로 바꿔 높은 단계를 사용합니다. 1~5단계의 시작값은 LLM 1·2·3·5·7개, ML 1·2·3·4·6개입니다.",
  },
  "ai.features": {
    label: "AI 기능 수",
    unit: "개",
    aggregation: "union",
    thresholds: [1, 2, 3, 5, 8],
    explanation:
      "사용자가 접근하는 화면·요청·자동 작업 단위로 AI 기능을 셉니다.",
  },
  "backend.gate": {
    label: "백엔드 게이트",
    unit: "개",
    aggregation: "gate",
    explanation:
      "본인이 작성한 백엔드 API 기준을 통과한 저장소 수입니다. 하나 이상이면 백엔드 성분을 평가합니다.",
  },
  "backend.login": {
    label: "로그인·보안",
    unit: "점",
    aggregation: "score",
    explanation: "로그인과 접근 제어에서 확인된 항목의 5점 환산 점수입니다.",
  },
  "backend.was": {
    label: "WAS",
    unit: "점",
    aggregation: "score",
    explanation: "서버 설정과 실행 방식에서 확인된 항목의 5점 환산 점수입니다.",
  },
  "backend.api": {
    label: "API",
    unit: "점",
    aggregation: "score",
    explanation: "API 구현에서 확인된 항목의 5점 환산 점수입니다.",
  },
  "backend.log": {
    label: "로그",
    unit: "점",
    aggregation: "score",
    explanation: "로깅과 오류 추적에서 확인된 항목의 5점 환산 점수입니다.",
  },
  "deploy.lv": {
    label: "운영 배포 LV",
    unit: "점",
    aggregation: "score",
    explanation: "운영 배포 카테고리의 저장된 LV를 사용합니다.",
  },
};

export const sourceDescriptions: Record<Aggregation, string> = {
  sum: "저장소별 측정값입니다.",
  union:
    "저장소별 항목 수입니다. 여러 저장소에 겹치는 항목은 전체 값에서 한 번만 셉니다.",
  period:
    "저장소별 활동 기간입니다. 전체 기간은 모든 저장소의 날짜를 함께 계산하므로 여러 저장소의 활동일이 한 구간으로 이어질 수 있습니다.",
  average: "저장소별 운영 기간입니다. 전체 값은 이 기간들의 평균입니다.",
  maximum:
    "저장소에서 확인한 깊이입니다. 전체 값에는 가장 높은 단계를 사용합니다.",
  score: "확인 항목별로 저장소를 표시합니다.",
  gate: "게이트 평가에 사용된 저장소 내역입니다.",
};

export const checks = {
  "backend.login": {
    SEC1: { label: "로그인 기본 구현", max: 1 },
    SEC2: { label: "접근 제어", max: 1 },
    SEC3: { label: "권한 분리", max: 1 },
    SEC4: { label: "본인 확인", max: 2 },
    SEC5: { label: "토큰·세션 수명", max: 1 },
    SEC6: { label: "비밀값 보호", max: 1 },
    SEC7: { label: "보안 테스트", max: 2 },
  },
  "backend.was": {
    WAS1: { label: "서버 기본 구현", max: 1 },
    WAS2: { label: "환경별 설정", max: 1 },
    WAS3: { label: "운영 환경 실행", max: 1 },
    WAS4: { label: "백그라운드 작업", max: 1 },
    WAS5: { label: "공통 요청 처리", max: 2 },
  },
  "backend.api": {
    API1: { label: "API 기본 구현", max: 1 },
    API2: { label: "API 주소 규칙", max: 1 },
    API3: { label: "입력 검사", max: 1 },
    API4: { label: "응답 필드 선택", max: 1 },
    API5: { label: "오류 응답 통일", max: 1 },
    API6: { label: "목록 페이지 나누기", max: 1 },
    API7: { label: "외부 API 호출 처리", max: 1 },
    API8: { label: "캐시", max: 1 },
    API9: { label: "API 테스트", max: 2 },
  },
  "backend.log": {
    LOG1: { label: "로깅 라이브러리 사용", max: 1 },
    LOG2: { label: "예외 로그", max: 1 },
    LOG3: { label: "요청 로그", max: 1 },
    LOG4: { label: "운영 로그 설정", max: 1 },
    LOG5: { label: "요청 추적 ID", max: 2 },
    LOG6: { label: "오류 원인 기록", max: 2 },
  },
} as const;

export const techniqueThresholds = {
  llm: [1, 2, 3, 5, 7],
  ml: [1, 2, 3, 4, 6],
};
