import { expect, test } from "@playwright/test";
import fs from "node:fs/promises";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { syncBuiltinESMExports } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { mock } from "node:test";
import type { LvAnyProfile, LvCategoryCode } from "@/types/lv-stat";
import {
  loadContractModule,
  answer,
  fakeRouteSession,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import { v1Profile, v2Profile, writeProfile } from "./fixtures/lv-stat-v2";

const deregister = registerServerOnlyHook();
test.afterAll(deregister);
const marker = "fixture-private-diagnostic";
const cell = (value: number | null, stage: number | null, unknown = false) => ({
  value,
  stage,
  unknown,
});
const repo = "synthetic-owner/sample";
function profile() {
  const p = v2Profile();
  Object.assign(p.categories.L, {
    lv: 3.3,
    name: marker,
    best: marker,
    languages: {
      Python: 3.3,
      "C#": 1,
      "C++": 0,
      Elixir: 1,
      [marker]: 5,
      Dockerfile: 5,
    },
    variables: {
      "prog.commits:Python": cell(120, 3),
      "prog.lines:Python": cell(8000, 4),
      "prog.period:Python": cell(90, 3),
      "prog.commits:C#": cell(1, 1),
      "prog.commits:C++": cell(0, 0),
      "prog.commits:Elixir": cell(1, 1),
      ["prog.lines:" + marker]: cell(1000, 3),
    },
  });
  Object.assign(p.categories.O, {
    lv: 1.5,
    variables: { "deploy.repos": cell(1, 1), "deploy.period": cell(7.5, 2) },
  });
  Object.assign(p.categories.E, {
    lv: 2,
    variables: {
      "dataeng.dags": cell(2, 2, true),
      "dataeng.period": cell(null, null, true),
    },
  });
  Object.assign(p.categories.D, {
    lv: 1.7,
    variables: {
      "database.depth": cell(2, 2),
      "database.tables": cell(3, 2),
      "database.period": cell(1, 1),
    },
  });
  Object.assign(p.categories.F, {
    lv: 2,
    variables: {
      api_calls: cell(10, 3),
      data_io: cell(1, 1),
      events: cell(10, 2),
    },
  });
  Object.assign(p.categories.A, {
    lv: 2.3,
    variables: {
      "ai.integrations": cell(1, 1),
      "ai.techniques": cell(6, 4),
      "ai.features": cell(2, 2),
    },
  });
  Object.assign(p.categories.B, {
    lv: 1.4,
    variables: {
      "backend.gate": cell(1, null),
      "backend.login": cell(1.2, null),
      "backend.was": cell(0, null),
      "backend.api": cell(1.4, null),
      "backend.log": cell(2, null),
    },
  });
  p.labels.push(marker);
  p.repos.notes.push(marker);
  return p;
}

function snapshot(p: LvAnyProfile, variables: Record<string, unknown>) {
  return {
    schema: "lv-stat-member-evidence/1",
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    variables,
    privateText: marker,
  };
}
const source = (
  aggregation: string,
  repositories: unknown[] = [{ name: repo, value: 1 }],
) => ({
  aggregation,
  repositories,
  availability: "available",
  privateText: marker,
});
async function category(p: LvAnyProfile, code: LvCategoryCode) {
  const { memberEvidence } = loadContractModule("@/lib/server/lv-evidence");
  return memberEvidence(p).categories.find((c) => c.code === code)!;
}
test("기존 2판의 일곱 실제 LV와 단계, 언어와 소수 한 자리 평균", async () => {
  const { memberEvidence } = loadContractModule("@/lib/server/lv-evidence");
  const e = memberEvidence(profile());
  expect(JSON.stringify(e)).not.toContain(marker);
  expect(e.categories.map((c) => c.code)).toEqual([
    "L",
    "O",
    "B",
    "E",
    "D",
    "F",
    "A",
  ]);
  const [l, o, b, de, d, f, a] = e.categories;
  expect(l).toMatchObject({
    name: "프로그래밍 언어 활용",
    lv: 3.3,
    bestLanguage: "Python",
  });
  expect(l.languages!.map((x) => x.name).sort()).toEqual([
    "C#",
    "C++",
    "Elixir",
    "Python",
  ]);
  expect(l.languages!.find((x) => x.name === "C++")!.items[0]).toMatchObject({
    value: 0,
    level: 0,
    included: true,
  });
  expect(l.items.map((x) => [x.value, x.level])).toEqual([
    [120, 3],
    [8000, 4],
    [90, 3],
  ]);
  for (const [cat, levels] of [
    [l, [3, 4, 3]],
    [o, [1, 2]],
    [de, [2]],
    [d, [2, 2, 1]],
    [f, [3, 1, 2]],
    [a, [1, 4, 2]],
  ] as const) {
    expect(cat.items.filter((x) => x.included).map((x) => x.level)).toEqual(
      levels,
    );
    expect(cat.summary).toContain("평균");
    expect(cat.summary).toContain(String(cat.lv));
  }
  expect(b.items.filter((x) => x.included).map((x) => x.value)).toEqual([
    1.2, 0, 1.4, 2, 2, 1.5,
  ]);
  expect(b.summary).toContain("1.4"); // 8.1 / 6 → 1.35 → 1.4
  expect(b.summary).toContain("평균");
  expect(de.status).toBe("partial");
  expect(a.items[1].explanation).toMatch(/LLM.*ML/);
  expect(a.items[1].thresholds).toBeUndefined();
});

test("백엔드 게이트 확정 0과 미확정에서는 다른 성분을 평균에 넣지 않는다", async () => {
  for (const [gate, lv] of [
    [cell(0, null), 0],
    [cell(null, null, true), null],
  ] as const) {
    const p = profile();
    Object.assign(p.categories.B, {
      lv,
      variables: { "backend.gate": gate, "backend.api": cell(5, null) },
    });
    const b = await category(p, "B");
    expect(b.lv).toBe(lv);
    expect(
      b.items.filter((i) => i.id !== "backend.gate").every((i) => !i.included),
    ).toBeTruthy();
    expect(b.summary).not.toContain("평균");
    expect(b.items.find((i) => i.id === "backend.gate")?.value).toBe(
      gate.value,
    );
  }
});

test("저장한 B안 점수, 상한과 본인 득점 기록, 검증된 하위 항목 출처만 제공", async () => {
  const p = profile();
  const score = {
    earned: 2,
    max: 8,
    cap: null,
    ownPointsZero: false,
    checks: [
      {
        id: "SEC4",
        points: 2,
        repositories: [{ name: repo }, { name: "../private" }],
      },
      { id: "API3", points: 1, repositories: [] },
      { id: marker, points: 1, repositories: [] },
    ],
  };
  p.memberEvidence = snapshot(p, {
    "backend.login": { ...source("score"), score }, // 2/8 * 5 = 1.25 → Python round = 1.2
    "backend.was": {
      ...source("score"),
      score: { earned: 1, max: 3, cap: 2, ownPointsZero: true, checks: [] },
    },
    "backend.log": {
      ...source("score"),
      score: { earned: 4, max: 5, cap: 2, ownPointsZero: null, checks: [] },
    },
  });
  const b = await category(p, "B");
  const login = b.items.find((i) => i.id === "backend.login")!;
  expect(login).toMatchObject({ value: 1.2, sources: [] });
  expect(login.checks).toEqual([
    {
      label: expect.stringContaining("본인 확인"),
      points: 2,
      repositories: [{ name: repo, href: "https://github.com/" + repo }],
    },
  ]);
  expect(JSON.stringify(login.details)).toContain("8");
  const was = b.items.find((i) => i.id === "backend.was")!;
  expect(JSON.stringify(was.details)).toContain("본인");
  expect(JSON.stringify(was.details)).toContain("상한");
  expect(
    JSON.stringify(b.items.find((i) => i.id === "backend.log")!.details),
  ).not.toContain("본인");
  expect(JSON.stringify(b)).not.toContain(marker);
});

test("스냅샷 결속과 안전한 링크, 일부 내역 및 AI 기법의 양쪽 단계를 확인", async () => {
  const p = profile();
  const names = [
    { name: repo, value: 80 },
    { name: "../outside", value: 1 },
    { name: "synthetic-owner/r?token=x", value: 1 },
    { name: "synthetic-owner/..", value: 1 },
    { name: "synthetic-owner/bad", value: -10 },
  ];
  p.memberEvidence = snapshot(p, {
    "prog.commits:Python": source("sum", names),
    "ai.techniques": { ...source("union"), parts: { llm: 2, ml: 4 } },
  });
  const l = await category(p, "L");
  expect(l.items[0].sources).toEqual([
    {
      name: repo,
      value: 80,
      unit: l.items[0].unit,
      href: "https://github.com/" + repo,
    },
  ]);
  expect(l.items[0].sourceNote).toContain("일부");
  expect(l.items[0].value).toBe(120);
  const techniques = (await category(p, "A")).items[1];
  expect(techniques.details).toEqual(
    expect.arrayContaining([
      expect.objectContaining({
        label: expect.stringContaining("LLM"),
        value: expect.stringContaining("2"),
      }),
      expect.objectContaining({
        label: expect.stringContaining("ML"),
        value: expect.stringContaining("4"),
      }),
    ]),
  );
  const valid = p.memberEvidence as ReturnType<typeof snapshot>;
  for (const patch of [
    { jobId: "different" },
    { analyzedAt: "2029-01-01T00:00:00Z" },
    { schema: "bad" },
    { variables: { "prog.commits:Python": source("gate") } },
  ]) {
    p.memberEvidence = { ...valid, ...patch };
    expect((await category(p, "L")).items[0].sources).toEqual([]);
  }
  p.analyzedAt = "2026-02-31T00:00:00Z";
  p.memberEvidence = { ...valid, analyzedAt: p.analyzedAt };
  expect((await category(p, "L")).items[0].sources).toEqual([]);
});

test("출처 상한을 넘겨도 측정 합계는 그대로이고 일부라는 사실을 표시", async () => {
  const p = profile();
  p.memberEvidence = snapshot(p, {
    "prog.commits:Python": source(
      "sum",
      Array.from({ length: 1000 }, (_, i) => ({
        name: "synthetic-owner/r" + i,
        value: 1,
      })),
    ),
  });
  const item = (await category(p, "L")).items[0];
  expect(item.sources.length).toBeGreaterThan(0);
  expect(item.sources.length).toBeLessThan(1000);
  expect(item.value).toBe(120);
  expect(item.sourceNote).toContain("일부");
});

test("손상되거나 미보관된 변수로 LV·평균을 만들지 않고 0과 null을 구별", async () => {
  const legacy = await category(v1Profile(), "L");
  expect(legacy).toMatchObject({ lv: 3.5, status: "unavailable", items: [] });
  const p = profile();
  p.categories.F.variables = {
    api_calls: cell(-1, 0),
    data_io: cell(NaN, 1),
    events: cell(30, 99),
  };
  const f = await category(p, "F");
  expect(f).toMatchObject({ lv: 2, status: "unavailable" });
  expect(f.items.some((x) => x.included)).toBeFalsy();
  p.categories.E.variables = {
    "dataeng.dags": cell(2, 5),
    "dataeng.period": cell(1, 1),
  };
  p.categories.E.lv = 4.7;
  const de = await category(p, "E");
  expect(de.lv).toBe(4.7);
  expect(de.summary).not.toContain("평균");
  expect(de.items.find((i) => i.id === "dataeng.dags")?.included).toBeFalsy();
  p.categories.O.lv = 5;
  expect((await category(p, "O")).summary).not.toContain("평균");
  p.categories.D.variables = {};
  expect(await category(p, "D")).toMatchObject({
    lv: 1.7,
    status: "unavailable",
    items: [],
  });
});

test.describe("본인 전용 route", () => {
  const session = fakeRouteSession("/app/api/lv-stat/evidence/route.ts");
  let dir: string;
  const envKeys = [
    "CAREER_LV_STAT",
    "CAREER_PROFILE_NAMESPACE",
    "CAREER_DATA_DIR",
  ] as const;
  let previous: (string | undefined)[];
  test.beforeAll(() => session.install());
  test.afterAll(() => session.teardown());
  test.beforeEach(async () => {
    previous = envKeys.map((k) => process.env[k]);
    session.reset();
    dir = await mkdtemp(path.join(tmpdir(), "lv-evidence-"));
    Object.assign(process.env, {
      CAREER_LV_STAT: "on",
      CAREER_PROFILE_NAMESPACE: "staging",
      CAREER_DATA_DIR: dir,
    });
  });
  test.afterEach(async () => {
    envKeys.forEach((k, i) => {
      if (previous[i] === undefined) delete process.env[k];
      else process.env[k] = previous[i];
    });
    await rm(dir, { recursive: true, force: true });
  });
  async function get() {
    const { GET } = loadContractModule("@/app/api/lv-stat/evidence/route");
    const response = await answer(
      await (GET as (req: Request) => Promise<Response>)(
        new Request(
          "http://localhost/api/lv-stat/evidence?subject=other&job=foreign",
        ),
      ),
    );
    expect(response.cacheControl).toContain("no-store");
    return response;
  }
  test("off·익명·guest·공유 데모는 프로필을 열지 않는다", async () => {
    process.env.CAREER_LV_STAT = "off";
    expect((await get()).status).toBe(404);
    expect(session.calls).toEqual([]);
    process.env.CAREER_LV_STAT = "on";
    expect((await get()).status).toBe(401);
    session.guest("guest");
    expect((await get()).status).toBe(401);
    const { demoAccount } = loadContractModule("@/lib/server/demo-account");
    session.as({ id: "shared", name: "합성 데모", email: demoAccount.email });
    await writeFile(path.join(dir, "lv-stat"), ""); // 접근하면 ENOTDIR
    expect(await get()).toMatchObject({
      status: 200,
      body: { evidence: null },
    });
  });
  test("본인 경로만 읽고 관리자에게도 같은 공개 결과를 주며 새 실패가 옛 결과를 가리지 않는다", async () => {
    const p = profile();
    await writeProfile(dir, p);
    const other = v2Profile("other");
    other.repos.analyzed = 734;
    await writeProfile(dir, other);
    session.member(p.subjectId);
    const jobDir = path.join(dir, "lv-stat/jobs");
    await mkdir(jobDir, { recursive: true });
    await writeFile(
      path.join(jobDir, p.jobId + ".json"),
      JSON.stringify({
        id: p.jobId,
        subjectId: p.subjectId,
        namespace: p.namespace,
        login: "other",
        input: marker,
        status: "failed",
        createdAt: "2030-01-01T01:00:00Z",
      }),
    );
    const member = await get();
    expect(member.status).toBe(200);
    expect(member.body.evidence.repositoriesAnalyzed).toBe(2);
    expect(JSON.stringify(member.body)).not.toContain(marker);
    const shared = globalThis as { careerLevelPool?: unknown };
    const previousPool = shared.careerLevelPool;
    const previousUrl = process.env.CAREER_PROFILE_DATABASE_URL;
    process.env.CAREER_PROFILE_DATABASE_URL = "synthetic-role-fixture";
    shared.careerLevelPool = {
      query: async (_sql: string, [ns, subject]: string[]) => ({
        rows: [
          {
            app_role:
              ns === p.namespace && subject === p.subjectId
                ? "ADMIN"
                : "MEMBER",
          },
        ],
      }),
    };
    try {
      const { memberRole } = loadContractModule("@/lib/server/notices");
      expect(await memberRole(p.subjectId)).toBe("ADMIN");
      expect(await get()).toEqual(member);
    } finally {
      if (previousPool === undefined) delete shared.careerLevelPool;
      else shared.careerLevelPool = previousPool;
      if (previousUrl === undefined)
        delete process.env.CAREER_PROFILE_DATABASE_URL;
      else process.env.CAREER_PROFILE_DATABASE_URL = previousUrl;
    }
  });
  test("완료 작업의 프로필 조회 실패와 분석이 없는 회원을 구별", async () => {
    const p = profile();
    session.member(p.subjectId);
    expect(await get()).toMatchObject({
      status: 200,
      body: { evidence: null },
    });
    const jobDir = path.join(dir, "lv-stat/jobs");
    await mkdir(jobDir, { recursive: true });
    await writeFile(
      path.join(jobDir, p.jobId + ".json"),
      JSON.stringify({
        id: p.jobId,
        subjectId: p.subjectId,
        namespace: p.namespace,
        login: "member",
        input: "",
        status: "done",
        createdAt: p.analyzedAt,
      }),
    );
    expect((await get()).status).toBe(500);
    // 첫 조회에는 없던 프로필이 작업 장부를 읽는 동안 게시될 수 있다.
    const list = fs.readdir;
    const publish = mock.method(fs, "readdir", async (...args: unknown[]) => {
      if (args[0] === jobDir) await writeProfile(dir, p);
      return Reflect.apply(list, fs, args);
    });
    syncBuiltinESMExports();
    try {
      expect(await get()).toMatchObject({
        status: 200,
        body: { evidence: { analyzedAt: p.analyzedAt } },
      });
    } finally {
      publish.mock.restore();
      syncBuiltinESMExports();
    }
  });
  test("정상 프로필이 있으면 작업 장부를 열지 않는다", async () => {
    const p = profile();
    session.member(p.subjectId);
    await writeProfile(dir, p);
    await writeFile(path.join(dir, "lv-stat/jobs"), ""); // 목록을 열면 ENOTDIR
    expect(await get()).toMatchObject({
      status: 200,
      body: { evidence: { analyzedAt: p.analyzedAt } },
    });
  });
});
test("AI 총개수로 불가능한 단계와 백엔드 항목별 만점을 넘는 득점을 받아들이지 않는다", async () => {
  const p = profile();
  p.categories.A.variables = { "ai.techniques": cell(1, 5) };
  expect((await category(p, "A")).items.some((i) => i.included)).toBe(false);
  const row = {
    ...source("score"),
    score: {
      earned: 2,
      max: 8,
      cap: null,
      ownPointsZero: false,
      checks: [{ id: "SEC1", points: 2, repositories: [{ name: repo }] }],
    },
  };
  p.memberEvidence = snapshot(p, { "backend.login": row });
  expect(
    (await category(p, "B")).items.find((i) => i.id === "backend.login")!
      .checks,
  ).toEqual([]);
  row.score.checks = [
    { id: "SEC4", points: 2, repositories: [{ name: repo }] },
    { id: "SEC1", points: 1, repositories: [{ name: repo }] },
  ];
  expect(
    (await category(p, "B")).items.find((i) => i.id === "backend.login")!
      .checks,
  ).toEqual([]);
});

test("옛 추출기의 본인 점수 플래그가 없고 성분이 0이어도 기록된 득점은 제공한다", async () => {
  const p = profile();
  p.memberEvidence = snapshot(p, {
    "backend.was": {
      ...source("score"),
      score: { earned: 1, max: 5, cap: null, ownPointsZero: null, checks: [] },
    },
  });
  const details = (await category(p, "B")).items.find(
    (i) => i.id === "backend.was",
  )!.details;
  expect(JSON.stringify(details)).toContain("1점 / 5점");
  expect(JSON.stringify(details)).not.toContain("본인");
});

test("언어 allowlist가 서비스의 Linguist 분류표와 확장자 예외·그룹·SQL 규칙에 맞는다", async () => {
  const [linguist, lib, prog] = await Promise.all(
    ["data/linguist/languages.yml", "s2lib.py", "cat_prog_deploy.py"].map((f) =>
      readFile(path.join(process.cwd(), "../lv-stat/service/s2", f), "utf8"),
    ),
  );
  const exts = new Map<string, [string, string]>(),
    files = new Map<string, [string, string]>();
  for (const block of linguist
    .replaceAll("\r\n", "\n")
    .split(/^(?=\S[^#\n]*:\s*$)/m)) {
    const name = block.match(/^(\S[^\n]*):$/m)?.[1]?.replace(/^"|"$/g, "");
    if (!name) continue;
    const type = block.match(/^  type: (.+)$/m)?.[1] ?? "";
    const group =
      block.match(/^  group: (.+)$/m)?.[1]?.replace(/^"|"$/g, "") ?? name;
    for (const [field, target] of [
      ["extensions", exts],
      ["filenames", files],
    ] as const) {
      const lines =
        block.match(
          new RegExp("^  " + field + ":\\n((?:  - [^\\n]+\\n?)+)", "m"),
        )?.[1] ?? "";
      for (const [, entry] of lines.matchAll(/^  - (.+)$/gm)) {
        const key = entry.replace(/^"|"$/g, "");
        const id = field === "extensions" ? key.toLowerCase() : key;
        if (!target.has(id)) target.set(id, [group, type]);
      }
    }
  }
  const fix = lib.slice(
    lib.indexOf("    fix = {"),
    lib.indexOf("    by_ext.update(fix)"),
  );
  for (const [, key, name, kind] of fix.matchAll(
    /'(\.[^']+)': \('([^']+)', '([^']+)'\)/g,
  ))
    exts.set(key, [name, kind]);
  files.delete("Jenkinsfile");
  exts.delete(".mf");
  exts.delete(".pro");
  const quoted = (s: string) => [...s.matchAll(/'([^']+)'/g)].map((m) => m[1]);
  const blocked = new Set(
    quoted(lib.match(/NOT_A_LANGUAGE = \{([^}]+)\}/)![1]),
  );
  blocked.delete("Groovy");
  const sql = quoted(prog.match(/SQL_FAMILY = \{([^}]+)\}/)![1]);
  const expected = new Set(["SQL"]);
  for (const [name, kind] of [...exts.values(), ...files.values()])
    if (kind === "programming" && !blocked.has(name))
      expected.add(sql.includes(name) ? "SQL" : name);
  const bundled = JSON.parse(
    await readFile(
      path.join(process.cwd(), "lib/lv-stat/evidence-languages.json"),
      "utf8",
    ),
  );
  expect(bundled).toEqual([...expected].sort());
});
test("저장소별 값이 측정 전체나 개별 단위를 넘으면 해당 출처를 숨긴다", async () => {
  const p = profile();
  p.memberEvidence = snapshot(p, {
    "deploy.repos": source("sum", [{ name: repo, value: 2 }]),
    "backend.gate": source("gate", [{ name: repo, value: 2 }]),
    "prog.commits:Python": source("sum", [
      { name: repo, value: 60 },
      { name: "synthetic-owner/r2", value: 70 },
    ]),
  });
  expect((await category(p, "O")).items[0].sources).toEqual([]);
  expect((await category(p, "B")).items[0].sources).toEqual([]);
  expect((await category(p, "L")).items[0].sources).toEqual([]);
});

