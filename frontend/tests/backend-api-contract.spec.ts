import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { test, expect } from "@playwright/test";
import { GET as jobs } from "@/app/api/jobs/route";
import { GET as categories } from "@/app/api/skill-categories/route";

let server: Server;
let previousUrl: string | undefined;
let requests: string[] = [];
let failed = false;
const catalog = {
  version: "flat-10-infra-review-20261119",
  categories: [{ code: "O", sentenceCount: 1127 }],
  otherSentences: 880,
};

test.beforeAll(async () => {
  previousUrl = process.env.BACKEND_URL;
  server = createServer((request, response) => {
    requests.push(request.url!);
    response.setHeader("Content-Type", "application/json");
    if (failed) {
      response.writeHead(500).end("{}");
      return;
    }
    if (request.url === "/api/skill-categories") {
      response.end(JSON.stringify(catalog));
      return;
    }
    if (request.url === "/api/postings/9001") {
      response.end(
        JSON.stringify({
          postingId: 9001,
          companyName: "계약 검증 회사",
          title: "백엔드 개발자",
          site: "saramin",
          sitePostingNo: "123",
          siteJobCategory: "백엔드",
          careerCondition: "무관",
          minYears: null,
          employmentType: "정규직",
          kind: "글",
          status: "진행",
          deadline: null,
          collectedAt: "2026-11-19T00:00:00Z",
          lastCheckedAt: "2026-11-19T00:00:00Z",
          analysis: {
            recruitUnits: [
              {
                name: "서버 개발",
                isIt: true,
                career: "무관",
                items: [
                  {
                    category: "업무",
                    seq: 1,
                    text: "웹 서비스 API 개발",
                    requirements: [],
                  },
                  {
                    category: "필수",
                    seq: 2,
                    text: "웹 서비스 API 설계 경험",
                    requirements: [
                      {
                        capabilityName: "API 설계",
                        techs: [
                          { techName: "Spring Boot", writtenName: "Spring" },
                        ],
                      },
                    ],
                  },
                  {
                    category: "우대",
                    seq: 3,
                    text: "FastAPI 개발 및 분산 시스템 운영 경험",
                    requirements: [
                      {
                        capabilityName: "API 설계",
                        techs: [
                          { techName: "FastAPI", writtenName: "FastAPI" },
                        ],
                      },
                      {
                        capabilityName: "기타",
                        otherName: "분산 시스템",
                        techs: [],
                      },
                    ],
                  },
                  {
                    category: "필수",
                    seq: 4,
                    text: "대학교 졸업(4년) 이상",
                    requirements: [],
                  },
                  {
                    category: "필수",
                    seq: 5,
                    text: "학사 학위 및 Redis 사용 경험",
                    requirements: [
                      {
                        capabilityName: "기타",
                        otherName: "학사 학위",
                        techs: [],
                      },
                      {
                        capabilityName: "캐시",
                        techs: [{ techName: "Redis", writtenName: "Redis" }],
                      },
                    ],
                  },
                ],
              },
              {
                name: "영업",
                isIt: false,
                items: [
                  {
                    category: "필수",
                    seq: 1,
                    text: "법인 영업 경험",
                    requirements: [],
                  },
                ],
              },
            ],
          },
        }),
      );
      return;
    }
    response.writeHead(404).end("{}");
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  process.env.BACKEND_URL = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
test.afterAll(async () => {
  if (previousUrl === undefined) delete process.env.BACKEND_URL;
  else process.env.BACKEND_URL = previousUrl;
  await new Promise<void>((resolve, reject) =>
    server.close((error) => (error ? reject(error) : resolve())),
  );
});
test.beforeEach(() => {
  requests = [];
  failed = false;
});

test("backend detail bypasses the 200-item list and public feeds", async () => {
  const result = await jobs(
    new Request("http://localhost/api/jobs?id=be:9001"),
  );
  expect(result.status).toBe(200);
  expect((await result.json()).jobs[0]).toMatchObject({
    id: "be:9001",
    company: "계약 검증 회사",
  });
  expect(requests).toEqual(["/api/postings/9001"]);
});

test("posting competencies contain grouped names, while admission conditions stay in the public posting", async () => {
  const response = await jobs(
    new Request("http://localhost/api/jobs?id=be:9001"),
  );
  expect(response.status).toBe(200);
  const {
    jobs: [job],
  } = await response.json();
  expect(job.postingCompetencies).toEqual([
    {
      category: "필수",
      name: "API 설계",
      technologies: ["Spring Boot", "FastAPI"],
    },
    { category: "우대", name: "분산 시스템", technologies: [] },
    { category: "필수", name: "캐시", technologies: ["Redis"] },
  ]);
  expect(
    job.posting.find(({ title }: { title: string }) => title === "자격요건")
      ?.items,
  ).toContain("대학교 졸업(4년) 이상");
  expect(requests).toEqual(["/api/postings/9001"]);
});

test("dummy detail never waits for real job feeds", async () => {
  const response = await jobs(
    new Request("http://localhost/api/jobs?id=dummy%3Abackend-platform"),
  );
  expect(response.status).toBe(200);
  expect((await response.json()).jobs[0].id).toBe("dummy:backend-platform");
  expect(requests).toEqual([]);
});
test("invalid IDs, missing data and backend failures remain distinct", async () => {
  expect(
    (await jobs(new Request("http://localhost/api/jobs?id=be:0"))).status,
  ).toBe(400);
  expect(requests).toEqual([]);
  expect(
    (
      await (
        await jobs(new Request("http://localhost/api/jobs?id=be:9999"))
      ).json()
    ).jobs,
  ).toEqual([]);
  failed = true;
  expect(
    (await jobs(new Request("http://localhost/api/jobs?id=be:9001"))).status,
  ).toBe(502);
});
test("category proxy preserves saved counts and does not fabricate fallback data", async () => {
  const response = await categories();
  expect(response.status).toBe(200);
  expect(await response.json()).toEqual(catalog);
  failed = true;
  expect((await categories()).status).toBe(502);
  const configured = process.env.BACKEND_URL;
  try {
    delete process.env.BACKEND_URL;
    expect((await categories()).status).toBe(503);
  } finally {
    process.env.BACKEND_URL = configured;
  }
});
