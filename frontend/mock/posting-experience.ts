import examples from "./reviewed-keyword-examples.json";
import { studyDemoJobs } from "@/lib/study-prototype";
import type { SavedPostingLevel } from "@/types/posting-level";
import type { PublicJob } from "@/types/public-job";

// One public, deterministic preview. These values match the local demo fixture,
// not the current viewer's account or a real applicant cohort.
const scores: Record<string, [number, number]> = {
  L: [34, 91],
  B: [26, 88],
  D: [94, 88],
  O: [63, 50],
  Q: [26, 76],
  F: [52, 55],
};
export const experienceLevels: SavedPostingLevel[] = examples.examples.map(
  (keyword) => ({
    keywordId: keyword.id,
    text: keyword.text,
    categoryCodes: keyword.categoryCodes,
    score: scores[keyword.categoryCodes[0]][0],
    referenceScore: scores[keyword.categoryCodes[0]][1],
    referenceKind: "SYNTHETIC_APPLICANTS",
    evaluationKind: "DEMO",
    evaluatedAt: "2026-11-23T00:00:00+09:00",
  }),
);
export const experienceBasicLevels = {
  L: 1.7,
  B: 1.3,
  D: 4.7,
  E: 2.1,
  O: 3.15,
  F: 2.6,
  A: 1.8,
};
export const experienceFocus = [
  {
    seq: 1,
    focus: "API 입력 검증",
    criterion: "잘못된 입력을 걸러내고 오류 응답을 테스트한 경험",
    score: 76,
    evaluationEvidence: {
      project: "request-service",
      path: "tests/api/requests.test.ts",
      observation:
        "필수 입력 누락과 잘못된 형식에 각각 400 응답이 오는지 확인했습니다.",
    },
  },
  {
    seq: 2,
    focus: "중복 요청 방지",
    criterion: "같은 요청이 반복돼도 데이터가 한 번만 저장되도록 구현한 경험",
    score: 92,
    evaluationEvidence: {
      project: "request-service",
      path: "src/requests/idempotency.ts",
      observation: "같은 요청 키가 다시 들어오면 기존 처리 결과를 반환합니다.",
    },
  },
  {
    seq: 3,
    focus: "조회 성능 개선",
    criterion: "인덱스 또는 캐시 적용 전후의 응답 시간을 비교한 경험",
    score: 64,
    evaluationEvidence: {
      project: "request-service",
      path: "docs/query-performance.md",
      observation: "인덱스 적용 전후의 조회 시간을 기록했습니다.",
    },
  },
];
export const experienceJob: PublicJob = {
  ...studyDemoJobs[0],
  experience: ["experienced"],
  closesAt: null,
  postedAt: null,
  posting: [
    { title: "주요 업무", items: ["웹 서비스 API 개발과 유지보수"] },
    {
      title: "자격요건",
      items: examples.examples
        .filter((item) =>
          item.categoryCodes.some((code) => ["B", "D", "L"].includes(code)),
        )
        .map((item) => item.text),
    },
    {
      title: "우대사항",
      items: examples.examples
        .filter((item) =>
          item.categoryCodes.some((code) => ["O", "Q", "F"].includes(code)),
        )
        .map((item) => item.text),
    },
  ],
};