const repoValues = (...values: number[]) =>
  values.map((value, i) => ({ name: "synthetic-owner/dataset-" + i, value }));

test("활동 기간은 완전한 목록에서 실제 활동 저장소가 한 곳 이하면 그 일수와 같다", async () => {
  for (const [days, total, availability, note] of [
    [[], 90, "available", "보관되지"],
    [[1], 90, "available", "보관되지"],
    [[0, 1], 90, "available", "보관되지"],
    [[0, 1], 1, "available", "저장소별 활동 기간"],
    [[1, 1], 31, "available", "저장소별 활동 기간"],
    [[1], 90, "partial", "일부"],
    [[], 0, "available", "저장소별 활동 기간"],
  ] as const) {
    const p = profile();
    const id = "prog.period:Python";
    Object.assign(p.categories.L.variables!, {
      [id]: cell(total, total >= 30 ? 3 : total),
    });
    p.memberEvidence = snapshot(p, {
      [id]: { ...source("period", repoValues(...days)), availability },
    });
    const language = await category(p, "L");
    const row = language.items.find((i) => i.id === id)!;
    expect(language.lv).toBe(3.3);
    expect(row.value).toBe(total);
    expect(row.sourceNote, JSON.stringify(days)).toContain(note);
    expect(row.sources.map((s) => s.value)).toEqual(
      note === "보관되지" ? [] : days,
    );
  }
});

