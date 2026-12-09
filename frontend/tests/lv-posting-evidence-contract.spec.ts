import { expect, test } from "@playwright/test";
import { createHash } from "node:crypto";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { mock } from "node:test";
import {
  postingEvidenceTechs,
  postingUsageCategories,
} from "@/lib/lv-stat/posting-evidence-labels";
import type { BackendPostingDetail } from "@/lib/server/backend-jobs";
import type { LvPostingEvidence } from "@/types/lv-posting-evidence";
import {
  loadContractModule,
  answer,
  captureErrors,
  fakeRouteSession,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import {
  line,
  name,
  sub,
  v2Profile,
  writeLines,
  writeProfile,
} from "./fixtures/lv-stat-v2";

const deregister = registerServerOnlyHook();
test.afterAll(deregister);
const marker = "synthetic-private-marker";
const keyOf = (text: string) => createHash("sha256").update(text).digest("hex");
const first = "합성 가";
const rawFirst = first.normalize("NFD").replace(" ", "\u0085");
const hidden = "합성 숨김";
const other = "합성 나";
const duty = "합성 업무";
type Unit = NonNullable<
  BackendPostingDetail["analysis"]
>["recruitUnits"][number];
function unit(
  name: string,
  entries: [Unit["items"][number]["category"], string][],
  job = "백엔드",
): Unit {
  return {
    name,
    job,
    career: "",
    items: entries.map(([category, text], seq) => ({
      category,
      text,
      seq,
      requirements: [],
    })),
  };
}
function detail(id: number): BackendPostingDetail {
  return {
    postingId: id,
    title: "합성",
    companyName: marker,
    site: "fixture",
    sitePostingNo: "0",
    siteJobCategory: null,
    careerCondition: null,
    employmentType: null,
    kind: "글",
    status: "진행",
    deadline: null,
    minYears: null,
    collectedAt: "2030-01-01",
    lastCheckedAt: "2030-01-01",
    analysis: {
      recruitUnits:
        id === 11
          ? [
              unit("합성 단위 갑", [
                ["우대", rawFirst],
                ["업무", duty],
              ]),
              unit("합성 단위 을", [
                ["필수", first],
                ["필수", first],
              ]),
              unit("합성 단위 병", [["필수", hidden]], "그 외"),
            ]
          : [unit("합성 단위 정", [["우대", other]])],
    },
  };
}
test.describe("공고별 회원 근거 API", () => {
  const session = fakeRouteSession(
    "/app/api/lv-stat/posting-evidence/route.ts",
  );
  const envKeys = [
    "CAREER_DATA_DIR",
    "CAREER_LV_STAT",
    "CAREER_PROFILE_NAMESPACE",
    "CAREER_PROFILE_DATABASE_URL",
    "BACKEND_URL",
  ] as const;
  let previous: (string | undefined)[];
  let dir: string;
  let fetchMock: { mock: { restore(): void } };
  let errors: ReturnType<typeof captureErrors>;
  let body: (id: number) => Response;
  let requests: number[];
  test.beforeAll(() => session.install());
  test.afterAll(() => session.teardown());
  test.beforeEach(async () => {
    previous = envKeys.map((k) => process.env[k]);
    dir = await mkdtemp(path.join(tmpdir(), "lv-posting-evidence-"));
    Object.assign(process.env, {
      CAREER_DATA_DIR: dir,
      CAREER_LV_STAT: "on",
      CAREER_PROFILE_NAMESPACE: "staging",
      BACKEND_URL: "http://synthetic.invalid",
    });
    delete process.env.CAREER_PROFILE_DATABASE_URL;
    session.reset();
    requests = [];
    errors = captureErrors();
    body = (id) =>
      [11, 12].includes(id)
        ? Response.json(detail(id))
        : new Response(null, { status: 404 });
    fetchMock = mock.method(globalThis, "fetch", async (url: string) => {
      const match = /^http:\/\/synthetic\.invalid\/api\/postings\/(\d+)$/.exec(
        String(url),
      );
      if (!match) throw new Error(marker);
      const id = Number(match[1]);
      requests.push(id);
      return body(id);
    });
  });
  test.afterEach(async () => {
    errors.restore();
    fetchMock.mock.restore();
    envKeys.forEach((k, i) => {
      if (previous[i] === undefined) delete process.env[k];
      else process.env[k] = previous[i];
    });
    await rm(dir, { recursive: true, force: true });
  });
  async function get(query = "jobId=be:11") {
    const { GET } = loadContractModule(
      "@/app/api/lv-stat/posting-evidence/route",
    );
    const result = await answer(
      await GET(
        new Request("http://localhost/api/lv-stat/posting-evidence?" + query),
      ),
    );
    expect(result.cacheControl).toBe("private, no-store");
    return result;
  }
  test("off·익명·손님·공유 데모와 잘못된/중복 번호는 공개 상세나 저장소에 접근하지 않는다", async () => {
    process.env.CAREER_LV_STAT = "off";
    expect((await get()).status).toBe(404);
    expect(session.calls).toEqual([]);
    process.env.CAREER_LV_STAT = "on";
    expect((await get()).status).toBe(401);
    session.guest("fixture-guest");
    expect((await get()).status).toBe(401);
    const { demoAccount } = loadContractModule("@/lib/server/demo-account");
    session.as({ id: "demo", name: "합성", email: demoAccount.email });
    expect((await get()).status).toBe(403);
    session.member("fixture-a");
    for (const q of [
      "",
      "jobId=",
      "jobId=be:0",
      "jobId=be:01",
      "jobId=be:11.1",
      "jobId=be:11%0A",
      "jobId=be:9007199254740992",
      "jobId=dummy:job",
      "jobId=be:11&jobId=be:11",
    ])
      expect((await get(q)).status, q).toBe(400);
    expect(requests).toEqual([]);
  });
  test("공개되지 않은 공고와 다른 번호의 원문은 404, 백엔드·파일 읽기 실패는 502이며 오류 글을 숨긴다", async () => {
    session.member("fixture-a");
    expect((await get("jobId=be:13")).status).toBe(404);
    for (const blocked of [
      detail(12),
      { ...detail(11), analysis: null },
      { ...detail(11), status: "마감" },
      { ...detail(11), deadline: "2000-01-01" },
    ]) {
      body = () => Response.json(blocked);
      expect((await get()).status).toBe(404);
    }
    for (const status of [401, 403]) {
      body = () => new Response(marker, { status });
      expect((await get()).status).toBe(404);
    }
    body = () => new Response(marker, { status: 500 });
    expect((await get()).status).toBe(502);
    body = () => {
      throw new Error(marker);
    };
    const failed = await get();
    expect(failed.status).toBe(502);
    expect(JSON.stringify(failed.body)).not.toContain(marker);
    body = (id) => Response.json(detail(id));
    await writeFile(path.join(dir, "lv-stat"), ""); // 프로필/색인 읽기가 ENOTDIR.
    expect((await get()).status).toBe(502);
    expect(JSON.stringify(errors.calls)).not.toContain(marker);
  });
  test("DB가 숨긴 공고는 본문을 요청하지 않는다", async () => {
    const shared = globalThis as { careerLevelPool?: unknown };
    const saved = shared.careerLevelPool;
    process.env.CAREER_PROFILE_DATABASE_URL = "synthetic-visibility";
    const ids: number[] = [];
    shared.careerLevelPool = {
      query: async (_sql: string, [id]: number[]) => {
        ids.push(id);
        return { rowCount: 0, rows: [] };
      },
    };
    try {
      session.member("fixture-a");
      expect((await get()).status).toBe(404);
      expect(ids).toEqual([11]);
      expect(requests).toEqual([]);
    } finally {
      if (saved === undefined) delete shared.careerLevelPool;
      else shared.careerLevelPool = saved;
    }
  });
  for (const target of ["profile", "index", "line"] as const) {
    for (const [invalid, content] of [
      ["잘린 JSON", '{"private":"' + marker],
      ["잘못된 객체", JSON.stringify({ private: marker })],
      ["JSON null", "null"],
    ] as const) {
      test(`저장 파일 손상 · ${target} · ${invalid}에서 부분 점수 없이 502`, async () => {
        const profile = v2Profile();
        session.member(profile.subjectId);
        const profilePath = await writeProfile(dir, profile);
        const records = [
          line(1, { categories: ["B"] }),
          line(2, { categories: ["D"] }),
        ];
        await writeLines(dir, { "11": records.map((r) => r.lineKey) }, records);
        const linesDir = path.join(dir, "lv-stat", "lines");
        const files = {
          profile: profilePath,
          index: path.join(linesDir, "postings.json"),
          line: path.join(linesDir, records[1].lineKey + ".json"),
        };
        await writeFile(files[target], content);
        const result = await get();
        expect(result.status).toBe(502);
        expect(Object.keys(result.body)).toEqual(["error"]);
        expect(JSON.stringify([result.body, errors.calls])).not.toContain(
          marker,
        );
        expect(JSON.stringify([result.body, errors.calls])).not.toContain(dir);
      });
    }
  }
  test("저장 파일 손상 · 색인이 참조한 줄 파일 누락도 502", async () => {
    const profile = v2Profile();
    session.member(profile.subjectId);
    await writeProfile(dir, profile);
    const kept = line(1, { categories: ["B"] });
    await writeLines(dir, { "11": [kept.lineKey, line(2).lineKey] }, [kept]);
    const result = await get();
    expect(result.status).toBe(502);
    expect(Object.keys(result.body)).toEqual(["error"]);
  });
  test("날짜로 파싱되더라도 분석 시각에 붙은 임의 글을 전달하지 않는다", async () => {
    const p = v2Profile();
    p.analyzedAt = "2026-11-28 (" + marker + ")";
    session.member(p.subjectId);
    await writeProfile(dir, p);
    expect((await get()).body.evidence).toMatchObject({
      status: "not_mapped",
      analyzedAt: null,
    });
  });
  test("분석 없음, 매핑 전, 수치 없음은 빈 응답으로 구별한다", async () => {
    const p = v2Profile();
    session.member(p.subjectId);
    expect((await get()).body.evidence).toEqual({
      jobId: "be:11",
      analyzedAt: null,
      status: "no_profile",
      categories: [],
    });
    await writeProfile(dir, p);
    expect((await get()).body.evidence).toEqual({
      jobId: "be:11",
      analyzedAt: p.analyzedAt,
      status: "not_mapped",
      categories: [],
    });
    const row = line(1, { categories: ["F"] });
    await writeLines(dir, { "11": [row.lineKey] }, [row]);
    expect((await get()).body.evidence).toEqual({
      jobId: "be:11",
      analyzedAt: p.analyzedAt,
      status: "no_scores",
      categories: [],
    });
  });
  test("회원·공고를 결속하고 표시 접두사 전의 원문만 필수·우대별로 조인한다", async () => {
    const a = v2Profile("fixture-a");
    a.categories.B.name = marker;
    a.categories.B.byTech[marker] = sub(4);
    const b = v2Profile("fixture-b");
    b.categories.B.byTech[marker] = sub(2);
    await writeProfile(dir, a);
    await writeProfile(dir, b);
    const records = [first, other, hidden, duty, "합성 옛 문장"].map((text) =>
      line(0, {
        lineKey: keyOf(text),
        categories: ["B"],
        names: [
          name(text === other ? "Spring" : marker, "backend_framework", "B"),
        ],
        cause: marker,
      }),
    );
    await writeLines(
      dir,
      {
        "11": [...records.map((r) => r.lineKey), keyOf(first)],
        "12": [keyOf(other)],
      },
      records,
    );
    session.member(a.subjectId);
    const result = await get(
      "jobId=be:11&subjectId=fixture-b&profileKey=fixture-b",
    );
    expect(result.status).toBe(200);
    const evidence: LvPostingEvidence = result.body.evidence;
    expect(evidence).toMatchObject({
      status: "ready",
      categories: [{ code: "B", name: "백엔드 개발", lines: 5, score: 74 }],
    });
    const items = evidence.categories[0].items;
    expect(items[0].requirements).toEqual(["필수", "우대"]);
    expect([first, rawFirst]).toContain(items[0].text);
    expect(items.slice(1).map((i) => [i.text, i.requirements])).toEqual(
      Array.from({ length: 4 }, () => [null, []]),
    );
    expect(
      items
        .filter((i) => i.id !== keyOf(other))
        .every(
          (i) =>
            i.score === 80 && i.inputs.some((v) => v.selected && v.lv === 4),
        ),
    ).toBe(true);
    expect(Object.keys(evidence).sort()).toEqual([
      "analyzedAt",
      "categories",
      "jobId",
      "status",
    ]);
    expect(Object.keys(evidence.categories[0]).sort()).toEqual([
      "code",
      "items",
      "lines",
      "name",
      "score",
    ]);
    expect(Object.keys(items[0]).sort()).toEqual([
      "id",
      "inputs",
      "level",
      "lineScore",
      "mapped",
      "requirements",
      "rule",
      "ruleLabel",
      "score",
      "text",
    ]);
    expect(JSON.stringify(result.body)).not.toMatch(
      /synthetic-private-marker|fixture-a|fixture-b|unknown|referenceScore/,
    );
    session.member(b.subjectId);
    expect((await get()).body.evidence.categories[0].score).toBe(42);
    expect(
      (await get("jobId=be:12")).body.evidence.categories[0],
    ).toMatchObject({
      score: 48,
      lines: 1,
      items: [{ text: other, requirements: ["우대"] }],
    });
    b.categories.B.byTech.Spring = sub(3);
    await writeProfile(dir, b);
    expect((await get("jobId=be:12")).body.evidence).toMatchObject({
      analyzedAt: b.analyzedAt,
      categories: [{ score: 60 }],
    });
    expect(requests).toEqual([11, 11, 12, 12]);
  });
});

test("기술 정의에 있는 이름은 표시하고 임의의 이름은 공개하지 않는다", async () => {
  const { postingEvidenceCategories } = loadContractModule(
    "@/lib/server/lv-posting-evidence",
  );
  const defs = JSON.parse(
    await readFile(
      path.join(process.cwd(), "../lv-stat/service/defs/techs.json"),
      "utf8",
    ),
  ) as {
    techs: {
      name: string;
      categories: string[];
      detectable: boolean;
      kind: string;
    }[];
  };
  expect(postingEvidenceTechs).toEqual(new Set(defs.techs.map((t) => t.name)));
  expect(postingUsageCategories).toEqual(
    new Map(
      defs.techs.map((t) => [
        t.name,
        t.detectable && t.kind !== "ai_tool" ? t.categories : [],
      ]),
    ),
  );
  const p = v2Profile();
  const keys = [
    ...defs.techs.map((t) => t.name),
    marker,
    "__proto__",
    "constructor",
  ];
  p.categories.B.byTech = Object.fromEntries(keys.map((k) => [k, sub(1)]));
  const records = keys.map((k, i) =>
    line(i, { categories: ["B"], names: [name(k, "backend_framework", "B")] }),
  );
  const items = postingEvidenceCategories(records, p, [])[0].items;
  for (const [i, t] of defs.techs.entries()) {
    expect(items[i].mapped.join(" ")).toContain(t.name);
    expect(items[i].inputs[0].label).toContain(t.name);
  }
  for (const i of items.slice(-3)) {
    expect(i.level).toBe(1);
    expect(JSON.stringify(i)).not.toMatch(
      /synthetic-private-marker|__proto__|constructor/,
    );
  }
});
