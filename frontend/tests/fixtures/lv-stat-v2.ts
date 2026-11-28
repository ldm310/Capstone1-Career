import type {
  LvCategory,
  LvProfile,
  LvProfileV2,
  LvSubLevel,
} from "@/types/lv-stat";

// LV 프로필 2판(lv-stat/service/CONTRACT.md, 약속 C3) 합성 자료(지어낸 값). 공고 글·실제 계정 없음.
// 뒤 작업의 기대값이 모두 이 값에서 나온다.

// 기술·종류·갈래·언어 하나의 값. lv가 null이면 모름 1개다.
export const sub = (lv: number | null, repos = 1): LvSubLevel => ({
  lv,
  unknown: lv === null ? 1 : 0,
  repos,
});

// 빈 칸. 부를 때마다 새 객체를 만들어 카테고리·프로필끼리 안 객체를 함께 쓰지 않는다.
const none = () => ({ byTech: {}, byKind: {}, byBranch: {}, byLanguage: {} });

export function v2Profile(
  subjectId = "synthetic-subject",
  patch?: (p: LvProfileV2) => void,
): LvProfileV2 {
  const p: LvProfileV2 = {
    schema: "lv-stat-profile/2",
    method: "lv-stat-s2-20261128",
    dictVersion: "2026-11-28.1",
    phase2: "done",
    labels: ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"],
    namespace: "staging",
    subjectId,
    login: "synthetic-user",
    jobId: "00000000-0000-4000-8000-000000000002",
    analyzedAt: "2026-11-28T01:00:00.000Z",
    repos: { found: 2, analyzed: 2, failed: 0, notes: [] },
    categories: {
      L: {
        name: "프로그래밍 활용",
        lv: 3.5,
        unknown: 0,
        languages: { Java: 2.5, Python: 3.5 },
        best: "Python",
        byTech: {},
        byKind: {},
        byBranch: {},
      },
      O: {
        name: "운영 배포",
        lv: 1.5,
        unknown: 0,
        ...none(),
        byTech: { AWS: sub(1.0), Docker: sub(1.5, 2) },
        byKind: { cloud: sub(1.0) },
      },
      // Redis는 항목이 lv null이다. 작업자는 이런 이름을 detectable에 넣지 않지만, 넣어도 웹은 모름으로 본다.
      B: {
        name: "백엔드 개발",
        lv: 2.0,
        unknown: 1,
        byTech: {
          Spring: sub(2.4),
          "Spring Boot": sub(2.4),
          Redis: sub(null),
        },
        byKind: { backend_framework: sub(2.4) },
        byBranch: { async: sub(1.2) },
        byLanguage: { Java: sub(2.2), Python: sub(0.8) },
      },
      E: { name: "데이터 엔지니어", lv: 0, unknown: 0, ...none() },
      D: {
        name: "데이터베이스",
        lv: 3.0,
        unknown: 0,
        ...none(),
        byTech: { MySQL: sub(2.6), PostgreSQL: sub(3.0) },
        byKind: { rdbms: sub(3.0) },
      },
      F: { name: "프론트엔드 앱", lv: null, unknown: 2, ...none() },
      A: {
        name: "AI 기술",
        lv: 1.0,
        unknown: 0,
        ...none(),
        byTech: { LangChain: sub(1.0) },
        byBranch: { llm: sub(1.0) },
      },
    },
    usedTechs: [
      "Java",
      "Python",
      "Spring",
      "Spring Boot",
      "Redis",
      "AWS",
      "Docker",
      "MySQL",
      "PostgreSQL",
      "LangChain",
      "React",
    ],
    detectable: {
      O: ["AWS", "GCP", "Docker", "Kubernetes"],
      B: ["Spring", "Spring Boot", "Express", "Redis"],
      E: ["Kafka", "Airflow"],
      D: ["MySQL", "PostgreSQL", "Redis", "MongoDB"],
      F: ["React", "Vue"],
      A: ["LangChain", "PyTorch"],
    },
    aiTool: { prStage: 0, trace: true },
  };
  patch?.(p);
  return p;
}

// 1판 프로필: v2Profile과 같은 카테고리 name·lv·unknown·L.languages·best이고, 1판 칸만 있다.
// 계정(login)은 v2Profile과 다르다. 경쟁자 시험의 나는 v2Profile 계정이라, 같으면 1판 프로필이
// '2판만' 규칙이 아니라 '같은 계정' 규칙으로 빠져 그 시험이 실패할 수 없다.
export function v1Profile(subjectId = "synthetic-subject"): LvProfile {
  const p = v2Profile(subjectId);
  const v1Category = ({ name, lv, unknown }: LvCategory): LvCategory => ({
    name,
    lv,
    unknown,
  });
  const { L, O, B, E, D, F, A } = p.categories;
  return {
    schema: "lv-stat-profile/1",
    method: "lv-stat-s2-20261127",
    labels: p.labels,
    namespace: p.namespace,
    subjectId: p.subjectId,
    login: "synthetic-v1-user",
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    repos: p.repos,
    categories: {
      L: { ...v1Category(L), languages: L.languages, best: L.best },
      O: v1Category(O),
      B: v1Category(B),
      E: v1Category(E),
      D: v1Category(D),
      F: v1Category(F),
      A: v1Category(A),
    },
  };
}