test("활동 기간 안내는 30일 초과 간격에서 구간을 나누고 양 끝을 센다고 설명한다", async () => {
  const p = profile();
  for (const [code, id] of [
    ["L", "prog.period:Python"],
    ["D", "database.period"],
    ["E", "dataeng.period"],
  ] as const) {
    const row = (await category(p, code)).items.find((i) => i.id === id)!;
    expect(row.explanation).toMatch(/30일.*넘/);
    expect(row.explanation).toMatch(/첫날.*마지막 날/);
  }
});

test("완전한 저장소 평균·최댓값·합집합 범위가 모순이면 측정값만 보관한다", async () => {
  const p = profile();
  for (const [code, id, aggregation, rows, total] of [
    ["O", "deploy.period", "average", [100], 7.5],
    ["D", "database.depth", "maximum", [1], 2],
    ["F", "api_calls", "union", [3, 4], 10],
    ["F", "api_calls", "union", [11, 3], 10],
  ] as const) {
    p.memberEvidence = snapshot(p, {
      [id]: source(aggregation, repoValues(...rows)),
    });
    const row = (await category(p, code)).items.find((i) => i.id === id)!;
    expect(row.value).toBe(total);
    expect(row.sources).toEqual([]);
    expect(row.sourceNote).not.toMatch(/평균|가장 높은|중복|겹치/);
  }
});

