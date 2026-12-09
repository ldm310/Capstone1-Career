import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import type { LvEvidenceResponse, LvMemberEvidence } from "@/types/lv-evidence";
import type { LvProfileV2 } from "@/types/lv-stat";
import {
  loadContractModule,
  fakeRouteSession,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import { writeProfile } from "./fixtures/lv-stat-v2";
import {
  buildEvidenceHarness,
  openEvidenceHarness,
} from "./helpers/member-evidence-harness";

const alpha = "synthetic-owner/alpha";
const beta = "synthetic-owner/beta";
const session = fakeRouteSession("/app/api/lv-stat/evidence/route.ts");
const fixture = path.resolve("tests/fixtures/member-evidence-profile.py");

function generatedProfile(incomplete = false): LvProfileV2 {
  const local = "/opt/homebrew/bin/python3.12";
  const python =
    process.env.LV_EVIDENCE_TEST_PYTHON ??
    (existsSync(local) ? local : "python3");
  return JSON.parse(
    execFileSync(
      python,
      ["-I", "-B", fixture, ...(incomplete ? ["--incomplete"] : [])],
      {
        encoding: "utf8",
        env: {
          NODE_ENV: "test",
          PATH: process.env.PATH,
          PYTHONDONTWRITEBYTECODE: "1",
        },
      },
    ),
  );
}

let original: LvProfileV2;
let dir: string;
let deregister: () => void;
const keys = [
  "CAREER_DATA_DIR",
  "CAREER_PROFILE_NAMESPACE",
  "CAREER_LV_STAT",
] as const;
let previous: (string | undefined)[];
test.beforeAll(async () => {
  original = generatedProfile();
  deregister = registerServerOnlyHook();
  await session.install();
});
test.afterAll(async () => {
  await session.teardown();
  deregister?.();
});
test.beforeEach(async () => {
  dir = await mkdtemp(path.join(tmpdir(), "lv-evidence-integration-"));
  previous = keys.map((key) => process.env[key]);
  Object.assign(process.env, {
    CAREER_DATA_DIR: dir,
    CAREER_PROFILE_NAMESPACE: original.namespace,
    CAREER_LV_STAT: "on",
  });
  session.member(original.subjectId);
});
test.afterEach(async () => {
  keys.forEach((key, i) => {
    if (previous[i] === undefined) delete process.env[key];
    else process.env[key] = previous[i];
  });
  await rm(dir, { recursive: true, force: true });
});

async function get(): Promise<LvEvidenceResponse> {
  const { GET } = loadContractModule("@/app/api/lv-stat/evidence/route");
  const response = await GET();
  expect(response.status).toBe(200);
  return response.json();
}
async function saved(profile: LvProfileV2): Promise<LvMemberEvidence> {
  await writeProfile(dir, profile);
  const { evidence } = await get();
  expect(evidence).not.toBeNull();
  return evidence!;
}

test("Python final에서 저장한 일곱 LV·단계·저장소를 본인 API가 그대로 전달한다", async () => {
  const data = await saved(original);
  expect(data.repositoriesAnalyzed).toBe(2);
  expect(data.categories.map((c) => [c.code, c.lv])).toEqual([
    ["L", 3.3],
    ["O", 2],
    ["B", 1.7],
    ["E", 2],
    ["D", 2.3],
    ["F", 1.3],
    ["A", 2.7],
  ]);
  const [language, deploy, backend, dataEng, database, frontend, ai] =
    data.categories;
  expect(language.bestLanguage).toBe("Python");
  expect(language.languages?.map((lang) => [lang.name, lang.lv])).toEqual([
    ["C++", 1],
    ["Python", 3.3],
  ]);
  expect(language.items.map((i) => [i.value, i.level])).toEqual([
    [120, 3],
    [8000, 4],
    [90, 3],
  ]);
  expect(language.summary).toMatch(/3 · 4 · 3.*평균.*3\.3/);

  // 저장소별 수와 전체 값은 합집합·겹친 기간·최댓값·평균 때문에 서로 다를 수 있다.
  for (const [category, id, total, left, right] of [
    [language, "prog.commits:Python", 120, 85, 35],
    [language, "prog.lines:Python", 8000, 6000, 2000],
    [language, "prog.period:Python", 90, 59, 32],
    [deploy, "deploy.repos", 2, 1, 1],
    [deploy, "deploy.period", 7.5, 15, 0],
    [dataEng, "dataeng.dags", 5, 2, 3],
    [dataEng, "dataeng.period", 1, 1, 1],
    [database, "database.depth", 4, 3, 4],
    [database, "database.tables", 7, 5, 2],
    [database, "database.period", 1, 1, 1],
    [frontend, "api_calls", 3, 2, 2],
    [frontend, "data_io", 3, 1, 2],
    [ai, "ai.integrations", 2, 1, 2],
    [ai, "ai.techniques", 6, 2, 4],
    [ai, "ai.features", 2, 1, 2],
    [backend, "backend.gate", 2, 1, 1],
    [backend, "database.depth", 4, 3, 4],
  ] as const) {
    const item = category.items.find((i) => i.id === id)!;
    expect(item.value, id).toBe(total);
    expect(
      item.sources.map((s) => [s.name, s.value, s.href]),
      category.code + "." + id,
    ).toEqual([
      [alpha, left, "https://github.com/" + alpha],
      [beta, right, "https://github.com/" + beta],
    ]);
  }
  expect(ai.items[1]).toMatchObject({
    id: "ai.techniques",
    level: 4,
    details: [
      { label: "LLM 기법", value: "2개 · 2단계" },
      { label: "ML 기법", value: "4개 · 4단계" },
    ],
  });
  expect(
    backend.items.filter((i) => i.included).map((i) => [i.id, i.value]),
  ).toEqual([
    ["backend.login", 0],
    ["backend.was", 2],
    ["backend.api", 2],
    ["backend.log", 0],
    ["database.depth", 4],
    ["deploy.lv", 2],
  ]);
  for (const [id, label, points, name] of [
    ["backend.login", "로그인 기본 구현", 1, alpha],
    ["backend.was", "공통 요청 처리", 2, beta],
    ["backend.api", "API 테스트", 2, alpha],
    ["backend.log", "로깅 라이브러리 사용", 1, beta],
  ] as const) {
    const score = backend.items.find((i) => i.id === id)!;
    expect(score).toMatchObject({
      sources: [],
      details: expect.arrayContaining([
        { label: "득점 / 만점", value: points + "점 / 3점" },
      ]),
    });
    expect(score.checks).toEqual([
      {
        label,
        points,
        repositories: [{ name, href: "https://github.com/" + name }],
      },
    ]);
  }
  expect(
    backend.items.find((i) => i.id === "backend.was")?.details,
  ).toContainEqual({
    label: "적용 상한",
    value: "2점",
  });
  expect(
    backend.items.find((i) => i.id === "backend.login")?.details,
  ).toContainEqual(expect.objectContaining({ label: "본인 득점" }));
  session.member("synthetic-other");
  expect(await get()).toEqual({ evidence: null });
});

test("누락된 같은 날짜의 저장소와 공개 확인이 안 된 이름을 확정 내역으로 전달하지 않는다", async () => {
  const data = await saved(generatedProfile(true));
  const [, deploy, , de] = data.categories;
  expect(de.items.find((i) => i.id === "dataeng.period")).toMatchObject({
    value: 1,
    level: 1,
    sources: [],
  });
  expect(deploy.items[1]).toMatchObject({
    value: 7.5,
    sources: [{ name: alpha, value: 15 }],
    sourceNote: expect.stringContaining("일부"),
  });
  expect(JSON.stringify(data)).not.toMatch(
    /synthetic-owner\/unverified|fixture-internal-marker/,
  );
});

test("기존 프로필 또는 교체된 작업에 옛 스냅샷이 붙으면 언어의 실제 측정값만 보인다", async () => {
  const legacy = structuredClone(original);
  delete legacy.memberEvidence;
  for (const profile of [
    legacy,
    { ...original, jobId: "22222222-2222-4222-8222-222222222222" },
    { ...original, analyzedAt: "2030-01-02T00:00:00Z" },
  ]) {
    const { categories } = await saved(profile);
    expect(categories[0].items[0]).toMatchObject({
      value: 120,
      level: 3,
      sources: [],
    });
    expect(JSON.stringify(categories)).not.toContain(alpha);
  }
});

test.describe("본인 근거 화면 통합", () => {
  // 브라우저를 설치하지 않는 API 계약 CI에서는 위의 실제 생산자 → HTTP 검사만 실행한다.
  test.skip(
    ({ baseURL }) => !baseURL,
    "브라우저 프로젝트에서 실제 DTO의 선택 화면을 검사한다",
  );
  test("선택한 언어의 평균과 백엔드 점수·상한·출처를 표시한다", async ({
    page,
  }) => {
    const harness = await buildEvidenceHarness();
    await writeProfile(dir, original);
    await page.route("**/api/lv-stat/evidence", async (route) => {
      const { GET } = loadContractModule("@/app/api/lv-stat/evidence/route");
      const response = await GET();
      await route.fulfill({
        status: response.status,
        contentType: "application/json",
        body: await response.text(),
      });
    });
    await openEvidenceHarness(page, harness, "/analysis/evidence");
    await expect(
      page.getByRole("heading", { name: "Python LV 3.3" }),
    ).toBeVisible();
    await expect(page.getByText(/3 · 4 · 3.*평균.*3\.3/)).toBeVisible();
    await expect(
      page
        .getByRole("listitem")
        .filter({ has: page.getByRole("link", { name: alpha }) }),
    ).toContainText("85회");
    await page.getByRole("combobox", { name: "언어" }).selectOption("C++");
    await expect(
      page.getByRole("heading", { name: "C++ LV 1.0" }),
    ).toBeVisible();
    await page.getByRole("tab", { name: "백엔드 개발" }).click();
    await expect(
      page.getByRole("heading", { name: "백엔드 개발 LV 1.7" }),
    ).toBeVisible();
    await page.getByRole("button", { name: /WAS/ }).click();
    const detail = page.getByRole("region", { name: "WAS 근거" });
    await expect(detail.getByText("2점 / 3점")).toBeVisible();
    await expect(detail.getByText("적용 상한")).toBeVisible();
    await expect(detail.getByText("공통 요청 처리")).toBeVisible();
    await expect(detail.getByRole("link", { name: beta })).toHaveAttribute(
      "href",
      "https://github.com/" + beta,
    );
    await expect(detail.getByRole("link", { name: alpha })).toHaveCount(0);
  });
});
