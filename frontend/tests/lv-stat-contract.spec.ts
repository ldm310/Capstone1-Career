import { parseGithubAccount } from "@/lib/lv-stat/github-account";
import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  chmod,
  mkdir,
  mkdtemp,
  readFile,
  readdir,
  rename,
  rm,
  stat,
  writeFile,
} from "node:fs/promises";
import { createServer, type Server } from "node:http";
import { registerHooks } from "node:module";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import type * as KeywordsRoute from "@/app/api/jobs/keywords/route";
import type * as MyLevelsRoute from "@/app/api/jobs/my-levels/route";
import type * as AnalysisRoute from "@/app/api/lv-stat/analysis/route";
import { detectLanguages, scoreKeyword } from "@/lib/lv-stat/score";
import type * as DemoAccount from "@/lib/server/demo-account";
import type * as JobKeywords from "@/lib/server/job-keywords";
import type * as LvStore from "@/lib/server/lv-stat";
import type * as ProfileLevels from "@/lib/server/profile-levels";
import type * as Store from "@/lib/server/store";
import examples from "@/mock/reviewed-keyword-examples.json";
import type {
  LvAnyProfile,
  LvCategory,
  LvCategoryCode,
  LvJob,
  LvProfile,
} from "@/types/lv-stat";
import {
  loadContractModule,
  captureErrors,
  closeDb,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import {
  expectedMemberProfile,
  key,
  line,
  name,
  v1Profile,
  v2Profile,
  writeLines,
} from "./fixtures/lv-stat-v2";

// lib/server 모듈의 `import "server-only"`를 Node에서 빈 모듈로 잇고, 이 파일의 시험이 끝나면 되돌린다
// (fixtures/contract-hooks.ts). 그런 모듈은 시험 안에서 동적 import로 읽는다.
const deregisterServerOnly = registerServerOnlyHook();
test.afterAll(deregisterServerOnly);

// memberRole의 실제 세션 주체·namespace 조회에만 응답하는 합성 DB. 포트 연결 없이 ADMIN과 조회 실패를 재현한다.
async function withRoleStore<T>(admin: string | Error, read: () => Promise<T>) {
  const shared = globalThis as { careerLevelPool?: unknown };
  const pool = shared.careerLevelPool;
  const url = process.env.CAREER_PROFILE_DATABASE_URL;
  process.env.CAREER_PROFILE_DATABASE_URL = "synthetic-role-fixture";
  shared.careerLevelPool = {
    query: async (_sql: string, [namespace, subject]: string[]) => {
      if (admin instanceof Error) throw admin;
      return {
        rows: [
          {
            app_role:
              namespace === "staging" && subject === admin ? "ADMIN" : "MEMBER",
          },
        ],
      };
    },
  };
  try {
    return await read();
  } finally {
    if (pool === undefined) delete shared.careerLevelPool;
    else shared.careerLevelPool = pool;
    if (url === undefined) delete process.env.CAREER_PROFILE_DATABASE_URL;
    else process.env.CAREER_PROFILE_DATABASE_URL = url;
  }
}

async function withApplicationPool<T>(
  applicants: (string | { subject_id: string; is_accepted: boolean })[] | Error,
  read: (attempts: () => number) => Promise<T>,
) {
  const shared = globalThis as { careerLevelPool?: unknown };
  const previousPool = shared.careerLevelPool;
  const url = process.env.CAREER_PROFILE_DATABASE_URL;
  const store = process.env.CAREER_ACCOUNT_STORE;
  let attempts = 0;
  process.env.CAREER_ACCOUNT_STORE = "rds";
  process.env.CAREER_PROFILE_DATABASE_URL = "synthetic-applications";
  shared.careerLevelPool = {
    async query(sql: string) {
      if (sql.includes("career_lv_member")) return { rows: [] };
      if (!sql.includes("career_job_application"))
        throw new Error("unexpected query");
      attempts++;
      if (applicants instanceof Error) throw applicants;
      return {
        rows: applicants.map((applicant) =>
          typeof applicant === "string"
            ? { subject_id: applicant, is_accepted: null }
            : applicant,
        ),
      };
    },
  };
  try {
    return await read(() => attempts);
  } finally {
    if (previousPool === undefined) delete shared.careerLevelPool;
    else shared.careerLevelPool = previousPool;
    if (url === undefined) delete process.env.CAREER_PROFILE_DATABASE_URL;
    else process.env.CAREER_PROFILE_DATABASE_URL = url;
    if (store === undefined) delete process.env.CAREER_ACCOUNT_STORE;
    else process.env.CAREER_ACCOUNT_STORE = store;
  }
}

type OtherCode = Exclude<LvCategoryCode, "L">;
const names: Record<OtherCode, string> = {
  O: "운영 배포",
  B: "백엔드 개발",
  E: "데이터 엔지니어",
  D: "데이터베이스",
  F: "프론트엔드 앱",
  A: "AI 기술",
};

// 합성 프로필(CONTRACT.md 모양). L은 Java 3.3·Python 2.0이고 가장 높은 언어는 Java다.
// 나머지 카테고리는 준 LV(null이면 판정 불가)이고, 주지 않으면 0.0이다.
function profile(
  lvs: Partial<Record<OtherCode, number | null>> = {},
): LvProfile {
  const box = (code: OtherCode): LvCategory => {
    const lv = lvs[code];
    return { name: names[code], lv: lv === undefined ? 0 : lv, unknown: 0 };
  };
  return {
    schema: "lv-stat-profile/1",
    method: "lv-stat-s2-20261127",
    labels: ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"],
    namespace: "staging",
    subjectId: "synthetic-subject",
    login: "synthetic-user",
    jobId: "00000000-0000-4000-8000-000000000000",
    analyzedAt: "2026-11-28T00:00:00+09:00",
    repos: { found: 1, analyzed: 1, failed: 0, notes: [] },
    categories: {
      L: {
        name: "프로그래밍 언어 활용",
        lv: 3.3,
        unknown: 0,
        languages: { Java: 3.3, Python: 2.0 },
        best: "Java",
      },
      O: box("O"),
      B: box("B"),
      E: box("E"),
      D: box("D"),
      F: box("F"),
      A: box("A"),
    },
  };
}

// L 언어만 바꾼 합성 프로필. lv·best(가장 높은 언어)는 시험에서 손으로 준다.
function withLanguages(
  languages: Record<string, number>,
  lv: number,
  best: string,
): LvProfile {
  const p = profile();
  return {
    ...p,
    categories: {
      ...p.categories,
      L: { ...p.categories.L, lv, languages, best },
    },
  };
}

function scoreOf(p: LvProfile, text: string, categoryCodes: string[]) {
  return scoreKeyword(p, { text, categoryCodes });
}

// CONTRACT의 profileKey를 시험에서 따로 계산한다: sha256(namespace + ":" + subjectId)의 앞 32자.
const contractKey = (namespace: string, subjectId: string) =>
  createHash("sha256")
    .update(`${namespace}:${subjectId}`)
    .digest("hex")
    .slice(0, 32);

// 아무도 듣지 않는 로컬 포트(연결 거부)
async function closedPort() {
  const probe = createServer();
  await new Promise<void>((resolve) => probe.listen(0, "127.0.0.1", resolve));
  const { port } = probe.address() as AddressInfo;
  await new Promise<void>((resolve) => probe.close(() => resolve()));
  return `http://127.0.0.1:${port}`;
}

test.describe("score", () => {
  test("Java but not JavaScript", () => {
    expect(detectLanguages("Java/Spring 경험")).toEqual(["Java"]);
    expect(detectLanguages("JavaScript 경험")).toEqual(["JavaScript"]);
  });

  test("Korean names", () => {
    expect(detectLanguages("자바 또는 파이썬")).toEqual(["Java", "Python"]);
    expect(detectLanguages("자바스크립트")).toEqual(["JavaScript"]);
  });

  test("Go and C are case-sensitive words", () => {
    expect(detectLanguages("Go 언어")).toEqual(["Go"]);
    expect(detectLanguages("go to market")).toEqual([]);
    expect(detectLanguages("C/C++")).toEqual(["C", "C++"]);
    expect(detectLanguages("C#")).toEqual(["C#"]);
  });

  test("JavaScript written with a space is not Java", () => {
    expect(detectLanguages("Java Script 경험")).toEqual(["JavaScript"]);
    expect(detectLanguages("자바 스크립트 경험")).toEqual(["JavaScript"]);
  });

  test("C inside B2C or Objective-C is not C", () => {
    expect(detectLanguages("B2C 서비스 개발")).toEqual([]);
    expect(detectLanguages("Swift, Objective-C 경험")).toEqual([
      "Swift",
      "Objective-C",
    ]);
    expect(detectLanguages("C언어 가능자")).toEqual(["C"]);
  });

  test("SQL is a language, MySQL and NoSQL are not", () => {
    expect(detectLanguages("SQL 활용 능력")).toEqual(["SQL"]);
    expect(detectLanguages("PL/SQL 또는 T-SQL")).toEqual(["SQL"]);
    expect(detectLanguages("MySQL, PostgreSQL, NoSQL, SQLite")).toEqual([]);
  });

  test("R is a word on its own, not in R&D, AR/VR or R-CNN", () => {
    expect(detectLanguages("Python 또는 R 활용")).toEqual(["Python", "R"]);
    expect(detectLanguages("Python/R 분석")).toEqual(["Python", "R"]);
    expect(detectLanguages("R언어 통계 분석")).toEqual(["R"]);
    expect(detectLanguages("R&D 경험, R&R 정의")).toEqual([]);
    expect(detectLanguages("AR/VR 서비스, Faster R-CNN")).toEqual([]);
  });

  test("Shell takes Bash and Korean names, PowerShell is its own", () => {
    const rows: [string, string[]][] = [
      ["Shell, Python 스크립트 작성", ["Python", "Shell"]],
      ["Bash 스크립트", ["Shell"]],
      ["리눅스 쉘 스크립트", ["Shell"]],
      ["유닉스셸 명령", ["Shell"]],
      ["PowerShell 스크립트", ["PowerShell"]],
      ["Power Shell 스크립트", ["PowerShell"]],
      ["파워쉘 스크립트", ["PowerShell"]],
      ["파워 셸 스크립트", ["PowerShell"]],
    ];
    for (const [text, want] of rows)
      expect(detectLanguages(text), text).toEqual(want);
  });

  test("dictionary returns Linguist names", () => {
    const rows: [string, string[]][] = [
      ["JAVA, python 개발", ["Java", "Python"]],
      ["Java8 또는 Python3", ["Java", "Python"]],
      ["코틀린과 타입스크립트", ["Kotlin", "TypeScript"]],
      ["Golang, Rust", ["Go", "Rust"]],
      ["GoLang", ["Go"]],
      ["c++, c#", ["C++", "C#"]],
      [
        "Swift, Dart, Ruby, PHP7, Scala",
        ["Swift", "Dart", "Ruby", "PHP", "Scala"],
      ],
      ["Lua, Groovy, CUDA11", ["Lua", "Groovy", "Cuda"]],
      ["C#, F#", ["C#", "F#"]],
    ];
    for (const [text, want] of rows)
      expect(detectLanguages(text), text).toEqual(want);
  });

  test("multi-category mean", () => {
    expect(
      scoreOf(profile({ B: 3.0, D: 2.0 }), "REST API와 DB 설계", ["B", "D"]),
    ).toEqual({ score: 50, used: ["B", "D"] });
  });

  test("L uses named language", () => {
    expect(scoreOf(profile(), "Python 개발", ["L"])).toEqual({
      score: 40,
      used: ["L"],
    });
    // 섞인 문장에서도 언어 값은 L에만 쓴다: (Python 2.0 + B 3.0) ÷ 2 × 20 = 50
    expect(scoreOf(profile({ B: 3.0 }), "Python 개발", ["L", "B"])).toEqual({
      score: 50,
      used: ["L", "B"],
    });
  });

  test("L takes the highest named language", () => {
    // Kotlin·Scala는 안 써서 0, Python 2.0 → 가장 높은 2.0 × 20 = 40
    expect(scoreOf(profile(), "Kotlin, Python 또는 Scala", ["L"])).toEqual({
      score: 40,
      used: ["L"],
    });
  });

  test("L named but unused language is 0", () => {
    expect(scoreOf(profile(), "Kotlin 개발", ["L"])).toEqual({
      score: 0,
      used: ["L"],
    });
  });

  test("L without language uses best", () => {
    expect(scoreOf(profile(), "자료구조와 알고리즘 이해", ["L"])).toEqual({
      score: 66,
      used: ["L"],
    });
  });

  test("L uses SQL, R and Shell values the worker writes", () => {
    // SQL 0.5 × 20 = 10. SQL을 못 찾으면 언어 없는 문장이 되어 L LV 3.3으로 66이 된다.
    const sql = withLanguages({ Java: 3.3, SQL: 0.5 }, 3.3, "Java");
    expect(scoreOf(sql, "SQL 활용 능력", ["L"])).toEqual({
      score: 10,
      used: ["L"],
    });
    // R 3.5와 Python 1.0 중 높은 3.5 × 20 = 70. R을 못 찾으면 Python만 남아 20이 된다.
    const r = withLanguages({ R: 3.5, Python: 1.0 }, 3.5, "R");
    expect(scoreOf(r, "Python 또는 R 활용", ["L"])).toEqual({
      score: 70,
      used: ["L"],
    });
    // Shell 3.0과 Python 0.5 중 높은 3.0 × 20 = 60. Shell을 못 찾으면 10이 된다.
    const shell = withLanguages({ Shell: 3.0, Python: 0.5 }, 3.0, "Shell");
    expect(scoreOf(shell, "Shell, Python 스크립트 작성", ["L"])).toEqual({
      score: 60,
      used: ["L"],
    });
  });

  test("L finds the person's own languages outside the dictionary", () => {
    const p = withLanguages({ Elixir: 4.0, Python: 1.0 }, 4.0, "Elixir");
    // 사전에 없는 Elixir도 그 사람의 언어라 대소문자 없이 찾는다: 높은 4.0 × 20 = 80.
    // 사전만 보면 Python만 남아 20이 된다.
    expect(scoreOf(p, "Python, elixir 경험", ["L"])).toEqual({
      score: 80,
      used: ["L"],
    });
    // 문장에 적히지 않은 언어는 넣지 않는다: Python 1.0 × 20 = 20
    expect(scoreOf(p, "Python 경험", ["L"])).toEqual({
      score: 20,
      used: ["L"],
    });
    // 이름의 +도 글자 그대로 찾는다: Objective-C++ 4.0 × 20 = 80
    // (사전의 Objective-C도 걸리지만 이 사람은 안 써서 0이다)
    const objcpp = withLanguages(
      { "Objective-C++": 4.0, Python: 1.0 },
      4.0,
      "Objective-C++",
    );
    expect(scoreOf(objcpp, "Objective-C++ 경험", ["L"])).toEqual({
      score: 80,
      used: ["L"],
    });
  });

  test("own-language names match whole words only", () => {
    // Redis의 Red, Clean의 Lean은 언어가 아니다: JavaScript 1.0 × 20 = 20
    const p = withLanguages(
      { Red: 4.0, Lean: 4.0, JavaScript: 1.0 },
      4.0,
      "Red",
    );
    expect(
      scoreOf(p, "Redis 캐시와 Clean Code, JavaScript 개발", ["L"]),
    ).toEqual({ score: 20, used: ["L"] });
  });

  test("short own-language names need clear word edges", () => {
    // 두 글자 이하 이름(D·Io)은 대소문자를 가리고 영문·숫자·_·&·-에 붙은 것을 세지 않는다.
    const p = withLanguages({ D: 4.0, Io: 4.0, Python: 1.0 }, 4.0, "D");
    // R&D의 D와 socket.io의 io는 언어가 아니다: Python 1.0 × 20 = 20
    expect(scoreOf(p, "R&D 부서에서 socket.io와 Python 개발", ["L"])).toEqual({
      score: 20,
      used: ["L"],
    });
    // 따로 적힌 D는 언어다: 높은 4.0 × 20 = 80
    expect(scoreOf(p, "D, Python 개발", ["L"])).toEqual({
      score: 80,
      used: ["L"],
    });
  });

  test("dictionary names keep dictionary rules", () => {
    // Java는 사전 규칙으로만 찾으므로 "Java Script"는 JavaScript(안 써서 0)다.
    // 이름 그대로 다시 찾으면 Java 3.3이 걸려 66이 된다.
    expect(scoreOf(profile(), "Java Script 경험", ["L"])).toEqual({
      score: 0,
      used: ["L"],
    });
  });

  test("Q-only sentence has no score", () => {
    expect(scoreOf(profile(), "단위 테스트 작성", ["Q"])).toEqual({
      score: null,
      used: [],
    });
    expect(
      scoreOf(profile(), "보안 점검과 장비 연동", ["Q", "S", "H"]),
    ).toEqual({ score: null, used: [] });
  });

  test("Q, S, H and aux codes are dropped from the mean", () => {
    expect(
      scoreOf(profile({ B: 3.0 }), "테스트하기 쉬운 API 설계", [
        "Q",
        "B",
        "S",
        "H",
        "T",
        "OTHER",
      ]),
    ).toEqual({ score: 60, used: ["B"] });
  });

  test("null lv category dropped", () => {
    expect(
      scoreOf(profile({ B: 3.0, D: null }), "API와 DB 설계", ["B", "D"]),
    ).toEqual({ score: 60, used: ["B"] });
    expect(scoreOf(profile({ D: null }), "DB 설계", ["D"])).toEqual({
      score: null,
      used: [],
    });
  });

  test("repeated codes count once", () => {
    // B·D 한 번씩: (3.0 + 2.0) ÷ 2 × 20 = 50. B를 두 번 세면 53이 된다.
    expect(
      scoreOf(profile({ B: 3.0, D: 2.0 }), "API와 DB 설계", ["B", "B", "D"]),
    ).toEqual({ score: 50, used: ["B", "D"] });
  });

  test("clamped integer 0..100", () => {
    // (3.0 + 2.0 + 2.0) ÷ 3 × 20 = 46.67 → 47
    expect(
      scoreOf(profile({ B: 3.0, D: 2.0, E: 2.0 }), "데이터 서비스 개발", [
        "B",
        "D",
        "E",
      ]).score,
    ).toBe(47);
    // CONTRACT 범위(0.0~5.0) 밖 값이 와도 0~100 안에 둔다
    expect(scoreOf(profile({ B: 5.6 }), "API 개발", ["B"]).score).toBe(100);
    expect(scoreOf(profile({ B: -0.4 }), "API 개발", ["B"]).score).toBe(0);
  });

  test("exact half rounds up", () => {
    // (0.0 + 0.0 + 0.1 + 4.6) ÷ 4 = 1.175, × 20 = 23.5 → 24.
    // 부동소수로 평균을 내면 23.4999…가 되어 23으로 내려간다.
    expect(
      scoreOf(
        profile({ B: 0, D: 0, E: 0.1, O: 4.6 }),
        "데이터 파이프라인 운영",
        ["B", "D", "E", "O"],
      ).score,
    ).toBe(24);
  });
});

test.describe("store", () => {
  let store: typeof LvStore;
  let dataDir: string;
  let previousDataDir: string | undefined;
  // readProfile이 모양이 다른 파일을 버릴 때 남기는 서버 기록(시험 출력이 깨끗하게 모은다)
  let errors: ReturnType<typeof captureErrors>;

  const busy = "이미 분석 중이에요. 끝나면 다시 시도해 주세요.";
  const full = "지금 분석 요청이 많아요. 잠시 뒤 다시 시도해 주세요.";
  const uuidV4 =
    /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  const lvDir = () => path.join(dataDir, "lv-stat");
  const jobsDir = () => path.join(lvDir(), "jobs");
  const profilesDir = () => path.join(lvDir(), "profiles");

  test.beforeAll(async () => {
    store = loadContractModule("@/lib/server/lv-stat");
  });

  test.beforeEach(async () => {
    previousDataDir = process.env.CAREER_DATA_DIR;
    dataDir = await mkdtemp(path.join(tmpdir(), "lv-stat-store-"));
    process.env.CAREER_DATA_DIR = dataDir;
    errors = captureErrors();
  });

  test.afterEach(async () => {
    errors.restore();
    if (previousDataDir === undefined) delete process.env.CAREER_DATA_DIR;
    else process.env.CAREER_DATA_DIR = previousDataDir;
    await rm(dataDir, { recursive: true, force: true });
  });

  const profileFile = (namespace: string, subjectId: string) =>
    path.join(profilesDir(), `${contractKey(namespace, subjectId)}.json`);

  function jobRequest(subjectId: string, namespace = "staging") {
    return {
      namespace,
      subjectId,
      login: "synthetic-user",
      input: "https://github.com/synthetic-user",
    };
  }

  // 웹이 만든 요청 파일(CONTRACT 처음 모양). 작업자가 더하는 칸은 fields로 준다.
  function jobFile(id: string, fields: Record<string, unknown> = {}) {
    return {
      id,
      ...jobRequest("subject-a"),
      status: "queued",
      createdAt: "2026-11-28T00:00:00.000Z",
      ...fields,
    };
  }

  async function writeJson(file: string, value: unknown) {
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, JSON.stringify(value));
  }

  // 작업자처럼 요청 파일에 칸을 더해 바꾼다(같은 폴더 임시 파일 + rename).
  async function workerUpdate(id: string, fields: Partial<LvJob>) {
    const file = path.join(jobsDir(), `${id}.json`);
    const job = JSON.parse(await readFile(file, "utf8"));
    await writeFile(`${file}.tmp`, JSON.stringify({ ...job, ...fields }));
    await rename(`${file}.tmp`, file);
  }

  function rejections(results: PromiseSettledResult<unknown>[]) {
    return results.flatMap((result) =>
      result.status === "rejected" ? [result.reason] : [],
    );
  }

  // 작업자가 쓰는 결과 모양(calc.py): B 칸에는 note가 더 있다.
  function storedProfile(subjectId: string) {
    const p = profile({ B: 2.0, D: null });
    return {
      ...p,
      subjectId,
      categories: {
        ...p.categories,
        B: { ...p.categories.B, note: "백엔드 게이트 통과 레포 1개" },
      },
    };
  }

  // value를 깊이 복사해 점으로 이은 칸 하나를 바꾼다(field가 undefined면 그 칸을 지운다).
  function withField(value: unknown, dotted: string, field: unknown) {
    const copy = structuredClone(value) as Record<string, unknown>;
    const keys = dotted.split(".");
    let node = copy;
    for (const key of keys.slice(0, -1))
      node = node[key] as Record<string, unknown>;
    const last = keys[keys.length - 1];
    if (field === undefined) delete node[last];
    else node[last] = field;
    return copy;
  }

  test("lvDataDir follows CAREER_DATA_DIR", () => {
    // store.ts의 db()와 같은 기준이고, 부를 때마다 환경 변수를 읽는다.
    expect(store.lvDataDir()).toBe(path.join(dataDir, "lv-stat"));
    process.env.CAREER_DATA_DIR = path.join(dataDir, "other");
    expect(store.lvDataDir()).toBe(path.join(dataDir, "other", "lv-stat"));
    process.env.CAREER_DATA_DIR = "";
    expect(store.lvDataDir()).toBe(
      path.join(process.cwd(), ".career-data", "lv-stat"),
    );
  });

  test("profileKey matches sha256 prefix", () => {
    // Python 작업자와 같은 값: hashlib.sha256("staging:abc".encode()).hexdigest()[:32]
    expect(store.profileKey("staging", "abc")).toBe(
      "96fa33204c6efc31b9fc11b945580806",
    );
  });

  test("parseGithubAccount accepts personal account URLs including profile tabs", () => {
    const rows: [string, string][] = [
      ["https://github.com/synthetic-user", "synthetic-user"],
      ["https://github.com/synthetic-user/", "synthetic-user"],
      ["https://www.github.com/synthetic-user", "synthetic-user"],
      ["https://GitHub.com/Synthetic-User", "Synthetic-User"],
      ["https://github.com/synthetic-user?tab=repositories", "synthetic-user"],
      ["https://www.GitHub.com/Synthetic-User/?tab=stars", "Synthetic-User"],
      ["https://github.com/a1-b2-c3", "a1-b2-c3"],
      [`https://github.com/${"a".repeat(39)}`, "a".repeat(39)],
    ];
    for (const [input, login] of rows)
      expect(parseGithubAccount(input), input).toEqual({
        login,
        url: `https://github.com/${login}`,
      });
  });

  test("rejects other hosts, credentials, ports, queries, bad logins", () => {
    const rows = [
      // https만
      "http://github.com/synthetic-user",
      "github.com/synthetic-user",
      "//github.com/synthetic-user",
      // 다른 호스트
      "https://gitlab.com/synthetic-user",
      "https://gist.github.com/synthetic-user",
      "https://api.github.com/users/synthetic-user",
      "https://github.com.example.com/synthetic-user",
      "https://examplegithub.com/synthetic-user",
      // 사용자·암호(빈 것도)
      "https://synthetic:x@github.com/synthetic-user",
      "https://synthetic@github.com/synthetic-user",
      "https://@github.com/synthetic-user",
      // 포트(기본 포트 443도)
      "https://github.com:443/synthetic-user",
      "https://github.com:8443/synthetic-user",
      // tab 한 개 외의 쿼리·조각(빈 것도)
      "https://github.com/synthetic-user?tab=repositories&extra=1",
      "https://github.com/synthetic-user?token=abc",
      "https://github.com/synthetic-user?tab=stars#",
      "https://github.com/synthetic-user/repo",
      "https://github.com/synthetic-user/repo.git/",
      "https://github.com/synthetic-user?",
      "https://github.com/synthetic-user/sample-repo?ref=main",
      "https://github.com/synthetic-user#readme",
      "https://github.com/synthetic-user/sample-repo#",
      // 경로가 /<아이디>가 아님
      "https://github.com",
      "https://github.com/",
      "https://github.com//synthetic-user",
      "https://github.com/synthetic-user//",
      "https://github.com/synthetic-user/sample-repo/tree/main",
      `https://github.com/synthetic-user/${"r".repeat(101)}`,
      // 아이디 규칙(작업자와 같음)
      "https://github.com/-synthetic",
      "https://github.com/synthetic-",
      "https://github.com/synthetic--user",
      "https://github.com/synthetic_user",
      "https://github.com/synthetic.user",
      "https://github.com/%73ynthetic",
      `https://github.com/${"a".repeat(40)}`,
      // 저장하는 input이 검사한 주소 그대로이게 공백·줄바꿈도 받지 않는다(URL 파서는 지운다).
      "\thttps://github.com/synthetic-user",
      "https://github.com/synthetic-user\n",
      "https://github.com/synthetic\n-user",
      "",
    ];
    for (const input of rows)
      expect(parseGithubAccount(input), JSON.stringify(input)).toBeNull();
  });

  test("createJob writes queued job", async () => {
    const before = Date.now();
    const job = await store.createJob({
      namespace: "staging",
      subjectId: "subject-a",
      login: "synthetic-user",
      input: "https://github.com/synthetic-user/sample-repo",
    });
    expect(job).toEqual({
      id: expect.stringMatching(uuidV4),
      namespace: "staging",
      subjectId: "subject-a",
      login: "synthetic-user",
      input: "https://github.com/synthetic-user/sample-repo",
      status: "queued",
      createdAt: expect.any(String),
    });
    // createdAt은 지금 시각의 ISO 8601(UTC)이다.
    expect(new Date(job.createdAt).toISOString()).toBe(job.createdAt);
    expect(Date.parse(job.createdAt)).toBeGreaterThanOrEqual(before);
    expect(Date.parse(job.createdAt)).toBeLessThanOrEqual(Date.now());
    // jobs/<id>.json에 CONTRACT의 처음 모양 그대로 쓴다. 폴더 0700, 파일 0600.
    const file = path.join(jobsDir(), `${job.id}.json`);
    expect(JSON.parse(await readFile(file, "utf8"))).toEqual(job);
    expect((await stat(lvDir())).mode & 0o777).toBe(0o700);
    expect((await stat(jobsDir())).mode & 0o777).toBe(0o700);
    expect((await stat(file)).mode & 0o777).toBe(0o600);
  });

  test("replaces only the current unstarted GitHub request", async () => {
    const request = jobRequest("subject-a");
    const original = await store.createJob(request);
    const replacement = {
      ...request,
      replaceQueuedId: original.id,
      login: "corrected-user",
      input: "https://github.com/corrected-user",
    };
    await expect(
      store.createJob({ ...replacement, replaceQueuedId: crypto.randomUUID() }),
    ).rejects.toMatchObject({ status: 409 });
    const updated = await store.createJob(replacement);
    expect(updated).toMatchObject({
      id: original.id,
      login: replacement.login,
      status: "queued",
    });
    expect(await store.latestJob("staging", "subject-a")).toEqual(updated);
    await workerUpdate(updated.id, { status: "running" });
    await expect(store.createJob(replacement)).rejects.toMatchObject({ status: 409 });
  });

  test("rejects second active job", async () => {
    const first = await store.createJob(jobRequest("subject-a"));
    const second = store.createJob(jobRequest("subject-a"));
    await expect(second).rejects.toBeInstanceOf(store.LvStatError);
    await expect(second).rejects.toMatchObject({ message: busy, status: 409 });
    // 작업자가 집어 running이 되어도 진행 중이다.
    await workerUpdate(first.id, {
      status: "running",
      stage: "레포 받기",
      startedAt: new Date().toISOString(),
    });
    await expect(
      store.createJob(jobRequest("subject-a")),
    ).rejects.toMatchObject({ message: busy, status: 409 });
    // 다른 사람(다른 subject, 다른 namespace의 같은 subject)은 막지 않는다.
    await expect(
      store.createJob(jobRequest("subject-b")),
    ).resolves.toMatchObject({ subjectId: "subject-b", status: "queued" });
    await expect(
      store.createJob(jobRequest("subject-a", "other-namespace")),
    ).resolves.toMatchObject({
      namespace: "other-namespace",
      subjectId: "subject-a",
      status: "queued",
    });
    expect(await readdir(jobsDir())).toHaveLength(3);
  });

  test("preserves worker stages for GitHub rate-limit waits, resumptions and technology analysis", async () => {
    const queued = await store.createJob(jobRequest("subject-a"));
    for (const [status, stage] of [
      ["queued", "분석 재개 대기"],
      ["running", "GitHub 호출 한도 대기"],
      ["running", "기술별 계산"],
    ] as const) {
      await workerUpdate(queued.id, { status, stage });
      expect(await store.latestJob("staging", "subject-a")).toMatchObject({
        id: queued.id,
        status,
        stage,
      });
    }
  });

  test("parallel requests for one person make one job", async () => {
    // 같은 사람 확인과 파일 쓰기 사이에 다른 요청이 끼면 둘 다 들어간다.
    const results = await Promise.allSettled(
      [1, 2, 3].map(() => store.createJob(jobRequest("subject-a"))),
    );
    const rejected = rejections(results);
    expect(rejected).toHaveLength(2);
    for (const reason of rejected)
      expect(reason).toMatchObject({ message: busy, status: 409 });
    expect(await readdir(jobsDir())).toHaveLength(1);
  });

  test("allows new job after failure", async () => {
    const first = await store.createJob(jobRequest("subject-a"));
    // 작업자가 집었다가, 다시 시작되며 진행 중이던 요청을 실패로 닫는다(작업자 recover).
    const startedAt = new Date().toISOString();
    await workerUpdate(first.id, {
      status: "running",
      stage: "색인",
      startedAt,
    });
    const error = "작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.";
    const finishedAt = new Date().toISOString();
    await workerUpdate(first.id, {
      status: "failed",
      stage: "실패",
      error,
      finishedAt,
    });
    // 화면은 실패 이유(error)를 그대로 보인다(Review Focus 3). latestJob이 작업자가 더한 칸을 함께 준다.
    expect(await store.latestJob("staging", "subject-a")).toEqual({
      ...first,
      status: "failed",
      stage: "실패",
      startedAt,
      finishedAt,
      error,
    });
    // 두 요청의 createdAt이 같은 밀리초가 되지 않게 조금 기다린다.
    await new Promise((resolve) => setTimeout(resolve, 5));
    const second = await store.createJob(jobRequest("subject-a"));
    expect(second.id).not.toBe(first.id);
    expect(await store.latestJob("staging", "subject-a")).toEqual(second);
    // 끝난(done) 요청도 막지 않는다.
    await workerUpdate(second.id, {
      status: "done",
      stage: "끝",
      finishedAt: new Date().toISOString(),
    });
    await expect(
      store.createJob(jobRequest("subject-a")),
    ).resolves.toMatchObject({ subjectId: "subject-a", status: "queued" });
  });

  test("a different GitHub account requires removing the current registration", async () => {
    const first = await store.createJob(jobRequest("subject-a"));
    await workerUpdate(first.id, { status: "done", stage: "끝" });
    const replacement = {
      ...jobRequest("subject-a"),
      login: "different-user",
      input: "https://github.com/different-user",
    };
    await expect(store.createJob(replacement)).rejects.toMatchObject({
      status: 409,
    });
    await store.deleteAnalysis("staging", "subject-a", first.id);
    await expect(store.createJob(replacement)).resolves.toMatchObject({
      login: "different-user",
      status: "queued",
    });
  });

  test("a running registration can be deleted and a new account can be queued", async () => {
    const request = jobRequest("subject-a");
    const job = await store.createJob(request);
    await workerUpdate(job.id, {
      status: "running",
      stage: "GitHub 호출 한도 대기",
    });
    if (!process.getuid)
      await mkdir(path.join(lvDir(), "detail"), { recursive: true });
    await store.deleteAnalysis(request.namespace, request.subjectId, job.id);
    expect(
      await store.latestJob(request.namespace, request.subjectId),
    ).toBeNull();
    expect(
      await store.isRemovedAnalysisProfile(request.namespace, request.subjectId, job.id),
    ).toBe(true);
    const replacement = await store.createJob({
      ...request,
      login: "corrected-user",
      input: "https://github.com/corrected-user",
    });
    expect(replacement.status).toBe("queued");
    await expect(
      store.deleteAnalysis(request.namespace, request.subjectId, job.id),
    ).rejects.toMatchObject({ status: 409 });
    expect(await store.latestJob(request.namespace, request.subjectId)).toEqual(
      replacement,
    );
  });

  test("a committed deletion frees the queue even if a job file remains", async () => {
    const request = jobRequest("subject-a");
    const canceled = await store.createJob(request);
    for (let i = 0; i < 19; i++)
      await store.createJob(jobRequest(`subject-cap-${i}`));
    await store.deleteAnalysis(
      request.namespace,
      request.subjectId,
      canceled.id,
    );
    await writeFile(
      path.join(jobsDir(), `${canceled.id}.json`),
      JSON.stringify(canceled),
    );
    expect(
      await store.latestJob(request.namespace, request.subjectId),
    ).toBeNull();
    const registered = await store.createJob({
      ...request,
      login: "corrected-user",
      input: "https://github.com/corrected-user",
    });
    expect(registered.id).not.toBe(canceled.id);
    expect(await store.latestJob(request.namespace, request.subjectId)).toEqual(
      registered,
    );
  });

  test("global queue cap 20", async () => {
    // 「Claude 임시값」 전체 대기 20건. 19건이 대기 중이면 한 자리가 남는다.
    const queued: LvJob[] = [];
    for (let i = 0; i < 19; i++)
      queued.push(await store.createJob(jobRequest(`subject-${i}`)));
    // 남은 한 자리를 세 사람이 함께 요청하면 한 사람만 들어간다.
    const results = await Promise.allSettled(
      ["x", "y", "z"].map((s) => store.createJob(jobRequest(`subject-${s}`))),
    );
    const rejected = rejections(results);
    expect(rejected).toHaveLength(2);
    for (const reason of rejected) {
      expect(reason).toBeInstanceOf(store.LvStatError);
      expect(reason).toMatchObject({ message: full, status: 503 });
    }
    // 대기(queued)만 센다: 작업자가 하나를 집고(running) 하나가 실패로 끝나면 두 자리가 빈다.
    await workerUpdate(queued[0].id, { status: "running" });
    await workerUpdate(queued[1].id, { status: "failed" });
    for (const subject of ["subject-late-1", "subject-late-2"])
      await expect(store.createJob(jobRequest(subject))).resolves.toMatchObject(
        { subjectId: subject, status: "queued" },
      );
    await expect(
      store.createJob(jobRequest("subject-late-3")),
    ).rejects.toMatchObject({ message: full, status: 503 });
  });

  test("latestJob is per subject", async () => {
    expect(await store.latestJob("staging", "subject-a")).toBeNull();
    // 파일 이름 순서와 createdAt 순서를 다르게 둔다.
    const files = [
      jobFile("11111111-1111-4111-8111-111111111111", {
        status: "failed",
        createdAt: "2026-11-28T02:00:00.000Z",
      }),
      jobFile("22222222-2222-4222-8222-222222222222", {
        status: "done",
        createdAt: "2026-11-28T03:00:00.000Z",
        stage: "끝",
        progress: { done: 3, total: 3 },
        startedAt: "2026-11-28T03:00:01.000Z",
        finishedAt: "2026-11-28T03:05:00.000Z",
        profileKey: contractKey("staging", "subject-a"),
      }),
      jobFile("33333333-3333-4333-8333-333333333333", {
        status: "failed",
        createdAt: "2026-11-28T01:00:00.000Z",
      }),
      jobFile("44444444-4444-4444-8444-444444444444", {
        subjectId: "subject-b",
        createdAt: "2026-11-28T04:00:00.000Z",
        stage: "대기",
        progress: null,
      }),
      jobFile("55555555-5555-4555-8555-555555555555", {
        namespace: "other-namespace",
        createdAt: "2026-11-28T05:00:00.000Z",
      }),
    ];
    for (const file of files)
      await writeJson(path.join(jobsDir(), `${file.id}.json`), file);
    expect(await store.latestJob("staging", "subject-a")).toEqual(files[1]);
    expect(await store.latestJob("staging", "subject-b")).toEqual(files[3]);
    expect(await store.latestJob("other-namespace", "subject-a")).toEqual(
      files[4],
    );
    expect(await store.latestJob("staging", "subject-c")).toBeNull();
  });

  test("latestJob keeps only contract fields", async () => {
    const id = "66666666-6666-4666-8666-666666666666";
    const file = path.join(jobsDir(), `${id}.json`);
    const done = jobFile(id, {
      status: "done",
      stage: "끝",
      progress: { done: 2, total: 2 },
      startedAt: "2026-11-28T00:00:01.000Z",
      finishedAt: "2026-11-28T00:09:00.000Z",
      profileKey: contractKey("staging", "subject-a"),
    });
    // 성공 때 error: null이나 CONTRACT에 없는 칸이 와도 CONTRACT 칸만 돌려준다(화면으로 가는 값).
    await writeJson(file, {
      ...done,
      error: null,
      workDir: "/srv/synthetic/work",
    });
    expect(await store.latestJob("staging", "subject-a")).toEqual(done);
    // 작업자 칸의 모양이 틀리면 그 칸만 버린다. 요청은 그대로 진행 중으로 세어 다음 요청을 막는다.
    const running = jobFile(id, { status: "running" });
    await writeJson(file, {
      ...running,
      stage: "없는 단계",
      progress: { done: "1", total: 3 },
      startedAt: 7,
      error: ["x"],
    });
    expect(await store.latestJob("staging", "subject-a")).toEqual(running);
    await expect(
      store.createJob(jobRequest("subject-a")),
    ).rejects.toMatchObject({ message: busy, status: 409 });
  });

  test("latestJob skips jobs with broken web fields", async () => {
    const good = jobFile("99999999-9999-4999-8999-999999999999", {
      status: "failed",
    });
    await writeJson(path.join(jobsDir(), `${good.id}.json`), good);
    // 웹이 쓰는 칸이 틀린 요청 파일은 없는 것으로 본다. 모두 같은 사람의 더 늦은 대기 요청이라,
    // 읽히면 latestJob이 바뀌거나 다음 요청이 막힌다.
    const broken: [string, unknown][] = [
      ["login", undefined],
      ["input", null],
      ["status", "paused"],
      ["createdAt", "어제"],
      ["createdAt", undefined],
    ];
    for (const [index, [field, value]] of broken.entries()) {
      const id = `aaaaaaa${index}-aaaa-4aaa-8aaa-aaaaaaaaaaaa`;
      await writeJson(
        path.join(jobsDir(), `${id}.json`),
        withField(
          jobFile(id, { createdAt: "2099-01-01T00:00:00.000Z" }),
          field,
          value,
        ),
      );
    }
    expect(await store.latestJob("staging", "subject-a")).toEqual(good);
    await expect(
      store.createJob(jobRequest("subject-a")),
    ).resolves.toMatchObject({ subjectId: "subject-a", status: "queued" });
  });

  test("readProfile ignores other subjects and bad schema", async () => {
    const mine = storedProfile("subject-a");
    await writeJson(profileFile("staging", "subject-a"), mine);
    expect(await store.readProfile("staging", "subject-a")).toEqual(mine);
    // 다른 사람·다른 namespace의 결과는 없다.
    expect(await store.readProfile("staging", "subject-b")).toBeNull();
    expect(await store.readProfile("other-namespace", "subject-a")).toBeNull();
    // 그 사람 자리의 파일이어도 안의 사람(namespace+subjectId)이 다르면 그 사람 결과가 아니다.
    await writeJson(profileFile("staging", "subject-b"), mine);
    expect(await store.readProfile("staging", "subject-b")).toBeNull();
    await writeJson(profileFile("other-namespace", "subject-a"), mine);
    expect(await store.readProfile("other-namespace", "subject-a")).toBeNull();
    // schema가 lv-stat-profile/1이나 /2가 아니면 null(1판 모양에 2판 schema만 붙인 파일은 2판 시험이 본다)
    for (const schema of ["lv-stat-profile/3", undefined]) {
      await writeJson(
        profileFile("staging", "subject-a"),
        withField(mine, "schema", schema),
      );
      expect(
        await store.readProfile("staging", "subject-a"),
        schema,
      ).toBeNull();
    }
    // 깨진 파일(반쯤 쓴 JSON·빈 파일·객체가 아닌 JSON)은 null
    for (const text of [
      '{"schema": "lv-stat-profile/1", "categories": {',
      "",
      "null",
      "[]",
      '"lv-stat-profile/1"',
    ]) {
      await writeFile(profileFile("staging", "subject-a"), text);
      expect(await store.readProfile("staging", "subject-a"), text).toBeNull();
    }
  });

  test("readProfile rejects shapes scoreKeyword cannot read", async () => {
    // Task 7 scoreKeyword는 7칸(L O B E D F A)과 L.languages(이름 → 수), 0~5 또는 null인 lv를 믿고 읽는다.
    // 화면은 이름·lv·unknown(모름 n개)·labels를, my-levels는 login·method·analyzedAt을 읽는다.
    const broken: [string, unknown][] = [
      ["categories", []],
      ["categories.A", undefined],
      ["categories.E", null],
      ["categories.D.lv", undefined],
      ["categories.F.lv", "2.0"],
      ["categories.B.lv", 5.1],
      ["categories.O.lv", -0.1],
      ["categories.O.unknown", -1],
      ["categories.O.unknown", 0.5],
      ["categories.B.name", 2],
      ["categories.L.languages", undefined],
      ["categories.L.languages", ["Java"]],
      ["categories.L.languages.Java", "3.3"],
      ["categories.L.languages.Java", 6],
      ["categories.L.best", 3],
      ["labels", "2단계 규칙"],
      ["labels", [1]],
      ["method", undefined],
      ["login", null],
      ["jobId", 7],
      ["analyzedAt", "어제"],
      ["repos", undefined],
      ["repos.found", "1"],
      ["repos.analyzed", undefined],
      ["repos.failed", -1],
      ["repos.notes", undefined],
    ];
    for (const [field, value] of broken) {
      await writeJson(
        profileFile("staging", "subject-a"),
        withField(storedProfile("subject-a"), field, value),
      );
      expect(
        await store.readProfile("staging", "subject-a"),
        `${field} = ${JSON.stringify(value)}`,
      ).toBeNull();
    }
    // 판정 불가(lv null)와 언어가 하나도 없는 L은 읽는다.
    let empty = withField(storedProfile("subject-a"), "categories.L.lv", null);
    empty = withField(empty, "categories.L.languages", {});
    empty = withField(empty, "categories.L.best", null);
    await writeJson(profileFile("staging", "subject-a"), empty);
    expect(await store.readProfile("staging", "subject-a")).toEqual(empty);
  });

  test("readProfile reads v1 and v2 profiles", async () => {
    const v2 = v2Profile("subject-a");
    await writeJson(profileFile("staging", "subject-a"), v2);
    expect(await store.readProfile("staging", "subject-a")).toEqual(v2);
    await writeJson(
      profileFile("staging", "subject-a"),
      storedProfile("subject-a"),
    );
    expect(await store.readProfile("staging", "subject-a")).toEqual(
      storedProfile("subject-a"),
    );
    // 뒤 시험이 쓰는 1판 fixture도 그대로 읽는다. 계정은 2판 fixture(경쟁자 시험의 나)와 달라야
    // 경쟁자 시험에서 1판 프로필이 '같은 계정' 규칙이 아니라 '2판만' 규칙으로 빠진다.
    const v1 = v1Profile("subject-a");
    await writeJson(profileFile("staging", "subject-a"), v1);
    expect(await store.readProfile("staging", "subject-a")).toEqual(v1);
    expect(v1.login).not.toBe(v2.login);
    // 웹이 읽지 않는 칸(variables)과 모르는 칸은 모양을 보지 않는다. L에는 byLanguage가 없다.
    const loose = withField(
      withField(v2, "categories.B.variables", "아무 값"),
      "extra",
      1,
    );
    await writeJson(profileFile("staging", "subject-a"), loose);
    expect(await store.readProfile("staging", "subject-a")).toEqual(loose);
    // 작업자가 AI 도구 흔적을 확인하지 못했으면 trace는 null이다(약속 C3 고침). 그대로 읽는다.
    const noTrace = v2Profile(
      "subject-a",
      (p) => (p.aiTool = { prStage: 0, trace: null }),
    );
    await writeJson(profileFile("staging", "subject-a"), noTrace);
    expect(await store.readProfile("staging", "subject-a")).toEqual(noTrace);
    expect(errors.calls).toEqual([]);
  });

  test("readProfile rejects v2 shapes the line score cannot read", async () => {
    const broken: [string, unknown][] = [
      ["dictVersion", undefined],
      ["phase2", "later"],
      ["usedTechs", "Java"],
      ["usedTechs", [1]],
      ["detectable", []],
      ["detectable.B", "Spring"],
      ["aiTool", undefined],
      ["aiTool.prStage", 6],
      ["aiTool.prStage", 1.5],
      ["aiTool.prStage", null], // prStage는 null이 될 수 없다(0~5 정수)
      ["aiTool.trace", "yes"],
      ["aiTool.trace", undefined], // 없는 trace는 null(확인 못 함)과 다르다
      ["categories.B.byTech", undefined],
      ["categories.B.byTech.Spring", 2.4],
      ["categories.B.byTech.Spring.lv", 5.1],
      ["categories.D.byKind", undefined],
      ["categories.A.byBranch.llm.lv", "1.0"],
      ["categories.O.byLanguage", undefined],
      ["categories.L.byTech", undefined],
      ["categories.L.languages", undefined],
    ];
    for (const [field, value] of broken) {
      await writeJson(
        profileFile("staging", "subject-a"),
        withField(v2Profile("subject-a"), field, value),
      );
      expect(
        await store.readProfile("staging", "subject-a"),
        `${field} = ${JSON.stringify(value)}`,
      ).toBeNull();
    }
    expect(new Set(errors.calls.map(([message]) => message))).toEqual(
      new Set(["LV profile ignored"]),
    );
  });

  test("readProfile logs one line without path or content when it drops an existing file for its shape", async () => {
    // 첫 배포에서 작업자와 웹의 약속(CONTRACT 모양)이 어긋나면 서버 기록에 보이게 한다. 경로·파일 이름·내용은 남기지 않는다.
    const file = profileFile("staging", "subject-a");
    await writeJson(
      file,
      withField(storedProfile("subject-a"), "categories.A", undefined),
    );
    expect(await store.readProfile("staging", "subject-a")).toBeNull();
    expect(errors.calls).toEqual([
      ["LV profile ignored", { error: "ShapeMismatch" }],
    ]);
    const logged = JSON.stringify(errors.calls);
    for (const leak of [
      dataDir,
      contractKey("staging", "subject-a"),
      "subject-a",
      "synthetic-user",
      "프로그래밍 언어 활용",
    ])
      expect(logged, leak).not.toContain(leak);
    // 파일이 없거나 반쯤 쓴 JSON이면, 그리고 모양이 맞으면 남기지 않는다.
    errors.calls.length = 0;
    await rm(file);
    expect(await store.readProfile("staging", "subject-a")).toBeNull();
    await writeFile(file, '{"schema": "lv-stat-profile/1", "categories": {');
    expect(await store.readProfile("staging", "subject-a")).toBeNull();
    await writeJson(file, storedProfile("subject-a"));
    expect(await store.readProfile("staging", "subject-a")).toEqual(
      storedProfile("subject-a"),
    );
    expect(errors.calls).toEqual([]);
  });

  test("profile path ignores client input", async () => {
    // subject를 경로에 그대로 이으면 읽히는 미끼: profiles/../decoy.json
    const subjectId = "../decoy";
    const decoy = storedProfile(subjectId);
    await writeJson(path.join(lvDir(), "decoy.json"), decoy);
    expect(await store.readProfile("staging", subjectId)).toBeNull();
    // 결과 파일 이름은 서버가 만든 profileKey뿐이다.
    await writeJson(profileFile("staging", subjectId), decoy);
    expect(await store.readProfile("staging", subjectId)).toEqual(decoy);
  });

  test("job id must be uuid", async () => {
    // 사용자가 넣은 주소는 파일 이름에 쓰지 않는다. 이름은 서버가 만든 uuid v4이고 임시 파일은 남지 않는다.
    const job = await store.createJob({
      ...jobRequest("subject-a"),
      input: "https://github.com/synthetic-user/../../profiles/decoy",
    });
    expect(job.id).toMatch(uuidV4);
    expect((await readdir(lvDir())).sort()).toEqual([
      ".queue-admission.sqlite",
      "jobs",
    ]);
    expect(await readdir(jobsDir())).toEqual([`${job.id}.json`]);
    await workerUpdate(job.id, { status: "failed", stage: "실패" });
    // 이름이 uuid v4 .json이 아니거나 안의 id가 이름과 다른 요청 파일은 읽지 않는다(작업자 list_jobs와 같음).
    // 모두 같은 사람의 더 늦은 대기 요청이라, 읽히면 latestJob이 바뀌고 다음 요청이 막힌다.
    const other = "77777777-7777-4777-8777-777777777777";
    // 대문자 uuid는 다른 이름과 대소문자만 다르면 macOS(대소문자 무시 파일 시스템)에서 겹쳐서 따로 둔다.
    const upper = "ABCDEF01-2345-4678-9ABC-DEF012345678";
    const strays: [name: string, id: string][] = [
      ["active.json", "active"],
      [`${other}.json.tmp`, other],
      [`.${other}.tmp`, other],
      [`${upper}.json`, upper],
      [
        "6ba7b810-9dad-11d1-80b4-00c04fd430c8.json",
        "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
      ],
      [`${other}.json`, "88888888-8888-4888-8888-888888888888"],
    ];
    for (const [name, id] of strays)
      await writeJson(
        path.join(jobsDir(), name),
        jobFile(id, { createdAt: "2099-01-01T00:00:00.000Z" }),
      );
    expect(await store.latestJob("staging", "subject-a")).toMatchObject({
      id: job.id,
      status: "failed",
    });
    await expect(
      store.createJob(jobRequest("subject-a")),
    ).resolves.toMatchObject({ subjectId: "subject-a", status: "queued" });
  });
});