test("완전한 배포 기간은 Python 반올림을 쓰고 합집합과 기간은 단순 합을 요구하지 않는다", async () => {
  const p = profile();
  p.categories.O.variables = { "deploy.period": cell(1.2, 1) };
  p.memberEvidence = snapshot(p, {
    "deploy.period": source("average", repoValues(1, 1, 1, 2)), // 1.25 → 1.2
    "database.depth": source("maximum", repoValues(0, 2)),
    api_calls: source("union", repoValues(7, 9)), // 중복 6개, 전체 10개
    "prog.period:Python": source("period", repoValues(2, 5)), // 활동일이 연결되면 전체 기간이 길 수 있다.
  });
  for (const [code, id, length] of [
    ["O", "deploy.period", 4],
    ["D", "database.depth", 2],
    ["F", "api_calls", 2],
    ["L", "prog.period:Python", 2],
  ] as const) {
    expect(
      (await category(p, code)).items.find((i) => i.id === id)!.sources,
    ).toHaveLength(length);
  }
  p.categories.O.variables = { "deploy.period": cell(1.3, 1) };
  expect(
    (await category(p, "O")).items.find((i) => i.id === "deploy.period")!
      .sources,
  ).toEqual([]);
});

test("일부 저장소만 있는 평균·최댓값·합집합은 전체와 표시 대상의 차이를 설명한다", async () => {
  const p = profile();
  for (const [code, id, agg, value] of [
    ["O", "deploy.period", "average", 10],
    ["D", "database.depth", "maximum", 1],
    ["F", "api_calls", "union", 3],
  ] as const) {
    p.memberEvidence = snapshot(p, {
      [id]: { ...source(agg, repoValues(value)), availability: "partial" },
    });
    const row = (await category(p, code)).items.find((i) => i.id === id)!;
    expect(row.sources.map((s) => s.value)).toEqual([value]);
    expect(row.sourceNote).toContain("일부");
    expect(row.sourceNote).toContain("전체 분석 대상");
    expect(row.sourceNote).not.toContain("이 기간들의 평균");
  }
});

