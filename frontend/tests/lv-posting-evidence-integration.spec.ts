import { expect, test as base } from "@playwright/test";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { mkdtemp, rm } from "node:fs/promises";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import type { BackendPostingDetail } from "@/lib/server/backend-jobs";
import type { LvPostingEvidenceResponse } from "@/types/lv-posting-evidence";
import type { PublicPostingLevels } from "@/types/lv-public";
import {
  loadContractModule,
  closeDb,
  fakeRouteSession,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import {
  line,
  name,
  v2Profile,
  writeLines,
  writeProfile,
} from "./fixtures/lv-stat-v2";
import {
  buildPostingEvidenceHarness,
  openPostingEvidenceHarness,
} from "./helpers/posting-evidence-harness";

const mixed = "합성 항목 가";
const language = "합성 항목 나";
const database = "합성 항목 다";
const origin = "http://127.0.0.1:3000";
const hash = (text: string) => createHash("sha256").update(text).digest("hex");

function detail(postingId: number, texts: string[]): BackendPostingDetail {
  return {
    postingId,
    title: "합성",
    companyName: "합성",
    site: "fixture",
    sitePostingNo: String(postingId),
    siteJobCategory: null,
    careerCondition: null,
    employmentType: null,
    kind: "글",
    status: "진행",
    deadline: null,
    minYears: null,
    collectedAt: "2026-01-01",
    lastCheckedAt: "2026-01-01",
    analysis: {
      recruitUnits: [
        {
          name: "합성 단위",
          job: "백엔드",
          career: "",
          items: texts.map((text, seq) => ({
            category: seq === 0 ? "필수" : "우대",
            seq,
            text,
            requirements: [],
          })),
        },
      ],
    },
  };
}

// 두 route의 인증 경계만 대체한다. 다른 계약 시험에 설치된 route 모듈과 worker를 공유하지 않는다.
const test = base.extend<object, { postingFixture: void }>({
  postingFixture: [
    async ({}, runTests) => {
      const dir = await mkdtemp(
        path.join(tmpdir(), "posting-evidence-integration-"),
      );
      const profile = v2Profile("test-member");
      const sessions = [
        fakeRouteSession("/app/api/lv-stat/posting-evidence/route.ts"),
        fakeRouteSession("/app/api/jobs/my-levels/route.ts"),
      ];
      const deregister = registerServerOnlyHook();
      const postings = new Map([
        ["/api/postings/73", detail(73, [mixed, language])],
        ["/api/postings/74", detail(74, [database])],
      ]);
      const backend = createServer((req, res) => {
        const body = req.method === "GET" && postings.get(req.url ?? "");
        if (!body) return res.writeHead(404).end();
        res
          .writeHead(200, { "Content-Type": "application/json" })
          .end(JSON.stringify(body));
      });
      const env = {
        CAREER_DATA_DIR: dir,
        CAREER_PROFILE_NAMESPACE: profile.namespace,
        CAREER_LV_STAT: "on",
        CAREER_PROFILE_DATABASE_URL: "",
        BACKEND_URL: "",
      };
      const previous = Object.keys(env).map(
        (key) => [key, process.env[key]] as const,
      );
      try {
        backend.listen(0, "127.0.0.1");
        await once(backend, "listening");
        env.BACKEND_URL =
          "http://127.0.0.1:" + (backend.address() as AddressInfo).port;
        Object.assign(process.env, env);
        for (const session of sessions) {
          await session.install();
          session.member(profile.subjectId);
        }
        await writeProfile(dir, profile);
        await writeLines(
          dir,
          {
            "73": [hash(mixed), hash(language)],
            "74": [hash(database)],
          },
          [
            line(0, {
              lineKey: hash(mixed),
              categories: ["L", "B"],
              names: [
                name("Python", "language", "L"),
                name("Spring", "backend_framework", "B"),
              ],
            }),
            line(0, {
              lineKey: hash(language),
              categories: ["L"],
              names: [name("Java", "language", "L")],
            }),
            line(0, {
              lineKey: hash(database),
              categories: ["D"],
              kinds: [{ category: "D", kind: "nosql" }],
            }),
          ],
        );
        await runTests();
      } finally {
        closeDb();
        for (const session of sessions) await session.teardown();
        deregister();
        if (backend.listening)
          await new Promise<void>((resolve) => backend.close(() => resolve()));
        for (const [key, value] of previous) {
          if (value === undefined) delete process.env[key];
          else process.env[key] = value;
        }
        await rm(dir, { recursive: true, force: true });
      }
    },
    { auto: true, scope: "worker" },
  ],
});

test("두 합성 공고에서 근거의 축·각 줄 반영 점수가 회원 레이더 API와 일치한다", async () => {
  const evidenceRoute = loadContractModule(
    "@/app/api/lv-stat/posting-evidence/route",
  );
  const levelsRoute = loadContractModule("@/app/api/jobs/my-levels/route");
  for (const [id, expected] of [
    [
      73,
      [
        ["L", 60, [mixed, language]],
        ["B", 48, [mixed]],
      ],
    ],
    [74, [["D", 0, [database]]]],
  ] as const) {
    const query = "?jobId=" + encodeURIComponent("be:" + id);
    const response = await evidenceRoute.GET(
      new Request(
        origin + "/api/lv-stat/posting-evidence" + query + "&view=radar",
      ),
    );
    const radarResponse = await levelsRoute.GET(
      new Request(origin + "/api/jobs/my-levels" + query),
    );
    expect(response.status).toBe(200);
    expect(radarResponse.status).toBe(200);
    const { evidence }: LvPostingEvidenceResponse = await response.json();
    const radar: PublicPostingLevels = await radarResponse.json();
    expect(evidence).toMatchObject({ jobId: "be:" + id, status: "ready" });
    expect(evidence).toMatchObject({
      radar: {
        basic: { B: 2, D: 3, E: 0, F: null },
        fitScore: id === 73 ? 55 : 0,
        scoredRequirements: id === 73 ? 2 : 1,
        axes:
          id === 73
            ? [
                { text: mixed, score: 59, label: "Python, Spring" },
                { text: language, score: 50, label: "Java" },
              ]
            : [{ text: database, score: 0, label: "NoSQL" }],
      },
    });
    expect(radar).toMatchObject({ jobId: evidence.jobId, source: "LV_STAT" });
    expect(
      evidence.categories.map((c) => [
        c.code,
        c.score,
        c.items.map((i) => i.text),
      ]),
    ).toEqual(expected);
    expect(
      Object.fromEntries(
        evidence.categories.map((c) => [
          c.code,
          { score: c.score, lines: c.lines },
        ]),
      ),
    ).toEqual(radar.axes);
    for (const { code, items } of evidence.categories) {
      expect(items.map((i) => [i.id, i.score, i.lineScore])).toEqual(
        radar.levels
          .filter((row) => row.usedCodes.includes(code))
          .map((row) => [row.keywordId, row.categoryValues[code], row.score]),
      );
    }
  }
});

test.describe("공고 근거 브라우저 통합", () => {
  test.skip(
    ({ baseURL }) => !baseURL && process.env.RUN_LV_EVIDENCE_BROWSER !== "1",
    "브라우저를 사용하는 프로젝트 또는 RUN_LV_EVIDENCE_BROWSER=1에서 실행한다",
  );
  test("회원 API의 원문과 축·줄 점수를 실제 선택 화면에 표시한다", async ({
    page,
  }) => {
    const harness = await buildPostingEvidenceHarness();
    const { GET } = loadContractModule(
      "@/app/api/lv-stat/posting-evidence/route",
    );
    await page.route("**/api/lv-stat/posting-evidence?*", async (route) => {
      const reply = await GET(new Request(route.request().url()));
      await route.fulfill({
        status: reply.status,
        headers: Object.fromEntries(reply.headers),
        body: await reply.text(),
      });
    });
    await openPostingEvidenceHarness(
      page,
      harness,
      origin + "/comparison/evidence?job=be%3A73",
    );
    await expect(
      page.getByRole("tab", { name: /프로그래밍 활용/ }),
    ).toContainText("60점");
    const selected = page.getByRole("region", { name: "선택한 요구사항" });
    await expect(selected).toContainText(mixed);
    await expect(selected).toContainText(/카테고리 반영 점수\s*70점/);
    await expect(selected).toContainText(/문장 전체 점수\s*59점/);
    await page.getByRole("button", { name: new RegExp(language) }).click();
    await expect(selected).toContainText(language);
    await expect(selected).toContainText(/카테고리 반영 점수\s*50점/);
    const backend = page.getByRole("tab", { name: /백엔드 개발/ });
    await expect(backend).toContainText("48점");
    await backend.click();
    await expect(selected).toContainText(mixed);
    await expect(selected).toContainText(/카테고리 반영 점수\s*48점/);
    await expect(selected).toContainText(/문장 전체 점수\s*59점/);
    await page.goto(origin + "/comparison/evidence?job=be%3A74");
    await expect(page.getByRole("tab")).toHaveCount(1);
    await expect(page.getByRole("tab", { name: /데이터베이스/ })).toContainText(
      "0점",
    );
    await expect(selected).toContainText(database);
    await expect(selected).toContainText(/카테고리 반영 점수\s*0점/);
  });
});
