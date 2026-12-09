import { createHash } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import type {
  LvAnyProfile,
  LvCategory,
  LvLineName,
  LvLineRecord,
  LvLineRelation,
  LvMappingReport,
  LvPostingIndex,
  LvProfile,
  LvProfileV2,
  LvSubLevel,
} from "@/types/lv-stat";

// LV 프로필 2판(lv-stat/service/CONTRACT.md, 약속 C3)과 공고 줄 기록(약속 C2) 합성 자료(지어낸 값).
// 공고 글·실제 계정 없음. 뒤 작업의 기대값이 모두 이 값에서 나온다.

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
    // 작업자는 done·cut 프로필에 정의의 종류·갈래 칸을 모두 쓰고, 쓰지 않은 것은 lv 0 칸(ZERO_ENTRY,
    // repos 0)이다. 여기서는 B byBranch의 batch와 D byKind의 nosql이 그 칸이다.
    categories: {
      L: {
        name: "프로그래밍 언어 활용",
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
        byBranch: { async: sub(1.2), batch: sub(0, 0) },
        byLanguage: { Java: sub(2.2), Python: sub(0.8) },
      },
      E: { name: "데이터 엔지니어", lv: 0, unknown: 0, ...none() },
      D: {
        name: "데이터베이스",
        lv: 3.0,
        unknown: 0,
        ...none(),
        byTech: { MySQL: sub(2.6), PostgreSQL: sub(3.0) },
        byKind: { rdbms: sub(3.0), nosql: sub(0, 0) },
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

// HTTP 계약 시험의 기대값. 합성 원본에 진단 필드나 추가 카테고리가 있어도 공개 응답의 키는 고정이다.
export function expectedMemberProfile(p: LvAnyProfile) {
  const summary = ({ name, lv }: LvCategory) => ({ name, lv });
  const { L, O, B, E, D, F, A } = p.categories;
  return {
    schema: p.schema,
    login: p.login,
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    repos: {
      found: p.repos.found,
      analyzed: p.repos.analyzed,
      failed: p.repos.failed,
    },
    categories: {
      L: { name: "프로그래밍 언어 활용", lv: L.lv },
      O: summary(O),
      B: summary(B),
      E: summary(E),
      D: summary(D),
      F: summary(F),
      A: summary(A),
    },
    ...(p.schema === "lv-stat-profile/2" ? { phase2: p.phase2 } : {}),
  };
}

// 작업자처럼 <dataDir>/lv-stat/profiles/<profileKey>.json에 프로필을 준 그대로 쓰고(폴더 0700, 파일 0600) 그 경로를
// 돌려준다. profileKey는 sha256(namespace + ":" + subjectId)의 16진수 앞 32자다(CONTRACT.md). 웹의 profileKey를
// 부르지 않고 여기서 따로 센다.
export async function writeProfile(
  dataDir: string,
  p: LvAnyProfile,
): Promise<string> {
  const dir = path.join(dataDir, "lv-stat", "profiles");
  await mkdir(dir, { recursive: true, mode: 0o700 });
  const profileKey = createHash("sha256")
    .update(`${p.namespace}:${p.subjectId}`)
    .digest("hex")
    .slice(0, 32);
  const file = path.join(dir, `${profileKey}.json`);
  await writeFile(file, JSON.stringify(p), { mode: 0o600 });
  return file;
}

// 줄 키: n을 16진수로 써 64자로 채운 글(진짜 sha256은 아니지만 웹이 받는 꼴이다).
export const key = (n: number): string => n.toString(16).padStart(64, "0");

export const name = (
  name: string,
  kind: string,
  category: string,
  relation: LvLineRelation = "all",
): LvLineName => ({ name, kind, category, relation });

// 줄 기록 하나. 기본은 규칙으로 정한 mapped 줄이고, fields로 칸을 바꾼다. 배열은 부를 때마다 새로 만든다.
export function line(n: number, fields?: Partial<LvLineRecord>): LvLineRecord {
  return {
    schema: "lv-stat-line/1",
    lineKey: key(n),
    mapVersion: "2026-11-28.1/rules-1",
    status: "mapped",
    reason: null,
    categories: [],
    names: [],
    kinds: [],
    branches: [],
    aiTool: false,
    source: "rule",
    mappedAt: "2026-11-28T00:00:00.000Z",
    cause: null,
    ...fields,
  };
}

// 색인의 시각은 작업자 now_iso 꼴(초까지, Z)로 고정한다.
const indexTime = "2026-11-28T00:00:00Z";

// 작업자(lines.py LineStore)처럼 <dataDir>/lv-stat/lines/에 줄 기록(<lineKey>.json)을 쓰고 공고 색인(postings.json)을
// 쓴다(폴더 0700, 파일 0600). postings는 공고 번호 → 줄 키이고, 기록은 준 그대로(모양이 틀려도) 쓴다.
export async function writeLines(
  dataDir: string,
  postings: Record<string, string[]>,
  records: LvLineRecord[],
): Promise<void> {
  const dir = path.join(dataDir, "lv-stat", "lines");
  await mkdir(dir, { recursive: true, mode: 0o700 });
  for (const record of records)
    await writeFile(
      path.join(dir, `${record.lineKey}.json`),
      JSON.stringify(record),
      { mode: 0o600 },
    );
  const index: LvPostingIndex = {
    schema: "lv-stat-postings/1",
    updatedAt: indexTime,
    postings: Object.fromEntries(
      Object.entries(postings).map(([id, lineKeys]) => [
        id,
        { jobId: `be:${id}`, lineKeys, mappedAt: indexTime },
      ]),
    ),
  };
  await writeFile(path.join(dir, "postings.json"), JSON.stringify(index), {
    mode: 0o600,
  });
}

// lines/report.json 합성 값. 다 끝난 실행(run.complete 참)이라 상세 실패·남은 공고가 0이다(Task A9).
export function mappingReport(): LvMappingReport {
  return {
    schema: "lv-stat-report/1",
    updatedAt: "2026-11-28T02:00:00Z",
    postings: 12,
    lines: 100,
    listed: 13,
    listComplete: true,
    postingsFailed: 0,
    postingsPending: 0,
    byStatus: {
      mapped: 60,
      excluded_qsh: 10,
      excluded_none: 20,
      undecided: 7,
      failed: 3,
    },
    bySource: { team: 30, rule: 20, llm: 10 },
    byCategory: { L: 12, O: 9, B: 30, E: 4, D: 15, F: 3, A: 6 },
    byCause: {
      llm_off: 7,
      no_key: 0,
      no_sdk: 0,
      cap_reached: 0,
      key_rejected: 0,
      api_error: 2,
      bad_output: 1,
      refusal: 0,
    },
    topNames: [
      ["Java", 14],
      ["Spring", 11],
    ],
    llm: {
      calls: 4,
      timeouts: 0,
      inputTokens: 12000,
      outputTokens: 3000,
      cacheWriteTokens: 0,
      cacheReadTokens: 0,
      usd: 0.0426,
      capUsd: 10,
      capReached: false,
      byModel: {
        "claude-sonnet-5-5": {
          calls: 3,
          timeouts: 0,
          inputTokens: 9000,
          outputTokens: 2400,
          cacheWriteTokens: 0,
          cacheReadTokens: 0,
          usd: 0.042,
        },
        "claude-haiku-5-5": {
          calls: 1,
          timeouts: 0,
          inputTokens: 3000,
          outputTokens: 600,
          cacheWriteTokens: 0,
          cacheReadTokens: 0,
          usd: 0.0006,
        },
      },
      pendingLines: 10,
      estimateUsd: 0.031,
    },
    run: {
      startedAt: "2026-11-28T01:00:00Z",
      finishedAt: "2026-11-28T02:00:00Z",
      complete: true,
    },
  };
}