test("백엔드 성분별 실제 상한만 제공한다", async () => {
  for (const [id, cap, allowed] of [
    ["backend.api", 4.9, false],
    ["backend.was", 1, false],
    ["backend.log", 1, false],
    ["backend.login", 3, false],
    ["backend.login", 1, true],
    ["backend.login", 2, true],
    ["backend.was", 2, true],
    ["backend.api", 2, true],
    ["backend.log", 2, true],
    ["backend.api", null, true],
  ] as const) {
    const p = profile();
    const value = Math.min(2.5, cap ?? 5);
    p.categories.B.variables = {
      "backend.gate": cell(1, null),
      [id]: cell(value, null),
    };
    p.memberEvidence = snapshot(p, {
      [id]: {
        ...source("score"),
        score: { earned: 2, max: 4, cap, ownPointsZero: false, checks: [] },
      },
    });
    const row = (await category(p, "B")).items.find((i) => i.id === id)!;
    expect(row.value).toBe(value);
    expect(row.details.some((d) => d.label === "득점 / 만점")).toBe(allowed);
    expect(row.details.some((d) => d.label === "적용 상한")).toBe(
      allowed && cap !== null,
    );
  }
});

test("개인 근거는 검산된 해당 변수에만 LLM 추출 출처를 덧붙인다", async () => {
  const p = profile();
  p.categories.F.variables = {
    api_calls: cell(1, 1),
    data_io: cell(1, 1),
    events: cell(10, 2),
  };
  const row = source("union", [{ name: "fixture/example", value: 1 }]);
  const vars = { api_calls: row, data_io: row };
  p.memberEvidence = snapshot(p, vars);
  const before = await category(p, "F");
  const api = before.items.find((i) => i.id === "api_calls")!;
  p.memberEvidence = snapshot(p, {
    ...vars,
    api_calls: { ...row, sources: ["llm"] },
  });
  const after = await category(p, "F");
  expect(after.items[0].sourceNote).toContain(api.sourceNote);
  expect(after.items[0].sourceNote).toContain("LLM 추출");
  expect(after).toEqual({
    ...before,
    items: [
      { ...api, sourceNote: after.items[0].sourceNote },
      ...before.items.slice(1),
    ],
  });
  for (const patch of [
    { sources: undefined },
    { sources: ["admin", "llm"] },
    { sources: "llm" },
    { availability: "partial" },
    { availability: "unavailable" },
    { repositories: [{ name: "../bad", value: 1 }] },
    { repositories: [{ name: "fixture/example", value: 2 }] },
  ]) {
    p.memberEvidence = snapshot(p, {
      api_calls: { ...row, sources: ["llm"], ...patch },
    });
    expect((await category(p, "F")).items[0].sourceNote).not.toContain("LLM");
  }
  p.memberEvidence = {
    ...snapshot(p, { api_calls: { ...row, sources: ["llm"] } }),
    jobId: "previous",
  };
  expect((await category(p, "F")).items[0].sourceNote).not.toContain("LLM");
});