test.describe("job keywords", () => {
  let jobKeywords: typeof JobKeywords.jobKeywords;
  let GET: typeof KeywordsRoute.GET;
  let server: Server;
  let backend: string;
  let previousUrl: string | undefined;
  let requests: string[] = [];
  let errors: ReturnType<typeof captureErrors>;

  const failure = {
    status: 502,
    body: { error: "공고의 저장된 키워드 분류를 불러오지 못했어요." },
  };
  const unavailable = {
    status: 200,
    body: { source: "UNAVAILABLE", keywords: [], levelScoringEnabled: false },
  };

  // Spring /api/postings/{id}/skill-categories 모양(SkillCategoryService.PostingCategories). 문장은 합성이다.
  const item = (
    itemId: number,
    sourceCategory: string,
    status: string,
    categoryCodes: string[],
    flags: { excludedFromCounts?: boolean; needsReview?: boolean } = {},
  ) => ({
    itemId,
    sourceCategory,
    text: `합성 요건 ${itemId}`,
    assignment: {
      status,
      categoryCodes,
      excludedFromCounts: flags.excludedFromCounts ?? false,
      needsReview: flags.needsReview ?? false,
      relatedGroups: [],
    },
  });
  const saved = {
    postingId: 9001,
    version: "synthetic-v1",
    analysisStatus: "ANALYZED",
    recruitUnits: [
      {
        unitId: 1,
        name: "합성 단위 1",
        items: [
          item(1, "필수", "CLASSIFIED", ["B", "D"]),
          // 한 가지만 어긋나도 빠진다: 카운트 제외, 검토 대기, 아는 코드 없음, 분류 안 됨
          item(2, "필수", "CLASSIFIED", ["B"], { excludedFromCounts: true }),
          item(3, "우대", "CLASSIFIED", ["B"], { needsReview: true }),
          item(4, "우대", "CLASSIFIED", ["X", "OTHER"]),
          item(5, "우대", "UNCLASSIFIED", ["B"]),
          // 모르는 코드만 지운다. Q는 카테고리 10개에 있어 남는다.
          item(6, "우대", "CLASSIFIED", ["T", "Q", "OTHER"]),
        ],
      },
      {
        unitId: 2,
        name: "합성 단위 2",
        items: [item(7, "필수", "CLASSIFIED", ["L"])],
      },
    ],
  };
  // 경로 → [상태, 본문]. 없는 경로는 404, hang은 답하지 않는다.
  const answers: Record<string, [number, string]> = {
    "/api/postings/9001/skill-categories": [200, JSON.stringify(saved)],
    "/api/postings/9002/skill-categories": [
      200,
      JSON.stringify({ ...saved, recruitUnits: [] }),
    ],
    "/api/postings/9003/skill-categories": [200, "not json"],
    "/api/postings/9004/skill-categories": [
      200,
      JSON.stringify({ ...saved, recruitUnits: null }),
    ],
    // 본문 모양이 맞아도 2xx가 아니면 실패다.
    "/api/postings/9005/skill-categories": [500, JSON.stringify(saved)],
    // 끝에 쉼표가 남은 JSON. 해석 오류의 글(SyntaxError message)에 이 문장 일부가 들어간다.
    "/api/postings/9007/skill-categories": [
      200,
      '{"version":"synthetic-v1","recruitUnits":[{"items":[{"text":"합성 요건 99"},]}]}',
    ],
  };
  const hang = "/api/postings/9006/skill-categories";

  test.beforeAll(async () => {
    server = createServer((request, response) => {
      requests.push(request.url!);
      if (request.url === hang) return;
      const [status, body] = answers[request.url!] ?? [404, "{}"];
      response
        .writeHead(status, { "Content-Type": "application/json" })
        .end(body);
    });
    await new Promise<void>((resolve) =>
      server.listen(0, "127.0.0.1", resolve),
    );
    backend = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    ({ jobKeywords } = loadContractModule("@/lib/server/job-keywords"));
    ({ GET } = loadContractModule("@/app/api/jobs/keywords/route"));
  });

  test.afterAll(async () => {
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
  });

  test.beforeEach(() => {
    previousUrl = process.env.BACKEND_URL;
    process.env.BACKEND_URL = backend;
    requests = [];
    errors = captureErrors();
  });

  test.afterEach(() => {
    errors.restore();
    if (previousUrl === undefined) delete process.env.BACKEND_URL;
    else process.env.BACKEND_URL = previousUrl;
  });

  test("be:9001 returns classified keywords only", async () => {
    expect(await jobKeywords("be:9001")).toEqual({
      status: 200,
      body: {
        source: "SAVED_REVIEW",
        version: "synthetic-v1",
        keywords: [
          {
            id: "1",
            text: "합성 요건 1",
            requirementType: "필수",
            categoryCodes: ["B", "D"],
            level: null,
          },
          {
            id: "6",
            text: "합성 요건 6",
            requirementType: "우대",
            categoryCodes: ["Q"],
            level: null,
          },
          {
            id: "7",
            text: "합성 요건 7",
            requirementType: "필수",
            categoryCodes: ["L"],
            level: null,
          },
        ],
        levelScoringEnabled: false,
      },
    });
    expect(requests).toEqual(["/api/postings/9001/skill-categories"]);
    // 분류된 문장이 없는 공고는 오류가 아니라 빈 목록이다.
    expect(await jobKeywords("be:9002")).toEqual({
      status: 200,
      body: {
        source: "SAVED_REVIEW",
        version: "synthetic-v1",
        keywords: [],
        levelScoringEnabled: false,
      },
    });
  });

  test("backend down → 502", async () => {
    // 500 응답, 아무도 듣지 않는 포트, 답하지 않는 백엔드(5초 뒤 끊는다)
    expect(await jobKeywords("be:9005")).toEqual(failure);
    process.env.BACKEND_URL = await closedPort();
    expect(await jobKeywords("be:9001")).toEqual(failure);
    process.env.BACKEND_URL = backend;
    expect(await jobKeywords("be:9006")).toEqual(failure);
  });

  test("unreadable backend answer → 502", async () => {
    // 없는 공고(404), JSON이 아닌 본문, recruitUnits가 null
    for (const id of ["be:9999", "be:9003", "be:9004"])
      expect(await jobKeywords(id), id).toEqual(failure);
  });

  test("failures are logged without backend address, body or posting text", async () => {
    // 실패(502)가 아니면 기록하지 않는다: 분류된 공고, 빈 공고, 예시 공고, 다른 id, 잘못된 id, 연결 설정 없음
    for (const id of [
      "be:9001",
      "be:9002",
      "dummy:backend-platform",
      "kr:1",
      "",
    ])
      await jobKeywords(id);
    delete process.env.BACKEND_URL;
    await jobKeywords("be:9001");
    expect(errors.calls).toEqual([]);

    // [BACKEND_URL, 공고 번호, 기록의 error]. 2xx가 아닌 답은 그 상태를 남긴다. fetch·JSON 해석이 던진 오류는
    // 이름만 남긴다: 그 글에는 백엔드 주소(주소 해석·자격 증명 오류)나 응답 본문 일부(JSON 해석 오류)가 들어간다.
    const down = await closedPort();
    const withSecret = backend.replace("http://", "http://lv-user:lv-secret@");
    const rows: [string, string, unknown][] = [
      [backend, "9005", expect.stringMatching(/\b500\b/)],
      [backend, "9999", expect.stringMatching(/\b404\b/)],
      [backend, "9003", "SyntaxError"],
      [backend, "9007", "SyntaxError"],
      [backend, "9004", "TypeError"],
      [down, "9001", "TypeError"],
      [withSecret, "9001", "TypeError"],
      ["not a url", "9001", "TypeError"],
    ];
    for (const [url, posting] of rows) {
      process.env.BACKEND_URL = url;
      expect(await jobKeywords(`be:${posting}`), posting).toEqual(failure);
    }
    expect(errors.calls).toEqual(
      rows.map(([, posting, error]) => [
        "Job keyword lookup failed",
        { postingId: posting, error },
      ]),
    );
    const logged = JSON.stringify(errors.calls);
    for (const leak of [
      new URL(backend).host,
      new URL(down).host,
      "lv-secret",
      "not a url",
      "not json",
      "요건",
    ])
      expect(logged, leak).not.toContain(leak);
  });

  test("no BACKEND_URL → 503", async () => {
    delete process.env.BACKEND_URL;
    expect(await jobKeywords("be:9001")).toEqual({
      status: 503,
      body: { error: "키워드 분류 서버가 연결되지 않았어요." },
    });
    // 예시 공고와 백엔드 공고가 아닌 id는 BACKEND_URL을 보기 전에 답한다.
    expect(await jobKeywords("study-demo-backend")).toMatchObject({
      status: 200,
      body: { source: "EXAMPLE" },
    });
    expect(await jobKeywords("kr:1")).toEqual(unavailable);
  });

  test("bad id → 400", async () => {
    const bad = { status: 400, body: { error: "공고를 확인해 주세요." } };
    // 빈 id와 200자를 넘는 id. 백엔드 공고 모양이어도 백엔드에 묻지 않는다.
    for (const id of ["", "x".repeat(201), `be:${"1".repeat(198)}`])
      expect(await jobKeywords(id), id).toEqual(bad);
    expect(requests).toEqual([]);
    // 200자까지는 id로 받는다.
    expect(await jobKeywords("x".repeat(200))).toEqual(unavailable);
  });

  test("example jobs return the saved examples", async () => {
    // 더미 공고와 화면 시험 공고는 저장된 분류 예시를 그대로 준다(LV 없음).
    for (const id of ["dummy:backend-platform", "study-demo-backend"])
      expect(await jobKeywords(id), id).toEqual({
        status: 200,
        body: {
          source: "EXAMPLE",
          version: examples.version,
          keywords: examples.examples,
          levelScoringEnabled: false,
        },
      });
    expect(requests).toEqual([]);
  });

  test("other ids are unavailable", async () => {
    for (const id of ["kr:1", "be:0", "be:01", "be:1.5", "BE:1", "be:1 "])
      expect(await jobKeywords(id), id).toEqual(unavailable);
    expect(requests).toEqual([]);
  });

  test("route GET matches jobKeywords", async () => {
    const down = await closedPort();
    // [jobId(null이면 쿼리 없음), BACKEND_URL(undefined면 없음)]
    const rows: [string | null, string | undefined][] = [
      [null, backend],
      ["", backend],
      ["x".repeat(201), backend],
      ["dummy:backend-platform", backend],
      ["kr:1", backend],
      ["be:9001", backend],
      ["be:9002", backend],
      ["be:9003", backend],
      ["be:9004", backend],
      ["be:9005", backend],
      ["be:9999", backend],
      ["be:9001", undefined],
      ["be:9001", down],
    ];
    for (const [jobId, url] of rows) {
      if (url === undefined) delete process.env.BACKEND_URL;
      else process.env.BACKEND_URL = url;
      const label = `${jobId} @ ${url}`;
      const result = await jobKeywords(jobId ?? "");
      const query = jobId === null ? "" : `?jobId=${encodeURIComponent(jobId)}`;
      const response = await GET(
        new Request(`http://local/api/jobs/keywords${query}`),
      );
      expect(response.status, label).toBe(result.status);
      expect([...response.headers], label).toEqual([
        ["content-type", "application/json"],
      ]);
      expect(await response.text(), label).toBe(JSON.stringify(result.body));
    }
  });
});

