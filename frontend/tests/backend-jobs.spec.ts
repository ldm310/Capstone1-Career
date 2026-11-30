import { test, expect } from "@playwright/test";
import {
  toPublicJob,
  type BackendPostingDetail,
} from "@/lib/server/backend-jobs";

// 백엔드 GET /api/postings/{id} 응답 형식(PostingDetailResponse)의 예시.
const detail: BackendPostingDetail = {
  postingId: 12,
  companyName: "예시회사",
  title: "백엔드 개발자 (신입/경력)",
  site: "saramin",
  sitePostingNo: "51234567",
  siteJobCategory: "백엔드/서버개발",
  careerCondition: "신입·경력",
  minYears: 0,
  employmentType: "정규직",
  kind: "글",
  status: "진행",
  deadline: "2026-11-30",
  collectedAt: "2026-10-28T09:00:00+09:00",
  lastCheckedAt: "2026-10-28T09:00:00+09:00",
  analysis: {
    recruitUnits: [
      {
        name: "서버 개발",
        career: "신입·경력",
        items: [
          {
            category: "우대",
            seq: 1,
            text: "Docker 기반 배포 경험",
            requirements: [
              {
                capabilityName: "컨테이너",
                otherName: null,
                techs: [{ techName: "Docker", writtenName: "docker" }],
              },
            ],
          },
          {
            category: "필수",
            seq: 1,
            text: "Java, Spring Boot 개발 경험",
            requirements: [
              {
                capabilityName: "백엔드 프레임워크",
                otherName: null,
                techs: [
                  { techName: "Java", writtenName: "Java" },
                  { techName: null, writtenName: "Spring Boot" },
                ],
              },
            ],
          },
          {
            category: "업무",
            seq: 1,
            text: "주문 API 개발",
            requirements: [],
          },
        ],
      },
    ],
  },
};

test("backend postings become public jobs with sections and skills", () => {
  const job = toPublicJob(detail)!;
  expect(job).toMatchObject({
    id: "be:12",
    company: "예시회사",
    category: "backend",
    employment: "정규직",
    // 백엔드에는 근무지가 없으므로 지어내지 않는다.
    location: "근무지 원문 확인",
    closesAt: "2026-11-30T23:59:59+09:00",
    url: "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=51234567",
    skills: ["Docker", "Java", "Spring Boot"],
  });
  expect(job.experience).toEqual(
    expect.arrayContaining(["entry", "experienced"]),
  );
  expect(job.posting).toEqual([
    { title: "주요 업무", items: ["주문 API 개발"] },
    { title: "자격요건", items: ["Java, Spring Boot 개발 경험"] },
    { title: "우대사항", items: ["Docker 기반 배포 경험"] },
  ]);
});

test("unanalyzed or unsupported backend postings are handled", () => {
  expect(toPublicJob({ ...detail, analysis: null })).toBeNull();
  expect(
    toPublicJob({
      ...detail,
      analysis: {
        recruitUnits: detail.analysis!.recruitUnits.map((unit) => ({
          ...unit,
          isIt: false,
        })),
      },
    }),
  ).toBeNull();
  // 프론트가 다루지 않는 직무(데이터, 백엔드 외)는 뺀다.
  expect(
    toPublicJob({
      ...detail,
      title: "iOS 앱 개발자",
      siteJobCategory: "모바일",
    }),
  ).toBeNull();
});

test("pipeline role and posting categories keep their meaning", () => {
  const unit = detail.analysis!.recruitUnits[0];
  const make = (job: string | null, it = true) => ({
    ...detail,
    analysis: { recruitUnits: [{ ...unit, job, it }] },
  });
  expect(toPublicJob(make("그 외"))).toBeNull();
  expect(toPublicJob(make(null))).toBeNull();
  expect(toPublicJob(make("백엔드", false))).toBeNull();
  expect(toPublicJob(make("데이터 엔지니어"))?.category).toBe("data");
  expect(
    toPublicJob({ ...make("백엔드"), skillCategories: [] })?.skillCategories,
  ).toEqual([]);
  expect(
    toPublicJob({ ...make("백엔드"), skillCategories: ["L", "B"] })
      ?.skillCategories,
  ).toEqual(["L", "B"]);
  expect(
    toPublicJob({ ...make("백엔드"), skillCategories: null })?.skillCategories,
  ).toBeNull();
});

test("공개 상세는 다른 공고 번호의 백엔드 응답을 반환하지 않는다", async () => {
  const { backendJob } = await import("@/lib/server/backend-jobs");
  const { mock } = await import("node:test");
  const originalBase = process.env.BACKEND_URL;
  const originalDb = process.env.CAREER_PROFILE_DATABASE_URL;
  process.env.BACKEND_URL = "http://synthetic.invalid";
  delete process.env.CAREER_PROFILE_DATABASE_URL;
  const fetch = mock.method(globalThis, "fetch", async () =>
    Response.json(detail),
  );
  try {
    expect(await backendJob(37)).toBeNull();
    expect(fetch.mock.callCount()).toBe(1);
  } finally {
    fetch.mock.restore();
    if (originalBase === undefined) delete process.env.BACKEND_URL;
    else process.env.BACKEND_URL = originalBase;
    if (originalDb !== undefined)
      process.env.CAREER_PROFILE_DATABASE_URL = originalDb;
  }
});