test("표시 상한 밖의 저장소까지 검산한 변수에는 일부 내역과 LLM 추출을 함께 표시한다", async () => {
  const p = profile();
  const repositories = Array.from({ length: 41 }, (_, i) => ({
    name: "fixture/repo-" + i,
    value: 1,
  }));
  for (const [last, valid] of [
    [1, true],
    [11, false],
  ] as const) {
    repositories[40].value = last;
    p.memberEvidence = snapshot(p, {
      api_calls: { ...source("union", repositories), sources: ["llm"] },
    });
    const item = (await category(p, "F")).items[0];
    expect(item.sources).toHaveLength(40);
    expect(item.sourceNote).toContain("일부");
    expect(item.sourceNote.includes("LLM 추출")).toBe(valid);
  }
});

test("백엔드 점수의 LLM 추출 출처는 저장한 득점·근거가 검산되면 표시한다", async () => {
  const p = profile();
  const score = {
    earned: 2,
    max: 8,
    cap: null,
    ownPointsZero: false,
    checks: [{ id: "SEC4", points: 2, repositories: [{ name: repo }] }],
  };
  for (const [points, expected] of [
    [2, true],
    [3, false],
  ] as const) {
    p.memberEvidence = snapshot(p, {
      "backend.login": {
        ...source("score", []),
        sources: ["llm"],
        score: {
          ...score,
          checks: [{ ...score.checks[0], points }],
        },
      },
    });
    const item = (await category(p, "B")).items.find(
      (i) => i.id === "backend.login",
    )!;
    expect(item.sourceNote.includes("LLM 추출")).toBe(expected);
  }
});