test.describe("profile levels", () => {
  let profilePostingLevels: typeof ProfileLevels.profilePostingLevels;
  let GET: typeof MyLevelsRoute.GET;
  let demoAccount: typeof DemoAccount.demoAccount;
  let server: Server;
  let backend: string;
  let loginHook: ReturnType<typeof registerHooks> | undefined;
  let fakeDir: string;
  let dataDir: string;
  let requests: string[] = [];
  let errors: ReturnType<typeof captureErrors>;

  const subject = "synthetic-subject";
  const version = "synthetic-v1";
  const contractLabels = [
    "2단계 규칙",
    "LLM 보충 끔",
    "제안 기준",
    "본인 확인 안 됨",
  ];
  // 이 시험이 바꾸는 환경 변수. 시험마다 처음 값으로 되돌린다.
  const envKeys = [
    "CAREER_DATA_DIR",
    "CAREER_PROFILE_NAMESPACE",
    "CAREER_PROFILE_DATABASE_URL",
    "CAREER_PROFILE_CA_FILE",
    "CAREER_ACCOUNT_STORE",
    "BACKEND_URL",
    "CAREER_LV_STAT",
  ] as const;
  const savedEnv: Partial<Record<(typeof envKeys)[number], string>> = {};
  // posting-levels.ts가 globalThis에 두는 RDS 연결. 시험이 만든 연결은 시험마다 닫는다.
  const pools = globalThis as unknown as {
    careerLevelPool?: { end(): Promise<void> };
  };

  // 가짜 백엔드: 공고 9101의 팀 문장(Spring /api/postings/{id}/skill-categories 모양, 합성 글)을 준다. 분석 결과
  // 답(LV_STAT)은 줄 기록으로 계산하므로 백엔드를 부르지 않는다. 받은 요청은 requests에 쌓인다.
  const item = (itemId: number, text: string, categoryCodes: string[]) => ({
    itemId,
    sourceCategory: "필수",
    text,
    assignment: {
      status: "CLASSIFIED",
      categoryCodes,
      excludedFromCounts: false,
      needsReview: false,
      relatedGroups: [],
    },
  });
  // 경로 → [상태, 본문]. 없는 경로는 404(없는 공고)다.
  const answers: Record<string, [number, string]> = {
    "/api/postings/9101/skill-categories": [
      200,
      JSON.stringify({
        postingId: 1,
        version,
        analysisStatus: "ANALYZED",
        recruitUnits: [
          {
            unitId: 1,
            name: "합성 단위",
            items: [
              item(1, "합성 서버 개발 경험", ["B"]),
              item(2, "Java 기반 합성 서비스 개발", ["L"]),
              item(3, "합성 코드 리뷰 경험", ["Q"]),
            ],
          },
        ],
      }),
    ],
  };

  // 1판 분석 결과(CONTRACT 모양): B 2.0, D 3.0, O 1.5, E 0.0, F 판정 불가(null), A 0.0.
  // L은 Java 2.5·Python 3.5(가장 높은 언어 Python, L 3.5)다. 분석 시각은 2026-11-28T00:00:00+09:00이다.
  function analyzed(): LvProfile {
    const p = profile({ B: 2.0, D: 3.0, O: 1.5, F: null });
    return {
      ...p,
      categories: {
        ...p.categories,
        L: {
          ...p.categories.L,
          lv: 3.5,
          languages: { Java: 2.5, Python: 3.5 },
          best: "Python",
        },
      },
    };
  }

  // 작업자처럼 profiles/<profileKey>.json에 결과(1판·2판)를 둔다.
  const profileFile = (p: LvAnyProfile) =>
    path.join(
      dataDir,
      "lv-stat",
      "profiles",
      `${contractKey(p.namespace, p.subjectId)}.json`,
    );
  async function store(p: LvAnyProfile) {
    const file = profileFile(p);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, JSON.stringify(p));
  }
  // 줄 기록 색인(lines/postings.json) 자리를 폴더로 바꾼다. 그 뒤로 줄 기록을 읽으면 던진다(EISDIR).
  async function breakLineStore() {
    const lines = path.join(dataDir, "lv-stat", "lines");
    await rm(lines, { recursive: true, force: true });
    await mkdir(path.join(lines, "postings.json"), { recursive: true });
  }

  // 2판 행 하나(lineRow): 줄 키, 글 없음, 그 줄에서 재는 카테고리, 값을 낸 카테고리, 모름인 카테고리, 점수,
  // 카테고리마다 값 × 20. 비교 값 없음, 확정, 분석 시각(v2Profile의 analyzedAt)이다.
  const row = (
    n: number,
    codes: string[],
    used: string[],
    unknown: string[],
    score: number,
    values: Record<string, number | null>,
  ) => ({
    keywordId: key(n),
    text: "",
    categoryCodes: codes,
    usedCodes: used,
    score,
    referenceScore: null,
    referenceKind: null,
    evaluationKind: "CONFIRMED",
    evaluatedAt: "2026-11-28T01:00:00.000Z",
    categoryValues: values,
    unknownCodes: unknown,
  });
  // 공고 9101(beforeEach의 줄 기록)을 v2Profile로 잰 답.
  // - 줄 1 [B] 이름 없음: B의 가장 높은 값(Spring 등 2.4) × 20 = 48
  // - 줄 2 [L, B] Java·Spring: L은 Java 2.5 → 50, B는 Java(byLanguage 2.2)·Spring(byTech 2.4) 중 2.4 → 48, 행 49
  // - 줄 3 [D] Aurora: 작업자가 잴 수 없는 이름이라 모름(행 없음, unknownAxes의 D 1)
  // - 줄 4: Q·S·H로 뺀 줄(점수 없음). mapping.lines는 뺀 줄도 센다(4).
  const v2Body = (taxonomyVersion = version) => ({
    jobId: "be:9101",
    taxonomyVersion,
    source: "LV_STAT",
    levels: [
      row(1, ["B"], ["B"], [], 48, { B: 48 }),
      row(2, ["L", "B"], ["L", "B"], [], 49, { L: 50, B: 48 }),
    ],
    sources: [
      {
        id: "lv-stat:synthetic-user",
        kind: "GITHUB",
        title: "synthetic-user",
        simulated: false,
      },
    ],
    labels: contractLabels,
    identityVerified: false,
    methodVersion: "lv-stat-s2-20261128",
    axes: {
      L: { score: 50, lines: 1, unknownLines: 0 },
      B: { score: 48, lines: 2, unknownLines: 0 },
    },
    unknownAxes: { D: 1 },
    reference: null,
    mapping: { status: "mapped", lines: 4 },
    profileVersion: 2,
    phase2: "done",
  });

  const publicV2Body = (taxonomyVersion = version) => {
    const { jobId, source, sources } = v2Body();
    const publicRow = (
      n: number,
      codes: string[],
      score: number,
      categoryValues: Record<string, number>,
    ) => ({
      keywordId: key(n),
      text: "",
      categoryCodes: codes,
      usedCodes: codes,
      score,
      referenceKind: null,
      referenceScore: null,
      evaluationKind: "CONFIRMED",
      evaluatedAt: "2026-11-28T01:00:00.000Z",
      categoryValues,
    });
    return {
      jobId,
      taxonomyVersion,
      source,
      sources,
      levels: [
        publicRow(1, ["B"], 48, { B: 48 }),
        publicRow(2, ["L", "B"], 49, { L: 50, B: 48 }),
      ],
      axes: { B: { score: 48, lines: 2 }, L: { score: 50, lines: 1 } },
      reference: null,
      mapping: { status: "mapped" },
    };
  };

  // my-levels route의 로그인 확인(store.ts의 user·isGuest)은 Next 요청 안에서만 쿠키를 읽는다. 그래서 이 시험에서는
  // route의 store만 시험용 로그인으로 바꾼다. 프로필 파일과 줄 기록은 실제 경로를 쓴다.
  type Login = {
    user: { id: string; email: string; name: string } | null;
    guest?: string;
  };
  const login = (value: Login | undefined) => {
    (globalThis as { lvStatTestLogin?: Login }).lvStatTestLogin = value;
  };
  const member = (id: string) =>
    login({ user: { id, email: `${id}@example.invalid`, name: "합성 회원" } });

  async function myLevels(query: string) {
    const response = await GET(
      new Request(`http://local/api/jobs/my-levels?${query}`),
    );
    return {
      status: response.status,
      cacheControl: response.headers.get("cache-control"),
      body: await response.json(),
    };
  }
  const levelsFailure = {
    status: 502,
    cacheControl: "private, no-store",
    body: { error: "저장된 사용자 LV를 불러오지 못했습니다." },
  };
  const noSavedLevels = {
    status: 503,
    cacheControl: "private, no-store",
    body: { error: "사용자 LV 저장소 미연결" },
  };
  const badInput = {
    status: 400,
    cacheControl: "private, no-store",
    body: { error: "공고와 분류 버전을 확인해 주세요." },
  };

  // RDS(저장된 LV)를 켜되 연결이 거부되는 곳을 준다. route가 RDS를 읽으면 오류(502)가 나서, 읽었는지 갈린다.
  // 돌려주는 값은 그 DB 주소(호스트:포트)다. 연결 오류의 글(message)에 들어간다.
  async function savedLevelsDown() {
    const url = `${(await closedPort()).replace("http://", "postgres://lv-test@")}/lv_test`;
    process.env.CAREER_PROFILE_DATABASE_URL = url;
    return new URL(url).host;
  }

  test.beforeAll(async () => {
    server = createServer((request, response) => {
      requests.push(request.url!);
      const [status, body] = answers[request.url!] ?? [404, "{}"];
      response
        .writeHead(status, { "Content-Type": "application/json" })
        .end(body);
    });
    await new Promise<void>((resolve) =>
      server.listen(0, "127.0.0.1", resolve),
    );
    backend = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    fakeDir = await mkdtemp(path.join(tmpdir(), "lv-stat-login-"));
    const fakeStore = path.join(fakeDir, "store.cjs");
    await writeFile(
      fakeStore,
      [
        "// 시험용 로그인: 시험이 globalThis.lvStatTestLogin에 넣은 사람이 로그인 사용자다.",
        "exports.user = async () => globalThis.lvStatTestLogin?.user ?? null;",
        "exports.isGuest = (id) => globalThis.lvStatTestLogin?.guest === id;",
      ].join("\n"),
    );
    loginHook = registerHooks({
      resolve: (specifier, context, nextResolve) =>
        nextResolve(
          specifier === "@/lib/server/store" &&
            context.parentURL?.endsWith("/app/api/jobs/my-levels/route.ts")
            ? fakeStore
            : specifier,
          context,
        ),
    });
    ({ profilePostingLevels } = loadContractModule(
      "@/lib/server/profile-levels",
    ));
    ({ GET } = loadContractModule("@/app/api/jobs/my-levels/route"));
    ({ demoAccount } = loadContractModule("@/lib/server/demo-account"));
  });

  test.afterAll(async () => {
    loginHook?.deregister();
    delete (globalThis as { lvStatTestLogin?: Login }).lvStatTestLogin;
    await rm(fakeDir, { recursive: true, force: true });
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
  });

  test.beforeEach(async () => {
    for (const variable of envKeys) savedEnv[variable] = process.env[variable];
    closeDb();
    dataDir = await mkdtemp(path.join(tmpdir(), "lv-stat-levels-"));
    process.env.CAREER_DATA_DIR = dataDir;
    process.env.CAREER_PROFILE_NAMESPACE = "staging";
    delete process.env.CAREER_PROFILE_DATABASE_URL;
    delete process.env.CAREER_PROFILE_CA_FILE;
    delete process.env.CAREER_ACCOUNT_STORE;
    process.env.BACKEND_URL = backend;
    // 스테이징 웹처럼 스위치를 켠다. 꺼진 경우(운영)는 따로 시험한다.
    process.env.CAREER_LV_STAT = "on";
    requests = [];
    errors = captureErrors();
    login(undefined);
    // 공고 9101의 줄 기록과 색인(약속 C2, 지어낸 키): [B] 이름 없음, [L, B] Java·Spring(택1),
    // [D] Aurora(작업자가 잴 수 없는 이름), Q·S·H로 뺀 줄.
    await writeLines(dataDir, { "9101": [key(1), key(2), key(3), key(4)] }, [
      line(1, { categories: ["B"] }),
      line(2, {
        categories: ["L", "B"],
        names: [
          name("Java", "language", "L"),
          name("Java", "language", "B"),
          name("Spring", "backend_framework", "B", "choose"),
        ],
      }),
      line(3, { categories: ["D"], names: [name("Aurora", "rdbms", "D")] }),
      line(4, { status: "excluded", reason: "qsh" }),
    ]);
  });

  test.afterEach(async () => {
    errors.restore();
    login(undefined);
    closeDb();
    await pools.careerLevelPool?.end();
    delete pools.careerLevelPool;
    for (const variable of envKeys) {
      const value = savedEnv[variable];
      if (value === undefined) delete process.env[variable];
      else process.env[variable] = value;
    }
    await rm(dataDir, { recursive: true, force: true });
  });

  test("rows, axes and mapping come from the line records, not the posting sentences", async () => {
    await store(v2Profile());
    expect(await profilePostingLevels(subject, "be:9101", version)).toEqual(
      v2Body(),
    );
    // 가짜 백엔드에는 공고 9101의 팀 문장이 있지만 받으러 가지 않는다.
    expect(requests).toEqual([]);
    // mapping.lines는 색인에 있는 그 공고의 서로 다른 줄 키 수다(기록이 아직 없는 줄도 센다). 행·축은 그대로다.
    await writeLines(
      dataDir,
      { "9101": [key(1), key(2), key(3), key(4), key(5)] },
      [],
    );
    expect(await profilePostingLevels(subject, "be:9101", version)).toEqual({
      ...v2Body(),
      mapping: { status: "mapped", lines: 5 },
    });
  });

  test("a v1 profile scores only plain lines and says it is v1 (Review Focus 1)", async () => {
    // 1판 B 2.0: 이름 없는 줄 1만 B LV로 낸다(× 20 = 40). 이름이 적힌 줄 2(L·B)와 줄 3(D)은 1판에 그 기술 값이
    // 없어 모름이다(다시 분석하면 나온다). 방식·분석 시각은 1판 결과 파일 값이다.
    await store(analyzed());
    expect(await profilePostingLevels(subject, "be:9101", version)).toEqual({
      ...v2Body(),
      levels: [
        {
          ...row(1, ["B"], ["B"], [], 40, { B: 40 }),
          evaluatedAt: "2026-11-28T00:00:00+09:00",
        },
      ],
      methodVersion: "lv-stat-s2-20261127",
      axes: { B: { score: 40, lines: 1, unknownLines: 1 } },
      unknownAxes: { L: 1, D: 1 },
      profileVersion: 1,
      phase2: null,
    });
  });

  test("an unmapped posting answers not_mapped_yet with no rows", async () => {
    // 줄 색인에 없는 공고(매핑 전)는 행도 축도 경쟁자 평균도 없다.
    await store(v2Profile());
    expect(await profilePostingLevels(subject, "be:9999", version)).toEqual({
      ...v2Body(),
      jobId: "be:9999",
      levels: [],
      axes: {},
      unknownAxes: {},
      reference: null,
      mapping: { status: "not_mapped_yet", lines: 0 },
    });
  });

  test("the version is not used and is echoed as taxonomyVersion", async () => {
    await store(v2Profile());
    expect(await profilePostingLevels(subject, "be:9101", null)).toEqual(
      v2Body(""),
    );
    expect(
      await profilePostingLevels(subject, "be:9101", "other-version"),
    ).toEqual(v2Body("other-version"));
  });

  test("labels, method, account, analysis time and phase2 are the profile file's", async () => {
    // fixture와 다른 합성 값으로 확인한다. 기술별 계산 중(running)이어도 점수는 같다.
    await store(
      v2Profile(subject, (p) => {
        p.login = "synthetic-login";
        p.method = "synthetic-method-v9";
        p.labels = ["합성 라벨 1", "합성 라벨 2"];
        p.analyzedAt = "2026-11-27T12:34:56.000Z";
        p.phase2 = "running";
      }),
    );
    const body = v2Body();
    expect(await profilePostingLevels(subject, "be:9101", version)).toEqual({
      ...body,
      levels: body.levels.map((level) => ({
        ...level,
        evaluatedAt: "2026-11-27T12:34:56.000Z",
      })),
      sources: [
        {
          id: "lv-stat:synthetic-login",
          kind: "GITHUB",
          title: "synthetic-login",
          simulated: false,
        },
      ],
      labels: ["합성 라벨 1", "합성 라벨 2"],
      methodVersion: "synthetic-method-v9",
      phase2: "running",
    });
  });

  test("no profile returns null without reading the line store", async () => {
    // 줄 기록을 읽으면 던진다. 결과 파일이 없으면 줄 기록을 읽지 않고 null이다.
    await breakLineStore();
    expect(await profilePostingLevels(subject, "be:9101", version)).toBeNull();
    // 다른 사람의 결과, 다른 namespace의 결과는 이 사람 것이 아니다.
    await store(v2Profile("synthetic-other"));
    await store({ ...v2Profile(), namespace: "other-namespace" });
    expect(await profilePostingLevels(subject, "be:9101", version)).toBeNull();
    // namespace는 로그인 저장소와 같은 CAREER_PROFILE_NAMESPACE다. 그 namespace에서는 이 사람의 결과라 줄 기록을
    // 읽는다(그래서 던진다).
    process.env.CAREER_PROFILE_NAMESPACE = "other-namespace";
    await expect(
      profilePostingLevels(subject, "be:9101", version),
    ).rejects.toThrow();
  });

  test("an unreadable line store throws", async () => {
    await store(v2Profile());
    await breakLineStore();
    await expect(
      profilePostingLevels(subject, "be:9101", version),
    ).rejects.toThrow();
  });

  test("a member receives only scored row categories and numeric values; an admin retains raw diagnostics", async () => {
    member(subject);
    await store(v2Profile());
    await writeLines(dataDir, { "9111": [key(1)] }, [
      line(1, { categories: ["E", "F"] }),
    ]);
    const query = "jobId=be:9111&role=ADMIN&subjectId=synthetic-admin";
    const publicResponse = await withRoleStore("synthetic-admin", () =>
      myLevels(query),
    );
    expect(publicResponse).toEqual({
      status: 200,
      cacheControl: "private, no-store",
      body: {
        ...publicV2Body(""),
        jobId: "be:9111",
        levels: [
          {
            ...publicV2Body().levels[0],
            categoryCodes: ["E"],
            usedCodes: ["E"],
            score: 0,
            categoryValues: { E: 0 },
          },
        ],
        axes: { E: { score: 0, lines: 1 } },
      },
    });
    const adminResponse = await withRoleStore(subject, () =>
      myLevels("jobId=be:9111"),
    );
    expect(adminResponse.body).toEqual({
      ...v2Body(""),
      jobId: "be:9111",
      levels: [row(1, ["E", "F"], ["E"], ["F"], 0, { E: 0, F: null })],
      axes: { E: { score: 0, lines: 1, unknownLines: 0 } },
      unknownAxes: { F: 1 },
      mapping: { status: "mapped", lines: 1 },
    });
  });

  test("공고 LV 조회의 기대 회원과 현재 세션이 다르면 점수를 보내지 않는다", async () => {
    member(subject);
    await store(v2Profile());
    const read = (id: string) =>
      GET(
        new Request("http://local/api/jobs/my-levels?jobId=be:9101", {
          headers: { "x-lv-member": id },
        }),
      );
    const mismatch = await read("synthetic-other");
    expect(mismatch.status).toBe(412);
    expect((await mismatch.json()).levels).toBeUndefined();
    const own = await read(subject);
    expect(own.status).toBe(200);
    expect(own.headers.get("x-lv-member-checked")).toBe("1");
    expect((await own.json()).source).toBe("LV_STAT");
  });
  test("route reads the profile before saved levels", async () => {
    member(subject);
    await store(v2Profile());
    // 역할과 저장 LV를 담은 RDS가 연결을 거부해도 결과 파일이 있으면 그 점수를 받는다.
    await savedLevelsDown();
    expect(await myLevels(`jobId=be:9101&version=${version}`)).toEqual({
      status: 200,
      cacheControl: "private, no-store",
      body: publicV2Body(),
    });
    // 역할 DB 불통이어도 로컬 점수를 돌려주고, 오류 이름만 기록한다.
    expect(errors.calls).toEqual([
      ["LV role lookup failed", { error: "Error" }],
    ]);
    expect(requests).toEqual([]);
  });

  test("the member still receives their own LV when the application database is absent or its query fails", async () => {
    member(subject);
    await store(v2Profile());
    process.env.CAREER_ACCOUNT_STORE = "rds";
    const expected = {
      status: 200,
      cacheControl: "private, no-store",
      body: publicV2Body(""),
    };
    expect(await myLevels("jobId=be:9101")).toEqual(expected);
    await withApplicationPool(
      new Error("synthetic failure"),
      async (attempts) => {
        expect(await myLevels("jobId=be:9101")).toEqual(expected);
        expect(attempts()).toBe(1);
      },
    );
  });

  test("route answers with separate competitor and accepted averages and no applicant details", async () => {
    member(subject);
    await store(v2Profile());
    // 공고 9108: 이름 없는 [B] 줄 하나. 나는 B 2.4(× 20 = 48)이고, 지원한 c1·c2·c3은 B 2.0·3.0·2.5(40·60·50)다.
    await writeLines(dataDir, { "9108": [key(81)] }, [
      line(81, { categories: ["B"] }),
    ]);
    for (const [id, b] of [
      ["c1", 2.0],
      ["c2", 3.0],
      ["c3", 2.5],
      ["p1", 3.5],
      ["p2", 4.0],
      ["p3", 4.5],
    ] as const) {
      await store(
        v2Profile(id, (p) => {
          p.login = `synthetic-${id}`;
          p.categories.B = {
            ...p.categories.B,
            lv: b,
            byTech: {},
            byKind: {},
            byBranch: {},
            byLanguage: {},
          };
        }),
      );
    }
    // c4는 나와 같은 GitHub 계정(synthetic-user)이라 경쟁자가 아니다(B 5.0이 섞이면 평균이 바뀐다).
    await store(
      v2Profile("c4", (p) => {
        p.categories.B = {
          ...p.categories.B,
          lv: 5.0,
          byTech: {},
          byKind: {},
          byBranch: {},
          byLanguage: {},
        };
      }),
    );
    const { status, body } = await withApplicationPool(
      [
        "c1",
        "c2",
        { subject_id: "c3", is_accepted: false },
        { subject_id: "c4", is_accepted: true },
        { subject_id: "p1", is_accepted: true },
        { subject_id: "p2", is_accepted: true },
        { subject_id: "p3", is_accepted: true },
      ],
      () => myLevels("jobId=be:9108"),
    );
    expect(status).toBe(200);
    expect(body.reference).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 50 },
    });
    expect(body.acceptedReference).toEqual({
      kind: "ACCEPTED_MEMBERS",
      count: 3,
      axes: { B: 80 },
    });
    expect(body.axes).toEqual({ B: { score: 48, lines: 1 } });
    // 다른 회원의 id·계정은 답 어디에도 없다.
    for (const leak of [
      "c1",
      "c2",
      "c3",
      "c4",
      "synthetic-c1",
      "synthetic-c2",
      "synthetic-c3",
      "synthetic-p1",
      "synthetic-p2",
      "synthetic-p3",
    ])
      expect(JSON.stringify(body), leak).not.toContain(`"${leak}"`);
  });

  test("route falls back to saved levels without a profile", async () => {
    member(subject);
    const asked = `jobId=be:9101&version=${version}`;
    // RDS 설정이 없으면 지금처럼 503
    expect(await myLevels(asked)).toEqual(noSavedLevels);
    // RDS를 읽다가 실패하면 지금처럼 502(결과 파일이 없을 때 RDS를 읽는다)
    await savedLevelsDown();
    expect(await myLevels(asked)).toEqual(levelsFailure);
    expect(requests).toEqual([]);
  });

  test("route takes the saved-levels path when the staging switch is off, even with a profile", async () => {
    // 스위치가 꺼진 웹(운영)은 결과 파일을 읽지 않고 지금처럼 저장된 LV(RDS)만 읽는다. 정확히 'on'일 때만 켜진다.
    member(subject);
    await store(v2Profile());
    const asked = `jobId=be:9101&version=${version}`;
    for (const value of [undefined, "", "off", "ON", "true"]) {
      if (value === undefined) delete process.env.CAREER_LV_STAT;
      else process.env.CAREER_LV_STAT = value;
      // RDS 설정이 없으면 503이다(결과 파일로 계산했다면 200이다). RDS 길은 분류 버전이 있어야 해서
      // 버전 없는 물음은 400이다.
      expect(await myLevels(asked), String(value)).toEqual(noSavedLevels);
      expect(await myLevels("jobId=be:9101"), String(value)).toEqual(badInput);
    }
    // RDS를 읽다 실패하면 502다: 결과 파일 대신 RDS를 읽었다.
    await savedLevelsDown();
    expect(await myLevels(asked)).toEqual(levelsFailure);
    // 켜면 같은 회원·같은 결과 파일로 계산한다(RDS에서 역할 확인에 실패하면 회원 공개 점수를 준다).
    process.env.CAREER_LV_STAT = "on";
    expect(await myLevels(asked)).toEqual({
      status: 200,
      cacheControl: "private, no-store",
      body: publicV2Body(),
    });
    expect(requests).toEqual([]);
  });

  test("route reads only the session user's profile", async () => {
    member(subject);
    await store(v2Profile("synthetic-other"));
    // 주소에 다른 사람 id를 넣어도 로그인한 사람의 결과만 읽는다(이 사람은 결과가 없어 RDS로 간다).
    expect(
      await myLevels(
        `jobId=be:9101&version=${version}&userId=synthetic-other&subjectId=synthetic-other&subject=synthetic-other`,
      ),
    ).toEqual(noSavedLevels);
    expect(requests).toEqual([]);
  });

  test("route answers 502 when the line store cannot be read, and logs the error name only", async () => {
    member(subject);
    await store(v2Profile());
    // 줄 기록 색인 자리가 폴더다(EISDIR). 이 오류의 글(message)에는 색인 경로가 있다.
    await breakLineStore();
    expect(await myLevels(`jobId=be:9101&version=${version}`)).toEqual(
      levelsFailure,
    );
    expect(errors.calls).toEqual([
      ["My levels lookup failed", { jobId: "be:9101", error: "Error" }],
    ]);
    const logged = JSON.stringify(errors.calls);
    for (const leak of [dataDir, "postings.json", "EISDIR"])
      expect(logged, leak).not.toContain(leak);
  });

  test("route logs a profile it cannot read without the file path", async () => {
    member(subject);
    const asked = `jobId=be:9101&version=${version}`;
    const file = profileFile(v2Profile());
    // 결과 파일 자리가 폴더다(EISDIR).
    await mkdir(file, { recursive: true });
    expect(await myLevels(asked)).toEqual(levelsFailure);
    // 결과 파일을 읽을 권한이 없다(EACCES). 이 오류의 글(message)에는 결과 파일 경로가 있다.
    await rm(file, { recursive: true });
    await store(v2Profile());
    await chmod(file, 0o000);
    expect(await myLevels(asked)).toEqual(levelsFailure);
    // 기록은 오류 이름만 남긴다. 백엔드는 부르지 않았다.
    expect(errors.calls).toEqual([
      ["My levels lookup failed", { jobId: "be:9101", error: "Error" }],
      ["My levels lookup failed", { jobId: "be:9101", error: "Error" }],
    ]);
    const logged = JSON.stringify(errors.calls);
    for (const leak of [
      dataDir,
      contractKey("staging", subject),
      "EISDIR",
      "EACCES",
    ])
      expect(logged, leak).not.toContain(leak);
    expect(requests).toEqual([]);
  });

  test("route logs a saved-levels failure without the database address", async () => {
    member(subject);
    const database = await savedLevelsDown();
    expect(await myLevels(`jobId=be:9101&version=${version}`)).toEqual(
      levelsFailure,
    );
    // 연결 오류의 글(message)에는 DB 주소가 있어 이름만 남긴다.
    expect(errors.calls).toEqual([
      ["My levels lookup failed", { jobId: "be:9101", error: "Error" }],
    ]);
    const logged = JSON.stringify(errors.calls);
    for (const leak of [database, "lv-test", "ECONNREFUSED"])
      expect(logged, leak).not.toContain(leak);
  });

  test("route gives the demo account saved levels even with a profile", async () => {
    // 데모 계정은 로그인 화면의 '데모 계정으로 로그인'으로 누구나 같이 쓴다. 그 계정의 결과 파일이 있어도 읽지 않고
    // 지금처럼 저장된 LV(RDS의 DEMO 행)를 읽는다. 분석 결과는 요청한 사람에게만 보인다.
    await store(v2Profile("demo-user"));
    login({
      user: {
        id: "demo-user",
        email: demoAccount.email,
        name: demoAccount.name,
      },
    });
    const asked = `jobId=be:9101&version=${version}`;
    // RDS 설정이 없으면 503, RDS를 읽다 실패하면 502다. RDS 길이라 분류 버전이 없으면 400이다.
    expect(await myLevels(asked)).toEqual(noSavedLevels);
    expect(await myLevels("jobId=be:9101")).toEqual(badInput);
    await savedLevelsDown();
    expect(await myLevels(asked)).toEqual(levelsFailure);
    // 같은 id라도 데모 이메일이 아닌 회원은 그 결과 파일로 계산한다(읽을 수 있는 결과 파일이다).
    member("demo-user");
    expect(await myLevels(asked)).toEqual({
      status: 200,
      cacheControl: "private, no-store",
      body: publicV2Body(),
    });
    expect(requests).toEqual([]);
  });

  test("route checks login and input before reading a profile", async () => {
    await store(v2Profile());
    await store(v2Profile("synthetic-guest"));
    const asked = `jobId=be:9101&version=${version}`;
    const unauthorized = {
      status: 401,
      cacheControl: "private, no-store",
      body: { error: "로그인이 필요합니다." },
    };
    // 로그인 안 함, 손님(결과 파일이 있어도)
    expect(await myLevels(asked)).toEqual(unauthorized);
    login({
      user: {
        id: "synthetic-guest",
        email: "synthetic-guest@example.invalid",
        name: "손님",
      },
      guest: "synthetic-guest",
    });
    expect(await myLevels(asked)).toEqual(unauthorized);
    // 공고가 없거나 200자를 넘는 요청, 분류 버전이 빈 값이거나 160자를 넘는 요청은 결과 파일이 있어도 400이다.
    member(subject);
    for (const query of [
      `version=${version}`,
      `jobId=${"x".repeat(201)}`,
      "jobId=be:9101&version=",
      `jobId=be:9101&version=${"v".repeat(161)}`,
    ])
      expect(await myLevels(query), query.slice(0, 40)).toEqual(badInput);
    // 분류 버전은 없어도 된다. 결과 파일이 있으면 줄 기록으로 답한다(taxonomyVersion은 빈 글).
    expect(await myLevels("jobId=be:9101")).toEqual({
      status: 200,
      cacheControl: "private, no-store",
      body: publicV2Body(""),
    });
    // 공고 200자·분류 버전 160자까지는 받는다(이 공고는 백엔드 공고 꼴이 아니라 매핑 전이다).
    expect(
      (await myLevels(`jobId=${"x".repeat(200)}&version=${"v".repeat(160)}`))
        .status,
    ).toBe(200);
    // 결과 파일이 없으면 저장된 LV(RDS) 길이라 분류 버전이 있어야 한다.
    await rm(profileFile(v2Profile()));
    expect(await myLevels("jobId=be:9101")).toEqual(badInput);
    expect(requests).toEqual([]);
  });
});

// app/api/lv-stat/analysis/route.ts의 POST·GET을 직접 부른다. 같은 확인을 dev 서버로 하는 e2e
// (tests/lv-stat-analysis.spec.ts)는 CI가 돌리지 않아서, 서버 쪽 규칙을 CI가 돌리는 이 계약 시험에도 둔다.
test.describe("analysis api", () => {
  let GET: typeof AnalysisRoute.GET;
  let POST: typeof AnalysisRoute.POST;
  let DELETE: typeof AnalysisRoute.DELETE;
  let realStore: typeof Store;
  let demoAccount: typeof DemoAccount.demoAccount;
  let loginHook: ReturnType<typeof registerHooks> | undefined;
  let fakeDir: string;
  let dataDir: string;
  let errors: ReturnType<typeof captureErrors>;

  const namespace = "staging";
  const signIn = "로그인이 필요합니다.";
  const badOrigin = "요청 출처를 확인할 수 없습니다.";
  const urlHelp =
    "GitHub 계정 주소를 넣어 주세요. 예: https://github.com/아이디";
  const demoRefused = "데모 계정은 GitHub 분석을 할 수 없어요.";
  const busy = "이미 분석 중이에요. 끝나면 다시 시도해 주세요.";
  const full = "지금 분석 요청이 많아요. 잠시 뒤 다시 시도해 주세요.";
  const requestFailed = "분석 요청을 처리하지 못했어요.";
  const lookupFailed = "분석 결과를 불러오지 못했어요.";
  const switchedOff = "GitHub 분석을 쓸 수 없어요.";
  const uuidV4 =
    /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  // 이 시험이 바꾸는 환경 변수. 시험마다 처음 값으로 되돌린다.
  const envKeys = [
    "CAREER_DATA_DIR",
    "CAREER_PROFILE_NAMESPACE",
    "CAREER_LV_STAT",
  ] as const;
  const savedEnv: Partial<Record<(typeof envKeys)[number], string>> = {};

  // route의 store(@/lib/server/store)만 시험용으로 바꾼다. store.ts의 user·isGuest는 Next 요청 안에서만 쿠키를
  // 읽고 rateLimit은 SQLite를 쓰기 때문이다. 로그인 사용자·손님 id·rateLimit이 던질 것은 시험이 정하고,
  // originCheck·jsonBody는 진짜 store.ts 함수를 부른다. route가 부른 store 함수와 인자는 calls에 순서대로 쌓인다.
  // 요청·결과 파일(lib/server/lv-stat.ts)은 진짜이고, 시험마다 새 CAREER_DATA_DIR에 쓴다.
  type Account = { id: string; email: string; name: string };
  type Double = {
    user: Account | null;
    guest?: string;
    limitError?: unknown;
    calls: unknown[][];
    originCheck: (req: Request) => void;
    jsonBody: (req: Request) => Promise<unknown>;
  };
  let double: Double;
  const as = (user: Account | null, guest?: string) => {
    double.user = user;
    double.guest = guest;
  };
  const member = (id: string) =>
    as({ id, email: `${id}@example.invalid`, name: "합성 회원" });
  const guest = (id: string) =>
    as({ id, email: `${id}@example.invalid`, name: "손님" }, id);
  const demo = () =>
    as({ id: "demo-user", email: demoAccount.email, name: demoAccount.name });
  // 지금까지 쌓인 store 부름을 꺼내고 비운다.
  const took = () => double.calls.splice(0);
  // 회원의 POST가 지나는 store 부름: 출처 → 로그인 → 손님 확인 → rateLimit(키 lv-stat:<id>, 최대 6) → 본문
  const memberCalls = (id: string) => [
    ["originCheck"],
    ["user"],
    ["isGuest", id],
    ["rateLimit", `lv-stat:${id}`, 6],
    ["jsonBody"],
  ];

  const sameSite = { origin: "http://local", host: "local" };
  async function answer(response: Response) {
    return {
      status: response.status,
      cacheControl: response.headers.get("cache-control"),
      body: await response.json(),
    };
  }
  // body가 글이면 그대로 보내고(JSON 아닌 본문), 아니면 JSON으로 보낸다.
  async function post(
    body: unknown,
    headers: Record<string, string> = sameSite,
  ) {
    return answer(
      await POST(
        new Request("http://local/api/lv-stat/analysis", {
          method: "POST",
          headers: { "content-type": "application/json", ...headers },
          body: typeof body === "string" ? body : JSON.stringify(body),
        }),
      ),
    );
  }
  const get = async () => answer(await GET());
  const refused = (status: number, error: string) => ({
    status,
    cacheControl: "private, no-store",
    body: { error },
  });
  const found = (job: LvJob | null, profile: LvAnyProfile | null = null) => ({
    status: 200,
    cacheControl: "private, no-store",
    body: { job, profile: profile && expectedMemberProfile(profile) },
  });
  // 회원의 POST가 202이고 그 job을 준다.
  async function queued(url = "https://github.com/synthetic-user") {
    const { status, body } = await post({ url });
    expect(status, url).toBe(202);
    return body.job as LvJob;
  }

  const jobsDir = () => path.join(dataDir, "lv-stat", "jobs");
  const jobPath = (id: string) => path.join(jobsDir(), `${id}.json`);
  const profilePath = (subjectId: string) =>
    path.join(
      dataDir,
      "lv-stat",
      "profiles",
      `${contractKey(namespace, subjectId)}.json`,
    );
  async function jobFiles() {
    try {
      return (await readdir(jobsDir())).sort();
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === "ENOENT") return [];
      throw error;
    }
  }
  async function writeJson(file: string, value: unknown) {
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, JSON.stringify(value));
  }
  const resultOf = (subjectId: string, jobId: string): LvProfile => ({
    ...profile({ B: 2.0 }),
    subjectId,
    jobId,
  });
  // 작업자가 끝낸 요청 파일과 그 결과 파일(CONTRACT 모양)을 둔다.
  async function finished(subjectId: string) {
    const job: LvJob = {
      id: "6f1c2a3b-4d5e-4f60-8a7b-9c0d1e2f3a4b",
      namespace,
      subjectId,
      login: "synthetic-user",
      input: "https://github.com/synthetic-user",
      status: "done",
      createdAt: "2026-11-28T00:00:00.000Z",
      stage: "끝",
      progress: { done: 1, total: 1 },
      startedAt: "2026-11-28T00:00:01.000Z",
      finishedAt: "2026-11-28T00:01:00.000Z",
      profileKey: contractKey(namespace, subjectId),
    };
    const result = resultOf(subjectId, job.id);
    await writeJson(jobPath(job.id), job);
    await writeJson(profilePath(subjectId), result);
    return { job, profile: result };
  }

  // 진짜 store.ts rateLimit이 최대 6일 때 7번째 부름에서 던지는 글. 이 시험의 dataDir에 새 SQLite를 열어 재고 닫는다.
  function storeLimitMessage() {
    const shared = globalThis as unknown as { careerDb?: { close(): void } };
    const previous = shared.careerDb;
    // store.ts db()가 globalThis에 둔 연결을 비워 새 dataDir에 새로 열게 한다. delete를 쓰면 TS가 아래
    // finally에서 careerDb를 없는 값으로 좁혀서 Reflect로 지운다.
    Reflect.deleteProperty(shared, "careerDb");
    try {
      for (let i = 0; i < 6; i++) realStore.rateLimit("lv-stat:limit-probe", 6);
      try {
        realStore.rateLimit("lv-stat:limit-probe", 6);
      } catch (error) {
        return (error as Error).message;
      }
      throw new Error("store.ts rateLimit allowed a 7th call with max 6");
    } finally {
      shared.careerDb?.close();
      if (previous) shared.careerDb = previous;
      else delete shared.careerDb;
    }
  }

  test.beforeAll(async () => {
    fakeDir = await mkdtemp(path.join(tmpdir(), "lv-stat-analysis-login-"));
    const fakeStore = path.join(fakeDir, "store.cjs");
    await writeFile(
      fakeStore,
      [
        "// 시험용 store: 시험이 globalThis.lvStatAnalysisTest에 둔 값으로 답하고, 부른 함수와 인자를 calls에 남긴다.",
        "const t = () => globalThis.lvStatAnalysisTest;",
        "const called = (...call) => t().calls.push(call);",
        "exports.originCheck = (req) => { called('originCheck'); t().originCheck(req); };",
        "exports.user = async () => { called('user'); return t().user; };",
        "exports.isGuest = (id) => { called('isGuest', id); return t().guest === id; };",
        "exports.rateLimit = (key, max) => { called('rateLimit', key, max); if (t().limitError !== undefined) throw t().limitError; };",
        "exports.jsonBody = (req) => { called('jsonBody'); return t().jsonBody(req); };",
      ].join("\n"),
    );
    loginHook = registerHooks({
      resolve: (specifier, context, nextResolve) =>
        nextResolve(
          specifier === "@/lib/server/store" &&
            context.parentURL?.endsWith("/app/api/lv-stat/analysis/route.ts")
            ? fakeStore
            : specifier,
          context,
        ),
    });
    realStore = loadContractModule("@/lib/server/store");
    ({ demoAccount } = loadContractModule("@/lib/server/demo-account"));
    ({ GET, POST, DELETE } = loadContractModule(
      "@/app/api/lv-stat/analysis/route",
    ));
  });

  test.afterAll(async () => {
    loginHook?.deregister();
    await rm(fakeDir, { recursive: true, force: true });
  });

  test.beforeEach(async () => {
    for (const key of envKeys) savedEnv[key] = process.env[key];
    dataDir = await mkdtemp(path.join(tmpdir(), "lv-stat-analysis-"));
    process.env.CAREER_DATA_DIR = dataDir;
    process.env.CAREER_PROFILE_NAMESPACE = namespace;
    // 스테이징 웹처럼 스위치를 켠다. 꺼진 경우(운영)는 따로 시험한다.
    process.env.CAREER_LV_STAT = "on";
    double = {
      user: null,
      calls: [],
      originCheck: realStore.originCheck,
      jsonBody: realStore.jsonBody,
    };
    (globalThis as { lvStatAnalysisTest?: Double }).lvStatAnalysisTest = double;
    errors = captureErrors();
  });

  test.afterEach(async () => {
    errors.restore();
    delete (globalThis as { lvStatAnalysisTest?: Double }).lvStatAnalysisTest;
    for (const key of envKeys) {
      const value = savedEnv[key];
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
    await rm(dataDir, { recursive: true, force: true });
  });

  test("deleting an analysis immediately removes the applicant from all cached postings", async () => {
    const ids = ["c1", "c2", "c3"];
    for (const id of ids) {
      await writeJson(
        profilePath(id),
        v2Profile(id, (p) => {
          p.login = `synthetic-${id}`;
        }),
      );
    }
    const { applicantReferences } = loadContractModule(
      "@/lib/server/lv-competitors",
    );
    const reference = async (jobId: string) =>
      (await applicantReferences(
        jobId,
        { subjectId: "viewer", login: "synthetic-viewer" },
        [line(1, { categories: ["B"] })],
        1_000_000,
      )).reference;
    const postings = ["be:9101", "be:9102"];
    closeDb();
    try {
      await withApplicationPool(ids, async () => {
        for (const jobId of postings)
          expect((await reference(jobId))?.count).toBe(3);
        member("c3");
        const deletion = await DELETE(
          new Request("http://local/api/lv-stat/analysis", {
            method: "DELETE",
            headers: sameSite,
            body: JSON.stringify({ analysisId: v2Profile("c3").jobId }),
          }),
        );
        expect(deletion.status).toBe(200);
        for (const jobId of postings) expect(await reference(jobId)).toBeNull();
      });
    } finally {
      closeDb();
    }
  });

  test("signed-out visitors and guests get 401 on POST and GET", async () => {
    // 손님 id의 요청·결과 파일이 있어도 401이다.
    await finished("synthetic-guest");
    const before = await jobFiles();
    const input = { url: "https://github.com/synthetic-user" };
    as(null);
    expect(await post(input)).toEqual(refused(401, signIn));
    expect(took()).toEqual([["originCheck"], ["user"]]);
    expect(await get()).toEqual(refused(401, signIn));
    expect(took()).toEqual([["user"]]);
    guest("synthetic-guest");
    expect(await post(input)).toEqual(refused(401, signIn));
    expect(took()).toEqual([
      ["originCheck"],
      ["user"],
      ["isGuest", "synthetic-guest"],
    ]);
    expect(await get()).toEqual(refused(401, signIn));
    expect(took()).toEqual([["user"], ["isGuest", "synthetic-guest"]]);
    // rateLimit·본문 읽기 전에 막아 요청 파일이 늘지 않는다.
    expect(await jobFiles()).toEqual(before);
    expect(errors.calls).toEqual([]);
  });

  test("with the staging switch off, POST and GET are 404 before the session or any file is read", async () => {
    // 스테이징 웹 유닛만 CAREER_LV_STAT=on이다(deploy/web/deploy.sh). 정확히 'on'이 아니면 모두 꺼짐이다.
    member("member-a");
    const input = { url: "https://github.com/synthetic-user" };
    const offValues = [undefined, "", "off", "ON", "On", "true", "1", " on"];
    for (const value of offValues) {
      if (value === undefined) delete process.env.CAREER_LV_STAT;
      else process.env.CAREER_LV_STAT = value;
      const label = JSON.stringify(value ?? null);
      expect(await post(input), label).toEqual(refused(404, switchedOff));
      expect(await get(), label).toEqual(refused(404, switchedOff));
      // 출처·로그인·rateLimit·본문을 보지 않고, 데이터 폴더에 아무것도 만들지 않는다.
      expect(took(), label).toEqual([]);
      expect(await readdir(dataDir), label).toEqual([]);
    }
    // 읽으면 실패하는 요청 파일(권한 없음)과 결과 자리(폴더)가 있어도 404다.
    process.env.CAREER_LV_STAT = "off";
    const planted = await finished("member-a");
    await chmod(jobPath(planted.job.id), 0o000);
    await rm(profilePath("member-a"));
    await mkdir(profilePath("member-a"));
    expect(await get()).toEqual(refused(404, switchedOff));
    expect(await post(input)).toEqual(refused(404, switchedOff));
    expect(took()).toEqual([]);
    expect(await jobFiles()).toEqual([`${planted.job.id}.json`]);
    expect(errors.calls).toEqual([]);
    // 켜면 같은 회원의 GET이 그 파일을 읽다가 실패한다(500). 위의 404는 파일을 읽지 않은 것이다.
    process.env.CAREER_LV_STAT = "on";
    expect(await get()).toEqual(refused(500, lookupFailed));
    expect(took()).toEqual([["user"], ["isGuest", "member-a"]]);
    expect(errors.calls).toEqual([
      ["LV analysis lookup failed", { error: "Error" }],
    ]);
  });

  test("a POST from another site, without an origin, or with origin null is 403", async () => {
    member("member-a");
    const input = { url: "https://github.com/synthetic-user" };
    const origins: Record<string, string>[] = [
      { origin: "https://untrusted.example", host: "local" },
      { host: "local" },
      { origin: "null", host: "local" },
    ];
    for (const headers of origins) {
      expect(await post(input, headers), JSON.stringify(headers)).toEqual(
        refused(403, badOrigin),
      );
      // 출처를 가장 먼저 본다: 로그인·rateLimit·본문을 보지 않는다.
      expect(took()).toEqual([["originCheck"]]);
    }
    // 진짜 originCheck가 던지는 것. 다른 사이트·출처 없음은 store.ts의 글이고, Origin: null은 주소가 아니라
    // TypeError('Invalid URL')다. route는 셋 다 store.ts의 글로 답한다.
    const realCheck = (headers: Record<string, string>) => {
      try {
        realStore.originCheck(new Request("http://local/", { headers }));
      } catch (error) {
        return error instanceof Error
          ? `${error.name}: ${error.message}`
          : String(error);
      }
      return "passed";
    };
    expect(origins.map(realCheck)).toEqual([
      `Error: ${badOrigin}`,
      `Error: ${badOrigin}`,
      "TypeError: Invalid URL",
    ]);
    expect(realCheck(sameSite)).toBe("passed");
    expect(await jobFiles()).toEqual([]);
    expect(await get()).toEqual(found(null));
    expect(errors.calls).toEqual([]);
  });

  test("the demo account gets 403 on POST and nothing is written", async () => {
    demo();
    expect(await post({ url: "https://github.com/synthetic-user" })).toEqual(
      refused(403, demoRefused),
    );
    // rateLimit·본문 앞에서 막아 데이터 폴더에 아무것도 생기지 않는다.
    expect(took()).toEqual([
      ["originCheck"],
      ["user"],
      ["isGuest", "demo-user"],
    ]);
    expect(await readdir(dataDir)).toEqual([]);
    // 같은 id라도 데모 이메일이 아닌 회원은 요청할 수 있다(데모는 이메일로 가른다).
    member("demo-user");
    expect(await queued()).toMatchObject({ subjectId: "demo-user" });
    expect(errors.calls).toEqual([]);
  });

  test("GET for the demo account gives nulls without reading any file", async () => {
    const planted = await finished("demo-user");
    demo();
    expect(await get()).toEqual(found(null));
    // 같은 id의 보통 회원에게는 두 파일이 보인다(route가 데모 계정으로 읽었다면 받았을 값이다).
    member("demo-user");
    expect(await get()).toEqual(found(planted.job, planted.profile));
    // 두 파일을 모두 읽을 수 없게 한다: 요청 파일은 권한 없음(EACCES), 결과 자리는 폴더(EISDIR).
    // 어느 하나라도 읽으면 500이므로, 데모 GET이 200이면 아무 파일도 읽지 않은 것이다.
    await chmod(jobPath(planted.job.id), 0o000);
    await rm(profilePath("demo-user"));
    await mkdir(profilePath("demo-user"));
    demo();
    expect(await get()).toEqual(found(null));
    member("demo-user");
    expect(await get()).toEqual(refused(500, lookupFailed));
    expect(errors.calls).toEqual([
      ["LV analysis lookup failed", { error: "Error" }],
    ]);
  });

  test("the rate limit gives 429 with the store's message before the body is read", async () => {
    // route는 rateLimit이 던진 글을 store.ts의 한도 글과 맞춰 429로 바꾼다. 그 글은 진짜 store.ts에서 잰다.
    const limited = storeLimitMessage();
    member("member-a");
    double.limitError = new Error(limited);
    expect(await post({ url: "https://github.com/synthetic-user" })).toEqual(
      refused(429, limited),
    );
    // 키는 회원마다(lv-stat:<id>), 최대 6이다. 본문을 읽지 않고 요청 파일도 만들지 않는다.
    expect(took()).toEqual(memberCalls("member-a").slice(0, 4));
    expect(await jobFiles()).toEqual([]);
    expect(errors.calls).toEqual([]);
  });

  test("an address that is not a GitHub account gets 400 with an example", async () => {
    member("member-a");
    const bodies: unknown[] = [
      { url: "https://gitlab.com/synthetic-user" },
      { url: "github.com/synthetic-user" },
      { url: "https://github.com/synthetic user" },
      { url: "https://github.com/synthetic-user/repo/tree/main" },
      { url: "https://github.com/synthetic-user/repo" },
      { url: "\thttps://github.com/synthetic-user\n" },
      { url: " \t\n " },
      {},
      { url: 42 },
      { url: ["https://github.com/synthetic-user"] },
      "null",
      // JSON이 아닌 본문, 빈 본문
      "https://github.com/synthetic-user",
      "",
    ];
    for (const body of bodies) {
      expect(await post(body), JSON.stringify(body)).toEqual(
        refused(400, urlHelp),
      );
      expect(took(), JSON.stringify(body)).toEqual(memberCalls("member-a"));
    }
    expect(await jobFiles()).toEqual([]);
    expect(await get()).toEqual(found(null));
    expect(errors.calls).toEqual([]);
  });

  test("a member's POST is 202 with the canonical account address, and GET returns the same job", async () => {
    member("member-a");
    const start = Date.now();
    const created = await post({
      url: " https://www.github.com/Synthetic-User/?tab=repositories ",
    });
    expect(created).toEqual({
      status: 202,
      cacheControl: "private, no-store",
      body: {
        job: {
          id: expect.stringMatching(uuidV4),
          namespace,
          subjectId: "member-a",
          login: "Synthetic-User",
          input: "https://github.com/Synthetic-User",
          status: "queued",
          createdAt: expect.any(String),
        },
      },
    });
    const job = created.body.job as LvJob;
    expect(Date.parse(job.createdAt)).toBeGreaterThanOrEqual(start);
    expect(Date.parse(job.createdAt)).toBeLessThanOrEqual(Date.now());
    expect(took()).toEqual(memberCalls("member-a"));
    // 요청 파일은 그 job 하나이고, 파일에 저장된 주소도 앞뒤 공백을 뺀 것이다.
    expect(await jobFiles()).toEqual([`${job.id}.json`]);
    expect(JSON.parse(await readFile(jobPath(job.id), "utf8"))).toEqual(job);
    expect(await get()).toEqual(found(job));
    expect(took()).toEqual([["user"], ["isGuest", "member-a"]]);
    // 작업자가 결과 파일을 쓰면 GET이 그 결과도 준다.
    const result = resultOf("member-a", job.id);
    await writeJson(profilePath("member-a"), result);
    expect(await get()).toEqual(found(job, result));
    expect(errors.calls).toEqual([]);
  });

  test("the member's submission receipt survives real worker progress and completion", async () => {
    member("member-a");
    const receipt = "00000000-0000-4000-8000-000000000023";
    const created = await post(
      { url: "https://github.com/synthetic-user" },
      { ...sameSite, "x-analysis-request-id": receipt },
    );
    expect(created.status).toBe(202);
    const job = created.body.job as LvJob;
    expect(job.clientRequestId).toBe(receipt);
    expect(job.id).not.toBe(receipt);
    const python =
      process.env.LV_REVIEW_TEST_PYTHON ||
      (process.platform === "darwin"
        ? "/opt/homebrew/bin/python3.12"
        : "python3");
    execFileSync(
      python,
      [
        "-c",
        `
import json, sys
from pathlib import Path
import worker
dirs = worker.Dirs(sys.argv[1])
name, job = worker.next_job(dirs)
def analyze(request, root, deadline, progress):
    progress("색인", 1, 1)
    running = json.loads((Path(dirs.jobs) / name).read_text())
    assert (running["status"], running["clientRequestId"]) == ("running", sys.argv[2])
    return json.load(sys.stdin)
worker.process(dirs, name, job, 1, analyze_fn=analyze)
`,
        path.join(dataDir, "lv-stat"),
        receipt,
      ],
      {
        cwd: path.resolve("../lv-stat/service"),
        env: {
          PATH: process.env.PATH,
          NODE_ENV: "test",
          PYTHONDONTWRITEBYTECODE: "1",
        },
        input: JSON.stringify(resultOf("member-a", job.id)),
        timeout: 30000,
      },
    );
    expect((await get()).body.job).toMatchObject({
      id: job.id,
      status: "done",
      clientRequestId: receipt,
    });
    member("member-b");
    expect(await get()).toEqual(found(null));
  });

  test("GET separates the v2 member summary from admin diagnostics and stays public if role lookup fails", async () => {
    member("member-a");
    const raw = v2Profile("member-a", (p) => {
      p.phase2 = "running";
      p.repos.notes = ["합성 진단"];
      p.categories.B.variables = { synthetic: { value: null, unknown: true } };
    });
    const stored = {
      ...raw,
      categories: { ...raw.categories, EXTRA: { name: "합성 진단", lv: 0 } },
    };
    await writeJson(profilePath("member-a"), stored);
    expect(await withRoleStore("member-b", get)).toEqual(found(null, raw));
    expect(await withRoleStore("member-a", get)).toEqual({
      status: 200,
      cacheControl: "private, no-store",
      body: { job: null, profile: stored },
    });
    expect(await withRoleStore(new Error("합성 비공개 진단"), get)).toEqual(
      found(null, raw),
    );
    expect(errors.calls).toEqual([
      ["LV role lookup failed", { error: "Error" }],
    ]);
  });

  test("GET reads the job before the profile, so a done job comes back with that job's profile", async () => {
    // 작업자는 프로필을 다 쓴 뒤에 요청을 done으로 바꾼다(CONTRACT '쓰는 차례'). 읽는 쪽은 요청을 먼저, 프로필을 나중에 읽어야
    // done인 요청과 그 요청의 프로필이 같이 온다. 요청 파일 자리를 FIFO로 두어 route가 요청을 읽는 사이에 작업자처럼
    // 새 프로필을 쓰고 요청을 done으로 넘긴다(두 파일을 함께 읽으면 옛 프로필이 온다).
    member("member-a");
    await writeJson(
      profilePath("member-a"),
      resultOf("member-a", "11111111-1111-4111-8111-111111111111"),
    );
    const job: LvJob = {
      id: "6f1c2a3b-4d5e-4f60-8a7b-9c0d1e2f3a4b",
      namespace,
      subjectId: "member-a",
      login: "synthetic-user",
      input: "https://github.com/synthetic-user",
      status: "done",
      createdAt: "2026-11-28T00:00:00.000Z",
      stage: "끝",
      progress: null,
      startedAt: "2026-11-28T00:00:01.000Z",
      finishedAt: "2026-11-28T00:01:00.000Z",
      profileKey: contractKey(namespace, "member-a"),
    };
    await mkdir(jobsDir(), { recursive: true });
    execFileSync("mkfifo", [jobPath(job.id)]);
    const answered = get(); // route가 요청 파일(FIFO)을 읽으며 기다린다
    await new Promise((resolve) => setTimeout(resolve, 200));
    const fresh = resultOf("member-a", job.id);
    await writeJson(profilePath("member-a"), fresh); // 작업자: 프로필 먼저
    await writeFile(jobPath(job.id), JSON.stringify(job)); // 그다음 요청 done
    expect(await answered).toEqual(found(job, fresh));
    expect(errors.calls).toEqual([]);
  });

  test("a second POST while the first is queued is 409", async () => {
    member("member-a");
    const first = await queued();
    expect(await post({ url: "https://github.com/synthetic-other" })).toEqual(
      refused(409, busy),
    );
    expect(await jobFiles()).toEqual([`${first.id}.json`]);
    expect(await get()).toEqual(found(first));
    expect(errors.calls).toEqual([]);
  });

  test("an explicit queued edit changes only the owner's current request", async () => {
    member("member-a");
    const first = await queued();
    const update = {
      replaceQueuedId: first.id,
      url: "https://github.com/corrected-user",
    };
    member("member-b");
    expect((await post(update)).status).toBe(409);
    member("member-a");
    expect((await post(update)).status).toBe(202);
    expect(await jobFiles()).toEqual([`${first.id}.json`]);
    expect(await get()).toEqual(found({
      ...first,
      login: "corrected-user",
      input: update.url,
    }));
  });

  test("a POST at the queue cap of 20 is 503", async () => {
    for (let i = 1; i <= 20; i++) {
      member(`member-${i}`);
      await queued();
    }
    member("member-21");
    expect(await post({ url: "https://github.com/synthetic-user" })).toEqual(
      refused(503, full),
    );
    expect(await jobFiles()).toHaveLength(20);
    expect(await get()).toEqual(found(null));
    expect(errors.calls).toEqual([]);
  });

  test("GET by another member shows none of the first member's job or profile", async () => {
    member("member-a");
    const jobA = await queued();
    const resultA = resultOf("member-a", jobA.id);
    await writeJson(profilePath("member-a"), resultA);
    member("member-b");
    expect(await get()).toEqual(found(null));
    // B의 요청은 A의 진행 중 요청에 막히지 않고 B 것으로 만들어진다.
    const jobB = await queued("https://github.com/synthetic-other");
    expect(jobB).toMatchObject({
      subjectId: "member-b",
      login: "synthetic-other",
    });
    expect(await get()).toEqual(found(jobB));
    member("member-a");
    expect(await get()).toEqual(found(jobA, resultA));
    expect(errors.calls).toEqual([]);
  });

  test("an unexpected error is 500 and the log has the error name only", async () => {
    member("member-a");
    const input = "https://github.com/Synthetic-Login";
    // 요청 폴더에 읽을 수 없는 요청 파일(EACCES)이 있다. 이 오류의 글(message)에는 그 파일 경로가 있다.
    const planted = await finished("member-z");
    await chmod(jobPath(planted.job.id), 0o000);
    expect(await post({ url: input })).toEqual(refused(500, requestFailed));
    expect(await get()).toEqual(refused(500, lookupFailed));
    // rateLimit이 한도가 아닌 것(DB 등)으로 실패하면 429가 아니라 500이다. Error가 아닌 것을 던져도 같다.
    const database = path.join(dataDir, "career.sqlite");
    double.limitError = new Error(`unable to open database file ${database}`);
    expect(await post({ url: input })).toEqual(refused(500, requestFailed));
    double.limitError = "synthetic failure";
    expect(await post({ url: input })).toEqual(refused(500, requestFailed));
    // 기록은 오류 이름만 남긴다: 경로·파일 이름·오류 코드·넣은 주소·아이디·회원 id가 없다.
    expect(errors.calls).toEqual([
      ["LV analysis request failed", { error: "Error" }],
      ["LV analysis lookup failed", { error: "Error" }],
      ["LV analysis request failed", { error: "Error" }],
      ["LV analysis request failed", { error: "UnknownError" }],
    ]);
    const logged = JSON.stringify(errors.calls);
    for (const leak of [
      dataDir,
      planted.job.id,
      "EACCES",
      "career.sqlite",
      "synthetic failure",
      input,
      "Synthetic-Login",
      "member-a",
    ])
      expect(logged, leak).not.toContain(leak);
    expect(await jobFiles()).toEqual([`${planted.job.id}.json`]);
  });
});