test("백엔드 점수의 표시 상한 밖 근거도 모델 출처 검산에 포함한다", async () => {
  const p = profile();
  const repositories = Array.from({ length: 41 }, (_, i) => ({
    name: "fixture/repo-" + i,
  }));
  for (const [last, valid] of [
    ["fixture/other", true],
    ["../bad", false],
  ] as const) {
    repositories[40].name = last;
    p.memberEvidence = snapshot(p, {
      "backend.login": {
        ...source("score", []),
        sources: ["llm"],
        score: {
          earned: 2,
          max: 8,
          cap: null,
          ownPointsZero: false,
          checks: [{ id: "SEC4", points: 2, repositories }],
        },
      },
    });
    const item = (await category(p, "B")).items.find(
      (i) => i.id === "backend.login",
    )!;
    expect(item.checks?.[0].repositories).toHaveLength(40);
    expect(item.sourceNote).toContain("일부");
    expect(item.sourceNote.includes("LLM 추출")).toBe(valid);
  }
});

test("AI 기법의 명시된 세부 개수와 단계가 맞을 때만 모델 출처를 표시한다", async () => {
  const p = profile();
  p.categories.A.variables = { "ai.techniques": cell(2, 2) };
  const row = {
    ...source("union", [{ name: "fixture/example", value: 2 }]),
    sources: ["llm"],
  };
  for (const [parts, expected] of [
    [{ llm: 1, ml: 1 }, false], // 총량은 같지만 양쪽 모두 1단계
    [{ llm: 2, ml: 1 }, false], // 한쪽 단계는 맞지만 총량이 다름
    [null, false],
    [{ llm: 2, ml: 0 }, true],
    [undefined, true], // 세부 개수를 저장하지 않은 측정
  ] as const) {
    p.memberEvidence = snapshot(p, {
      "ai.techniques": parts === undefined ? row : { ...row, parts },
    });
    const item = (await category(p, "A")).items.find(
      (i) => i.id === "ai.techniques",
    )!;
    expect(item).toMatchObject({
      value: 2,
      level: 2,
      sources: [{ name: "fixture/example", value: 2 }],
    });
    expect(item.sourceNote.includes("LLM 추출"), JSON.stringify(parts)).toBe(
      expected,
    );
  }
});
