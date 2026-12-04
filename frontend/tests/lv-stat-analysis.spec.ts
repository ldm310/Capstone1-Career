import {
  expect,
  request,
  test,
  type APIRequestContext,
  type APIResponse,
  type Locator,
  type Page,
} from "@playwright/test";
import { createHash, randomUUID } from "node:crypto";
import { mkdir, readdir, readFile, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { demoAccount } from "@/lib/server/demo-account";
import examples from "@/mock/reviewed-keyword-examples.json";
import type { LvAnyProfile, LvJob, LvPhase2, LvProfile } from "@/types/lv-stat";
import type { PostingLevels } from "@/types/posting-level";
import { expectedMemberProfile, key, v2Profile } from "./fixtures/lv-stat-v2";

// GitHub 계정 LV 분석 요청 API(/api/lv-stat/analysis)를 dev 서버로 시험한다. 로그인은 다른 e2e 시험처럼
// /api/account 가입·로그인이다. 분석 작업자는 돌지 않는다(요청은 queued로 남고 GitHub에 가지 않는다).
// 작업자가 쓰는 파일(끝난 요청·분석 결과)은 이 시험이 작업자 대신 둔다. 그래서 dev 서버와 같은 환경 변수
// (CAREER_DATA_DIR·CAREER_PROFILE_NAMESPACE)로 돌린다. CI=1이면 playwright가 이 환경으로 서버를 새로 띄운다.

const route = "/api/lv-stat/analysis";
const urlHelp = "GitHub 계정 주소를 넣어 주세요. 예: https://github.com/아이디";
const valid = { url: "https://github.com/synthetic-user" };
const noStore = "private, no-store";
const uuid =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
// lib/server/lv-stat.ts의 lvDataDir, notices.ts의 profileNamespace와 같은 기준(CONTRACT.md의 폴더).
const namespace = process.env.CAREER_PROFILE_NAMESPACE || "local-review";
const dataDir = path.join(
  process.env.CAREER_DATA_DIR || path.join(process.cwd(), ".career-data"),
  "lv-stat",
);
const jobsDir = path.join(dataDir, "jobs");
// CONTRACT: sha256(namespace + ":" + subjectId)의 16진수 앞 32자.
const profileKey = (subjectId: string) =>
  createHash("sha256")
    .update(`${namespace}:${subjectId}`)
    .digest("hex")
    .slice(0, 32);

// 응답 하나를 비교하기 쉬운 모양으로. JSON이 아니면(없는 route의 404 화면 등) 본문 대신 표시만 둔다.
async function answer(response: APIResponse) {
  return {
    status: response.status(),
    cacheControl: response.headers()["cache-control"],
    body: await response.json().catch(() => "(JSON 아님)"),
  };
}
const refused = (status: number, error: unknown) => ({
  status,
  cacheControl: noStore,
  body: { error },
});
const found = (body: unknown) => ({ status: 200, cacheControl: noStore, body });
const nothing = found({ job: null, profile: null });

// 작업자가 쓴 분석 결과(CONTRACT.md 모양, 합성 값). 화면 시험도 같은 값을 쓴다. jobId는 그 결과를 낸 요청이다.
function syntheticProfile(
  subjectId: string,
  jobId: string = randomUUID(),
): LvProfile {
  return {
    schema: "lv-stat-profile/1",
    method: "lv-stat-s2-20261127",
    labels: ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"],
    namespace,
    subjectId,
    login: "synthetic-user",
    jobId,
    analyzedAt: "2026-11-28T00:05:00.000Z",
    repos: { found: 2, analyzed: 1, failed: 1, notes: ["합성 메모"] },
    categories: {
      L: {
        name: "프로그래밍 활용",
        lv: 2.5,
        unknown: 0,
        languages: { Java: 2.5, Python: 1.0 },
        best: "Java",
      },
      O: { name: "운영 배포", lv: 1.0, unknown: 0 },
      B: { name: "백엔드 개발", lv: 2.0, unknown: 1 },
      E: { name: "데이터 엔지니어", lv: 0, unknown: 0 },
      D: { name: "데이터베이스", lv: 1.5, unknown: 0 },
      F: { name: "프론트엔드 앱", lv: null, unknown: 2 },
      A: { name: "AI 기술", lv: 0, unknown: 0 },
    },
  };
}

test.describe("analysis API", () => {
  let contexts: APIRequestContext[] = [];
  // 시험이 만들거나 둔 파일. 시험마다 지운다(남은 queued 요청이 다음 실행의 전체 대기 상한 20건을 채우지 않게).
  let files: string[] = [];

  test.afterEach(async () => {
    await Promise.all(contexts.map((context) => context.dispose()));
    await Promise.all(files.map((file) => rm(file, { force: true })));
    contexts = [];
    files = [];
  });

  // 쿠키를 따로 가진 방문자 하나.
  async function visitor(baseURL: string) {
    const api = await request.newContext({ baseURL });
    contexts.push(api);
    return api;
  }

  // 새 회원으로 가입한 방문자와 그 회원 id.
  async function signUp(baseURL: string) {
    const api = await visitor(baseURL);
    const response = await api.post("/api/account", {
      headers: { Origin: baseURL },
      data: {
        action: "register",
        email: `lv-analysis-${randomUUID()}@example.test`,
        password: "Career-test-2026!",
        name: "분석 시험",
      },
    });
    expect(response.ok()).toBe(true);
    return { api, id: (await response.json()).user.id as string };
  }

  // 분석 요청. origin이 없으면 Origin 머리글 없이 보낸다. 202로 만든 요청 파일은 시험 뒤에 지운다.
  async function post(api: APIRequestContext, data: unknown, origin?: string) {
    const response = await api.post(route, {
      headers: origin === undefined ? {} : { Origin: origin },
      data,
    });
    const id = (await response.json().catch(() => null))?.job?.id;
    if (typeof id === "string" && uuid.test(id))
      files.push(path.join(jobsDir, `${id}.json`));
    return response;
  }

  // 작업자처럼 파일을 둔다.
  async function plant(dir: string, name: string, text: string, mode = 0o600) {
    await mkdir(dir, { recursive: true, mode: 0o700 });
    const file = path.join(dir, name);
    files.push(file);
    await writeFile(file, text, { mode });
  }

  // 작업자가 끝낸 요청(CONTRACT.md 모양). 끝난 요청은 작업자가 다시 집지 않는다.
  async function finishedJob(subjectId: string) {
    const job = {
      id: randomUUID(),
      namespace,
      subjectId,
      login: "synthetic-user",
      input: "https://github.com/synthetic-user",
      status: "done",
      createdAt: "2026-11-28T00:00:00.000Z",
      stage: "끝",
      progress: { done: 1, total: 1 },
      startedAt: "2026-11-28T00:00:01.000Z",
      finishedAt: "2026-11-28T00:05:00.000Z",
      profileKey: profileKey(subjectId),
    };
    await plant(jobsDir, `${job.id}.json`, JSON.stringify(job));
    return job;
  }

  // 작업자가 쓴 분석 결과(CONTRACT.md 모양, 합성 값).
  async function analyzed(subjectId: string, jobId?: string) {
    const profile = syntheticProfile(subjectId, jobId);
    await plant(
      path.join(dataDir, "profiles"),
      `${profileKey(subjectId)}.json`,
      JSON.stringify(profile),
    );
    return profile;
  }

  test("signed-out visitors and guests get 401 for POST and GET", async ({
    baseURL,
  }) => {
    const api = await visitor(baseURL!);
    for (const guest of [false, true]) {
      if (guest)
        expect(
          (
            await api.post("/api/guest", { headers: { Origin: baseURL! } })
          ).ok(),
        ).toBe(true);
      expect(await answer(await post(api, valid, baseURL))).toEqual(
        refused(401, expect.any(String)),
      );
      expect(await answer(await api.get(route))).toEqual(
        refused(401, expect.any(String)),
      );
    }
  });

  test("a POST from another site or without an origin is refused with 403", async ({
    baseURL,
  }) => {
    const { api } = await signUp(baseURL!);
    for (const origin of ["https://untrusted.example", "null", undefined])
      expect(await answer(await post(api, valid, origin))).toEqual(
        refused(403, "요청 출처를 확인할 수 없습니다."),
      );
    expect(await answer(await api.get(route))).toEqual(nothing);
  });

  test("an address that is not a GitHub account gets 400 with an example", async ({
    baseURL,
  }) => {
    const { api } = await signUp(baseURL!);
    for (const data of [
      { url: "https://gitlab.com/synthetic-user" },
      { url: "https://github.com/synthetic-user/synthetic-repo" },
      { url: "https://github.com/synthetic-user\n" },
      {},
      { url: 42 },
      "not json",
    ])
      expect(await answer(await post(api, data, baseURL))).toEqual(
        refused(400, urlHelp),
      );
    expect(await answer(await api.get(route))).toEqual(nothing);
  });

  test("a member's request is queued with the canonical account address, GET returns it, and a second request is 409", async ({
    baseURL,
  }) => {
    const { api, id } = await signUp(baseURL!);
    const posted = await answer(
      await post(
        api,
        { url: "  HTTPS://WWW.GITHUB.COM/Synthetic-User/?tab=repositories  " },
        baseURL,
      ),
    );
    expect(posted).toEqual({
      status: 202,
      cacheControl: noStore,
      body: {
        job: {
          id: expect.stringMatching(uuid),
          namespace,
          subjectId: id,
          login: "Synthetic-User",
          input: "https://github.com/Synthetic-User",
          status: "queued",
          createdAt: expect.any(String),
        },
      },
    });
    const { job } = posted.body;
    expect(await answer(await api.get(route))).toEqual(
      found({ job, profile: null }),
    );
    expect(await answer(await post(api, valid, baseURL))).toEqual(
      refused(409, "이미 분석 중이에요. 끝나면 다시 시도해 주세요."),
    );
    expect(await answer(await api.get(route))).toEqual(
      found({ job, profile: null }),
    );
  });

  test("another member's GET has no one else's job, even when asked by id", async ({
    baseURL,
  }) => {
    const first = await signUp(baseURL!);
    const own = (await answer(await post(first.api, valid, baseURL))).body.job;
    expect(own).toMatchObject({ subjectId: first.id, status: "queued" });
    const second = await signUp(baseURL!);
    for (const query of [
      "",
      `?subjectId=${first.id}&userId=${first.id}&jobId=${own.id}`,
    ])
      expect(await answer(await second.api.get(route + query))).toEqual(
        nothing,
      );
    const theirs = await answer(await post(second.api, valid, baseURL));
    expect(theirs.status).toBe(202);
    expect(theirs.body.job.subjectId).toBe(second.id);
    expect(await answer(await first.api.get(route))).toEqual(
      found({ job: own, profile: null }),
    );
  });

  test("the seventh POST within 15 minutes is 429, counted per member", async ({
    baseURL,
  }) => {
    const { api } = await signUp(baseURL!);
    for (let attempt = 1; attempt <= 6; attempt++)
      expect((await post(api, { url: "not a url" }, baseURL)).status()).toBe(
        400,
      );
    expect(await answer(await post(api, valid, baseURL))).toEqual(
      refused(429, "요청이 많습니다. 15분 후 다시 시도해 주세요."),
    );
    expect(await answer(await api.get(route))).toEqual(nothing);
    const other = await signUp(baseURL!);
    expect((await post(other.api, valid, baseURL)).status()).toBe(202);
  });

  test("GET returns the finished job and the member summary of the worker profile", async ({
    baseURL,
  }) => {
    const { api, id } = await signUp(baseURL!);
    const job = await finishedJob(id);
    const profile = await analyzed(id);
    expect(await answer(await api.get(route))).toEqual(
      found({ job, profile: expectedMemberProfile(profile) }),
    );
  });

  test("the comparison tab resumes queued and running GitHub analysis", async ({
    baseURL,
    page,
  }) => {
    const { api } = await signUp(baseURL!);
    const queued = await post(api, valid, baseURL);
    expect(queued.status()).toBe(202);
    const { job } = (await queued.json()) as { job: LvJob };
    await page.context().addCookies((await api.storageState()).cookies);
    await page.goto("/analysis");
    const githubInput = page.getByLabel("GitHub 개인 계정 URL");
    const pdfInput = page.getByLabel("PDF 이력서 추가");
    await expect(githubInput).toBeVisible();
    await page
      .getByRole("navigation", { name: "주 메뉴" })
      .getByRole("link", { name: "역량 비교" })
      .click();
    await expect(page).toHaveURL(baseURL + "/comparison", { timeout: 20_000 });
    await expect(
      page.getByRole("list", { name: "GitHub 분석 단계" }),
    ).toBeVisible();
    await expect(githubInput).toHaveCount(0);
    await expect(pdfInput).toHaveCount(0);

    const running: LvJob = {
      ...job,
      status: "running",
      stage: "색인",
      progress: { done: 1, total: 2 },
    };
    await writeFile(path.join(jobsDir, `${job.id}.json`), JSON.stringify(running));
    await page.reload();
    await expect(
      page.getByRole("progressbar", { name: "기여 코드 확인" }),
    ).toHaveAttribute("aria-valuenow", "50");
    await expect(githubInput).toHaveCount(0);
    await expect(pdfInput).toHaveCount(0);
  });

  test("the comparison tab opens saved GitHub results without the registration forms", async ({
    baseURL,
    page,
  }) => {
    const { api, id } = await signUp(baseURL!);
    const job = await finishedJob(id);
    await analyzed(id, job.id);
    await page.context().addCookies((await api.storageState()).cookies);
    await page.goto("/comparison");
    const result = page.getByRole("region", { name: "분석 결과" });
    await expect(result.locator("[data-analysis-axis]")).toHaveCount(7);
    await expect(page.getByLabel("GitHub 개인 계정 URL")).toHaveCount(0);
    await expect(page.getByLabel("PDF 이력서 추가")).toHaveCount(0);

    const home = result.getByRole("link", { name: "홈 화면 가기" });
    await expect(home).toHaveAttribute("href", "/");
    await home.click();
    await expect(page).toHaveURL(baseURL + "/");
    await page.getByRole("button", { name: "Career 홈페이지 열기" }).click();
    await page
      .getByRole("banner")
      .getByRole("link", { name: "분석하기" })
      .click();
    await expect(page).toHaveURL(baseURL + "/analysis");
    await expect(page.getByLabel("GitHub 개인 계정 URL")).toBeEditable();
    await expect(page.getByLabel("PDF 이력서 추가")).toBeEnabled();
    await page.reload();
    await expect(page.getByLabel("PDF 이력서 추가")).toBeEnabled();
    await page
      .getByRole("navigation", { name: "주 메뉴" })
      .getByRole("link", { name: "역량 비교" })
      .click();
    await expect(result).toBeVisible();
    await expect(page.getByLabel("PDF 이력서 추가")).toHaveCount(0);
  });

  test("the comparison tab opens a saved PDF-only result after leaving analysis", async ({
    baseURL,
    page,
  }) => {
    const { api } = await signUp(baseURL!);
    const uploaded = await api.post("/api/documents", {
      headers: { Origin: baseURL! },
      multipart: {
        file: {
          name: "test-resume.pdf",
          mimeType: "application/pdf",
          buffer: await readFile("public/downloads/career-resume-template.pdf"),
        },
        source: "cv",
      },
    });
    expect(uploaded.ok()).toBe(true);
    await page.context().addCookies((await api.storageState()).cookies);
    await page.goto("/comparison");
    await expect(
      page.getByRole("heading", { name: "PDF 분석 완료" }),
    ).toBeVisible();
    await expect(
      page.getByRole("link", { name: "홈 화면 가기" }),
    ).toHaveAttribute("href", "/");
    await expect(page.getByLabel("PDF 이력서 추가")).toHaveCount(0);
    await expect(page.getByLabel("GitHub 개인 계정 URL")).toHaveCount(0);
  });

  test("only the owner can delete a queued or running GitHub registration", async ({
    baseURL,
  }) => {
    const owner = await signUp(baseURL!);
    const other = await signUp(baseURL!);
    const { job } = await (await post(owner.api, valid, baseURL)).json();
    const data = { analysisId: job.id };
    const headers = { Origin: baseURL! };
    expect((await owner.api.delete(route, { data })).status()).toBe(403);
    expect(
      (await (await visitor(baseURL!)).delete(route, { headers, data })).status(),
    ).toBe(401);
    expect(
      (await other.api.delete(route, { headers, data })).status(),
    ).toBe(409);
    files.push(path.join(dataDir, "deleted", `${profileKey(owner.id)}.json`));
    expect((await owner.api.delete(route, { headers, data })).status()).toBe(200);
    expect(await answer(await owner.api.get(route))).toEqual(nothing);
    const running = (await (await post(owner.api, valid, baseURL)).json()).job;
    await plant(
      jobsDir,
      `${running.id}.json`,
      JSON.stringify({ ...running, status: "running" }),
    );
    expect(
      (await owner.api.delete(route, { headers, data: { analysisId: running.id } })).status(),
    ).toBe(200);
    expect(await answer(await owner.api.get(route))).toEqual(nothing);
  });

  test("a member can delete a finished GitHub link and result without restoring an older link", async ({
    baseURL,
    page,
  }) => {
    const { api, id } = await signUp(baseURL!);
    const older = await finishedJob(id);
    const current = {
      ...older,
      id: randomUUID(),
      createdAt: "2026-11-29T00:00:00.000Z",
      finishedAt: "2026-11-29T00:05:00.000Z",
    };
    await plant(jobsDir, `${current.id}.json`, JSON.stringify(current));
    await analyzed(id, current.id);
    files.push(path.join(dataDir, "deleted", `${profileKey(id)}.json`));
    const headers = { Origin: baseURL! };
    expect(
      (await api.delete(route, { headers, data: { analysisId: older.id } })).status(),
    ).toBe(409);
    await page.context().addCookies((await api.storageState()).cookies);
    await page.goto("/analysis?view=progress");
    await expect(
      page.getByRole("heading", { name: "분석 결과", exact: true }),
    ).toBeVisible();
    page.once("dialog", (dialog) => dialog.dismiss());
    const button = page.getByRole("button", { name: "GitHub 링크 삭제" });
    await button.click();
    await expect(page.locator(".github-lv-summary")).toBeVisible();
    page.once("dialog", (dialog) => dialog.accept());
    await button.click();
    await expect(page).toHaveURL(baseURL + "/analysis");
    await expect(page.getByLabel("GitHub 개인 계정 URL")).toHaveValue("");
    await expect(page.locator(".github-lv-summary")).toHaveCount(0);
    expect(await answer(await api.get(route))).toEqual(nothing);
    expect(await (await api.get("/api/lv-stat/evidence")).json()).toEqual({
      evidence: null,
    });
    await expect(
      readFile(path.join(jobsDir, `${current.id}.json`)),
    ).rejects.toHaveProperty("code", "ENOENT");
    await expect(
      readFile(path.join(dataDir, "profiles", `${profileKey(id)}.json`)),
    ).rejects.toHaveProperty("code", "ENOENT");
    expect(
      await answer(
        await api.delete(route, { headers, data: { analysisId: current.id } }),
      ),
    ).toEqual(nothing);
    expect(
      (await post(api, { url: "https://github.com/different-user" }, baseURL)).status(),
    ).toBe(202);
    expect((await (await api.get(route)).json()).job.login).toBe("different-user");
  });

  test("완료 카드 오른쪽 아래에서 개인 근거 일곱 탭을 열고 분석 결과로 돌아온다", async ({
    baseURL,
    page,
  }, info) => {
    const { api, id } = await signUp(baseURL!);
    const job = await finishedJob(id);
    await analyzed(id, job.id);
    await page.context().addCookies((await api.storageState()).cookies);
    await page.goto("/analysis");
    const card = page.locator(".github-lv-summary");
    const link = card.getByRole("link", { name: "역량 근거", exact: true });
    await expect(card.getByRole("listitem")).toHaveCount(7);
    await expect(card.locator('[data-analysis-axis="L"] tspan')).toHaveText([
      "프로그래밍",
      "언어 활용",
    ]);
    await expect(card.getByRole("listitem").first()).toContainText(
      "프로그래밍 언어 활용",
    );
    await expect(card.locator('[data-analysis-point="L"] title')).toContainText(
      "프로그래밍 언어 활용",
    );
    await expect(link).toHaveAttribute("href", "/analysis/evidence");
    for (const width of [1440, 390, 320]) {
      await page.setViewportSize({ width, height: 900 });
      const grid = (await card.getByRole("list").boundingBox())!;
      const button = (await link.boundingBox())!;
      expect(button.y).toBeGreaterThanOrEqual(grid.y + grid.height);
      expect(
        Math.abs(button.x + button.width - (grid.x + grid.width)),
      ).toBeLessThan(2);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
      await card.screenshot({
        path: info.outputPath(`analysis-${width}.png`),
        style: "nextjs-portal { display: none; }",
      });
    }
    await link.click();
    await expect(page).toHaveURL(baseURL + "/analysis/evidence");
    await expect(page.getByRole("tab")).toHaveCount(7);
    await expect(
      page.getByRole("tab", { name: "프로그래밍 언어 활용", exact: true }),
    ).toBeVisible();
    const back = page.getByRole("link", { name: "분석 결과로" });
    await expect(back).toHaveAttribute("href", "/analysis");
    await back.click();
    await expect(page).toHaveURL(baseURL + "/analysis");
    await expect(link).toBeVisible();
  });

  test("the shared demo account can neither request nor read an analysis", async ({
    baseURL,
  }) => {
    const demo = await visitor(baseURL!);
    const login = await demo.post("/api/account", {
      headers: { Origin: baseURL! },
      data: {
        action: "login",
        email: demoAccount.email,
        password: demoAccount.password,
      },
    });
    expect(login.ok()).toBe(true);
    const demoId = (await login.json()).user.id as string;
    await finishedJob(demoId);
    await analyzed(demoId);
    expect(await answer(await demo.get(route))).toEqual(nothing);
    const before = (await readdir(jobsDir)).sort();
    expect(await answer(await post(demo, valid, baseURL))).toEqual(
      refused(403, "데모 계정은 GitHub 분석을 할 수 없어요."),
    );
    expect((await readdir(jobsDir)).sort()).toEqual(before);
  });

  test("a job file the server cannot read gives 500 without the file path", async ({
    baseURL,
  }) => {
    test.skip(process.getuid?.() === 0, "root는 권한 없는 파일도 읽는다");
    const { api } = await signUp(baseURL!);
    await plant(jobsDir, `${randomUUID()}.json`, "{}", 0o000);
    for (const response of [
      await post(api, valid, baseURL),
      await api.get(route),
    ]) {
      const { status, cacheControl, body } = await answer(response);
      expect({ status, cacheControl }).toEqual({
        status: 500,
        cacheControl: noStore,
      });
      expect(body.error).toMatch(/[가-힣]/);
      expect(body.error).not.toContain(jobsDir);
      expect(body.error).not.toContain("EACCES");
    }
  });
});

// 분석 화면(/analysis의 새 칸)과 공고 상세의 레이더 차트. API는 page.route로 흉내 낸다(서버의 작업자·GitHub에
// 가지 않는다). 진행 중에 5초마다 읽는 것은 page.clock으로 시간을 넘겨 본다. 시계는 페이지가 다 뜬 뒤에 멈춘다
// (playwright 안내대로, 뜨는 동안의 타이머는 그대로 돈다).
test.describe("analysis screen", () => {
  const title = "GitHub 계정 등록";
  const guide =
    "GitHub에서 확인되는 모든 공개 프로젝트에서 본인이 기여한 코드를 분석해요.";
  const internalDetails =
    /2단계 규칙|LLM 보충 끔|제안 기준|본인 확인 안 됨|모름|다시 분석하면 기술별 역량|기술별 계산 중|시간 상한에 닿아 일부 기술|새로 고치면 다시 확인/;
  const address = "https://github.com/synthetic-user";
  const loaded = new Date("2026-11-28T09:00:00+09:00");
  const paused = new Date("2026-11-28T09:10:00+09:00");
  const summary = [
    "프로그래밍 언어 활용 LV 2.5",
    "운영 배포 LV 1.0",
    "백엔드 개발 LV 2.0",
    "데이터 엔지니어 LV 0.0",
    "데이터베이스 LV 1.5",
    "프론트엔드 앱 판정 불가",
    "AI 기술 LV 0.0",
  ];
  type Reply = { status: number; json: unknown };
  // 본문 글을 그대로 주는 답(JSON이 아닌 답을 흉내 낼 때).
  type Raw = { status: number; body: string; contentType: string };
  // GET 답으로 "lost"를 두면 답하지 않고 연결을 끊는다(fetch가 실패한다).
  type Answer = Reply | Raw | "lost";
  // 200인데 JSON이 아닌 답(앞단 프록시가 준 HTML 쪽 같은 것, 합성).
  const notJson: Raw = {
    status: 200,
    body: "<html>합성 프록시 쪽</html>",
    contentType: "text/html",
  };

  // 화면 시험의 요청 id. 끝난 요청의 결과(profile.jobId)는 이 id다(작업자가 쓰는 그대로).
  const screenJobId = "00000000-0000-4000-8000-000000000012";
  function job(fields: Partial<LvJob>): LvJob {
    return {
      id: screenJobId,
      namespace,
      subjectId: "screen-member",
      login: "synthetic-user",
      input: address,
      status: "queued",
      createdAt: "2026-11-28T00:00:00.000Z",
      ...fields,
    };
  }
  const reading = (
    fields: Partial<LvJob>,
    profile:
      LvAnyProfile | ReturnType<typeof expectedMemberProfile> | null = null,
  ) => ({
    status: 200,
    json: { job: job(fields), profile },
  });

  // 기존 분석 흐름(AnalysisFlow)과 머리글이 묻는 계정. 화면 칸 자체는 /api/lv-stat/analysis의 401로 로그인을 안다.
  async function account(page: Page, member: boolean) {
    await page.route("**/api/account", (route) =>
      route.fulfill({
        json: {
          user: member ? { id: "screen-member", name: "화면 시험" } : null,
          guest: false,
        },
      }),
    );
  }

  // /api/lv-stat/analysis 흉내. GET·POST마다 지금 정해 둔 답을 주고, 읽은 횟수(끊은 GET 포함)와 보낸 본문을 센다.
  async function analysisApi(page: Page) {
    const calls = { get: 0, posts: [] as unknown[], receipts: [] as string[] };
    let get: Answer = { status: 200, json: { job: null, profile: null } };
    let post: Answer = { status: 202, json: { job: job({}) } };
    await page.route("**/api/lv-stat/analysis", (route) => {
      const sent = route.request();
      if (sent.method() === "POST") {
        calls.posts.push(sent.postDataJSON());
        calls.receipts.push(sent.headers()["x-analysis-request-id"]);
        return post === "lost"
          ? route.abort("connectionreset")
          : route.fulfill(post);
      }
      calls.get++;
      return get === "lost"
        ? route.abort("connectionrefused")
        : route.fulfill(get);
    });
    return {
      calls,
      answerGet: (reply: Answer) => void (get = reply),
      answerPost: (reply: Answer) => void (post = reply),
    };
  }

  // 시간을 넘긴 뒤 읽기 요청이 생겼다면 route까지 닿을 틈을 준다(없어야 하는 요청을 셀 때).
  async function settle(page: Page) {
    await page.waitForTimeout(500);
  }
  // 시간을 5초씩 1분 넘긴다. 매번 settle로 틈을 주므로, 그사이 읽기가 잡혔다면 그 요청도 센다(더 읽지 않는지 볼 때).
  const runFor60s = async (page: Page) => {
    for (let step = 0; step < 12; step++) {
      await page.clock.runFor(5000);
      await settle(page);
    }
  };

  test("signed-out visitors see the login prompt instead of the form, inside the materials screen", async ({
    page,
  }) => {
    await account(page, false);
    const api = await analysisApi(page);
    api.answerGet({ status: 401, json: { error: "로그인이 필요합니다." } });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    await expect(block.getByRole("heading", { level: 2 })).toHaveText(title);
    await expect(block).toContainText("GitHub 계정은 1개만 등록할 수 있어요.");
    await expect(block).toContainText(guide);
    await expect(block.getByText("로그인이 필요합니다.")).toBeVisible();
    await expect(page.getByRole("link", { name: "역량 근거" })).toHaveCount(0);
    await expect(
      block.getByRole("link", { name: "로그인, 회원가입" }),
    ).toHaveAttribute("href", "/sign-in?next=%2Fanalysis");
    await expect(
      block.getByPlaceholder("https://github.com/아이디"),
    ).toHaveCount(0);
    await expect(
      block.getByRole("button", { name: "GitHub 등록", exact: true }),
    ).toHaveCount(0);
    await expect(
      page.locator(".analysis-flow .github-lv-analysis"),
    ).toHaveCount(1);
    expect(api.calls.posts).toEqual([]);
  });

  test("the block is not drawn before the first read answers, nor when the API answers 404 (switch off)", async ({
    page,
  }) => {
    // 스테이징 스위치가 꺼진 서버(운영)는 분석 API가 404다. 첫 GET 답을 잡아 두고, 답하기 전에도 404로 답한 뒤에도
    // 칸이 없는지 본다(운영에서 칸이 잠깐 보였다 사라지지 않게).
    await account(page, true);
    let answer: (reply: Reply) => void = () => {};
    const held = new Promise<Reply>((resolve) => (answer = resolve));
    let gets = 0;
    await page.route("**/api/lv-stat/analysis", async (route) => {
      gets++;
      await route.fulfill(await held);
    });
    await page.clock.install({ time: loaded });
    await page.goto("/analysis");
    await expect(page.locator(".analysis-flow")).toBeVisible();
    await expect.poll(() => gets).toBeGreaterThan(0);
    await expect(page.locator(".github-lv-analysis")).toHaveCount(0);
    await expect(page.getByText(title)).toHaveCount(0);
    answer({ status: 404, json: { error: "GitHub 분석을 쓸 수 없어요." } });
    await settle(page);
    await expect(page.locator(".github-lv-analysis")).toHaveCount(0);
    await expect(page.getByText("GitHub 분석을 쓸 수 없어요.")).toHaveCount(0);
    await expect(page.getByRole("link", { name: "역량 근거" })).toHaveCount(0);
    await page.clock.pauseAt(paused);
    const first = gets;
    await page.clock.runFor(30000);
    await settle(page);
    expect(gets).toBe(first);
    await expect(page.locator(".analysis-flow")).toBeVisible();
  });

  test("a member starts an analysis, sees the stage every 5 seconds, then the summary, and reading stops", async ({
    page,
  }) => {
    await account(page, true);
    const api = await analysisApi(page);
    await page.clock.install({ time: loaded });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    const start = block.getByRole("button", { name: "GitHub 등록", exact: true });
    const status = page.getByRole("list", { name: "GitHub 분석 단계" });
    await expect(block).toContainText(guide);
    await expect(page.getByRole("link", { name: "역량 근거" })).toHaveCount(0);
    await block.getByPlaceholder("https://github.com/아이디").fill(address);
    await expect(start).toBeEnabled();
    await page.clock.pauseAt(paused);
    const first = api.calls.get;
    expect(first).toBeGreaterThan(0);

    await start.click();
    const begin = page.getByRole("button", { name: "분석 시작", exact: true });
    await expect(begin).toBeEnabled();
    expect(api.calls.posts).toEqual([{ url: address }]);
    await expect(
      block.getByRole("button", { name: "등록 완료", exact: true }),
    ).toBeDisabled();
    await expect(block.getByRole("listitem")).toHaveCount(0);
    await expect(block.getByRole("status")).toHaveCount(0);
    await begin.click();
    await expect(status).toContainText("대기");

    api.answerGet(
      reading({
        status: "running",
        stage: "레포 받기",
        progress: { done: 2, total: 5 },
      }),
    );
    await page.clock.runFor(4900);
    await settle(page);
    expect(api.calls.get).toBe(first);
    await page.clock.runFor(100);
    await expect(status.getByRole("progressbar", { name: "코드 받기" })).toHaveAttribute("aria-valuenow", "40");
    await expect(page.getByRole("link", { name: "역량 근거" })).toHaveCount(0);
    expect(api.calls.get).toBe(first + 1);

    api.answerGet(
      reading(
        {
          status: "done",
          stage: "끝",
          progress: { done: 5, total: 5 },
          profileKey: profileKey("screen-member"),
        },
        syntheticProfile("screen-member", screenJobId),
      ),
    );
    await page.clock.runFor(5000);
    const result = page.locator(".analysis-run-view");
    await expect(result.locator(".github-lv-summary").getByRole("listitem")).toHaveText(summary);
    await expect(result).not.toContainText(internalDetails);
    await expect(status).toHaveCount(0);
    expect(api.calls.get).toBe(first + 2);

    await page.clock.runFor(30000);
    await settle(page);
    expect(api.calls.get).toBe(first + 2);
  });

  // 회원이 /analysis를 열고 주소를 넣어 분석 시작을 누를 수 있게 된 뒤 시계를 멈춘다. first는 그때까지 읽은 수다.
  async function started(page: Page) {
    await account(page, true);
    const api = await analysisApi(page);
    await page.clock.install({ time: loaded });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    const start = block.getByRole("button", { name: "GitHub 등록", exact: true });
    await block.getByPlaceholder("https://github.com/아이디").fill(address);
    await expect(start).toBeEnabled();
    await page.clock.pauseAt(paused);
    const first = api.calls.get;
    // 5초마다 한 번 읽는다: 시간을 넘기고 first + count번째 읽기가 닿기를 기다린 뒤, 다음 차례를 잡을 틈을 준다.
    const readAgain = async (count: number) => {
      await page.clock.runFor(5000);
      await expect.poll(() => api.calls.get).toBe(first + count);
      await settle(page);
    };
    return { api, block, start, first, readAgain };
  }

  async function submitQueued(start: Locator, block: Locator) {
    await start.click();
    // POST가 접수되고 조회 타이머가 설정된 뒤에 가상 시계를 움직인다.
    await expect(block.getByRole("button", { name: "등록 완료", exact: true })).toBeDisabled();
    await expect(block.getByRole("status")).toHaveCount(0);
  }

  test("a reply for a previous job cannot complete the new request even when its own profile matches", async ({
    page,
  }) => {
    const { api, block, start, readAgain } = await started(page);
    await submitQueued(start, block);
    const oldId = "00000000-0000-4000-8000-000000000011";
    api.answerGet(
      reading(
        { id: oldId, status: "done" },
        syntheticProfile("screen-member", oldId),
      ),
    );
    await readAgain(1);
    await expect(block.getByRole("listitem")).toHaveCount(0);
    api.answerGet(
      reading(
        { status: "done" },
        syntheticProfile("screen-member", screenJobId),
      ),
    );
    await readAgain(2);
    await expect(block.getByRole("listitem")).toHaveText(summary);
  });

  // 끝난 요청인데 결과가 그 요청의 것이 아니면(다른 분석의 결과이거나 없음) 아직 끝나지 않은 것으로 보고 같은 간격으로 더 읽는다.
  async function startedThenDone(page: Page, stale: LvAnyProfile | null) {
    const { api, block, start, first, readAgain } = await started(page);
    api.answerGet(reading({ status: "done", stage: "끝" }, stale));
    await submitQueued(start, block);
    return { api, block, first, readAgain };
  }

  test("a done job whose profile arrives on a later read shows that summary and stops reading", async ({
    page,
  }) => {
    const { api, block, first, readAgain } = await startedThenDone(
      page,
      syntheticProfile("screen-member"),
    );
    await readAgain(1);
    await expect(block.getByRole("listitem")).toHaveCount(0); // 다른 분석의 결과는 보이지 않는다
    api.answerGet(
      reading(
        { status: "done", stage: "끝" },
        syntheticProfile("screen-member", screenJobId),
      ),
    );
    await readAgain(2);
    await expect(block.getByRole("listitem")).toHaveText(summary);
    await expect(block.getByRole("alert")).toHaveCount(0);
    await page.clock.runFor(30000);
    await settle(page);
    expect(api.calls.get).toBe(first + 2);
  });

  test("a done job whose profile never arrives is read 3 more times, then the block says the result could not be loaded", async ({
    page,
  }) => {
    const { api, block, first, readAgain } = await startedThenDone(page, null);
    for (let count = 1; count <= 4; count++) {
      await readAgain(count);
      if (count < 4) await expect(block.getByRole("alert")).toHaveCount(0);
    }
    await expect(block.getByRole("alert")).toHaveText(
      "분석 결과를 불러오지 못했어요.",
    );
    await expect(block.getByRole("listitem")).toHaveCount(0);
    await page.clock.runFor(30000);
    await settle(page);
    expect(api.calls.get).toBe(first + 4);
  });

  // 결과를 기다리며 다시 읽는 동안 GET이 401·404로 답하면 POST 401처럼 요청과 결과를 비우고 기다림을 바로 끝낸다
  // (CONTRACT '읽는 차례'). 그 밖의 실패는 끝내지 않고 더 읽는 3번 중 하나로 센다(아래 시험). 그 뒤 시간을 1분 넘기며 읽은 수를 센다.
  const waitEnders: {
    answer: Answer;
    what: string;
    then: string;
    check: (page: Page, block: Locator) => Promise<void>;
  }[] = [
    {
      answer: { status: 401, json: { error: "로그인이 필요합니다." } },
      what: "a 401",
      then: "shows the login prompt",
      check: async (_page, block) => {
        await expect(block.getByText("로그인이 필요합니다.")).toBeVisible();
        await expect(
          block.getByRole("link", { name: "로그인, 회원가입" }),
        ).toBeVisible();
        await expect(
          block.getByPlaceholder("https://github.com/아이디"),
        ).toHaveCount(0);
      },
    },
    {
      answer: { status: 404, json: { error: "GitHub 분석을 쓸 수 없어요." } },
      what: "a 404 (switch off)",
      then: "is not drawn",
      check: async (page) => {
        await expect(page.locator(".github-lv-analysis")).toHaveCount(0);
        await expect(page.locator(".analysis-flow")).toBeVisible();
      },
    },
  ];
  for (const { answer, what, then, check } of waitEnders) {
    test(`while a done job waits for its result, ${what} ends the wait: the block ${then} and reading stops`, async ({
      page,
    }) => {
      // done인데 결과는 다른 분석의 것이다: 기다리며 다시 읽는 중. 기다림이 끝나도 그 결과는 보이지 않는다.
      const { api, block, first, readAgain } = await startedThenDone(
        page,
        syntheticProfile("screen-member"),
      );
      await readAgain(1);
      api.answerGet(answer);
      await readAgain(2);
      await runFor60s(page);
      expect(api.calls.get).toBe(first + 2);
      await check(page, block);
      await expect(block.getByRole("listitem")).toHaveCount(0);
    });
  }

  test("while a done job waits for its result, a 500 counts as one of the 3 extra reads: its error shows, reading goes on, and the next read's result shows the summary", async ({
    page,
  }) => {
    const { api, block, first, readAgain } = await startedThenDone(
      page,
      syntheticProfile("screen-member"),
    );
    await readAgain(1);
    api.answerGet({ status: 500, json: { error: "합성 서버 오류" } });
    await readAgain(2);
    await expect(block.getByRole("alert")).toHaveText("합성 서버 오류");
    await expect(block.getByRole("listitem")).toHaveCount(0);
    api.answerGet(
      reading(
        { status: "done", stage: "끝" },
        syntheticProfile("screen-member", screenJobId),
      ),
    );
    await readAgain(3);
    await expect(block.getByRole("listitem")).toHaveText(summary);
    await expect(block.getByRole("alert")).toHaveCount(0);
    await runFor60s(page);
    expect(api.calls.get).toBe(first + 3);
  });

  for (const { answer, what } of [
    { answer: "lost" as const, what: "a lost connection" },
    { answer: notJson, what: "a 200 that is not JSON" },
  ]) {
    test(`while a done job waits for its result, ${what} on every extra read stops reading after 3 more reads and asks to check the connection`, async ({
      page,
    }) => {
      const { api, block, first, readAgain } = await startedThenDone(
        page,
        syntheticProfile("screen-member"),
      );
      await readAgain(1);
      api.answerGet(answer);
      for (let count = 2; count <= 4; count++) await readAgain(count);
      await runFor60s(page);
      expect(api.calls.get).toBe(first + 4);
      await expect(block.getByRole("alert")).toHaveText(
        "연결을 확인해 주세요.",
      );
      await expect(block.getByRole("listitem")).toHaveCount(0);
    });
  }

  test("while a job runs, a 500 shows its error and reading goes on every 5 seconds until an answer clears it", async ({
    page,
  }) => {
    const { api, block, start, first } = await started(page);
    await submitQueued(start, block);
    api.answerGet({ status: 500, json: { error: "합성 서버 오류" } });
    await page.clock.runFor(5000);
    await expect(block.getByRole("alert")).toHaveText("합성 서버 오류");
    await expect(block.getByRole("status")).toHaveCount(0);
    api.answerGet(
      reading({
        status: "running",
        stage: "색인",
        progress: { done: 1, total: 3 },
      }),
    );
    await page.clock.runFor(5000);
    await expect(block.getByRole("status")).toHaveCount(0);
    await expect(block.getByRole("alert")).toHaveCount(0);
    expect(api.calls.get).toBe(first + 2);
  });

  test("while a job runs, a 200 that is not JSON does not break the block: it asks to check the connection and reading goes on", async ({
    page,
  }) => {
    const { api, block, start, first } = await started(page);
    await submitQueued(start, block);
    api.answerGet(notJson);
    await page.clock.runFor(5000);
    await expect(block.getByRole("alert")).toHaveText("연결을 확인해 주세요.");
    await expect(block.getByRole("status")).toHaveCount(0);
    api.answerGet(
      reading({
        status: "running",
        stage: "색인",
        progress: { done: 1, total: 3 },
      }),
    );
    await page.clock.runFor(5000);
    await expect(block.getByRole("status")).toHaveCount(0);
    await expect(block.getByRole("alert")).toHaveCount(0);
    expect(api.calls.get).toBe(first + 2);
  });

  for (const failure of ["lost", { status: 500, json: { error: "합성 조회 오류" } }] as const) {
    test(`recovers initial GET ${typeof failure === "string" ? "offline" : "500"} and follows the same running job`, async ({ page }) => {
      await account(page, true);
      const api = await analysisApi(page);
      api.answerGet(failure);
      await page.clock.install({ time: loaded });
      await page.goto("/analysis");
      const block = page.getByRole("region", { name: title });
      await expect(block.getByRole("alert")).toBeVisible();
      const retry = block.getByRole("button", { name: "상태 다시 확인" });
      await expect(retry).toBeVisible();
      await page.clock.pauseAt(paused);
      // pauseAt이 앞당긴 재조회도 기존 오류로 끝난 뒤 복구시킨다.
      await settle(page);
      api.answerGet(reading({ status: "running", stage: "색인" }));
      if (failure === "lost") await retry.click();
      else await page.clock.runFor(5000);
      await expect(block.getByRole("button", { name: "등록 완료", exact: true })).toBeDisabled();
      await expect(block.getByRole("status")).toHaveCount(0);
      api.answerGet(reading({ status: "done" }, syntheticProfile("screen-member", screenJobId)));
      await page.clock.runFor(5000);
      await expect(block.getByRole("link", { name: "역량 근거" })).toBeVisible();
      expect(api.calls.posts).toEqual([]);
    });
  }

  const busy = "이미 분석 중이에요. 끝나면 다시 시도해 주세요.";
  // 분석 시작이 409(이미 분석 중)로 답하면 그 글을 보이고, 진행 중인 요청을 곧바로 한 번 읽어 따라간다. 글은 읽은 답이
  // 진행 글로 보인 뒤에 본다(그 답이 글을 지우지 않았는지).
  async function followedAfter409(page: Page) {
    const { api, block, start, first, readAgain } = await started(page);
    api.answerPost({ status: 409, json: { error: busy } });
    api.answerGet(
      reading({
        status: "running",
        stage: "레포 받기",
        progress: { done: 1, total: 4 },
      }),
    );
    await start.click();
    await expect(block.getByRole("status")).toHaveCount(0);
    await expect(block.getByRole("alert")).toHaveText(busy);
    await expect(
      block.getByRole("button", { name: "등록 완료", exact: true }),
    ).toBeDisabled();
    expect(api.calls.get).toBe(first + 1);
    return { api, block, first, readAgain };
  }

  for (const { label, post, failedRead } of [
    {
      label: "409 followed by a lost GET",
      post: { status: 409, json: { error: busy } },
      failedRead: "lost",
    },
    {
      label: "409 followed by a 500",
      post: { status: 409, json: { error: busy } },
      failedRead: { status: 500, json: { error: "합성 조회 오류" } },
    },
    {
      label: "lost acknowledgement and a GET without a valid job status",
      post: "lost",
      failedRead: {
        status: 200,
        json: {
          job: { id: screenJobId },
          profile: syntheticProfile("screen-member"),
        },
      },
    },
    {
      label: "lost POST acknowledgement followed by a 500",
      post: "lost",
      failedRead: { status: 500, json: { error: "합성 조회 오류" } },
    },
  ] as const) {
    test(`reconciles a new submission after ${label} without showing the previous finished result`, async ({
      page,
    }) => {
      await account(page, true);
      const api = await analysisApi(page);
      const previousId = "00000000-0000-4000-8000-000000000013";
      const previous = reading(
        { id: previousId, status: "done" },
        syntheticProfile("screen-member", previousId),
      );
      api.answerGet(previous);
      await page.clock.install({ time: loaded });
      await page.goto("/analysis");
      const block = page.getByRole("region", { name: title });
      const evidence = block.getByRole("link", { name: "역량 근거" });
      await expect(evidence).toBeVisible();
      await block.getByPlaceholder("https://github.com/아이디").fill(address);
      await page.clock.pauseAt(paused);
      const first = api.calls.get;
      api.answerPost(post);
      api.answerGet(failedRead);
      await block
        .getByRole("button", { name: "다시 분석", exact: true })
        .click();
      const alert = block.getByRole("alert");
      await expect(alert).toHaveText(
        failedRead !== "lost" && failedRead.status === 500 ? "합성 조회 오류" : "연결을 확인해 주세요.",
      );
      await expect.poll(() => api.calls.get).toBe(first + 1);
      await expect(block.getByRole("status")).toHaveCount(0);
      await expect(evidence).toHaveCount(0);
      api.answerGet(previous);
      await page.clock.runFor(5000);
      await expect.poll(() => api.calls.get).toBe(first + 2);
      await expect(alert).toHaveCount(0);
      await expect(evidence).toHaveCount(0);
      api.answerGet(
        reading(
          {
            status: "running",
            stage: "색인",
            clientRequestId: api.calls.receipts[0],
          },
          previous.json.profile,
        ),
      );
      await page.clock.runFor(5000);
      await expect(block.getByRole("button", { name: "등록 완료", exact: true })).toBeDisabled();
      await expect(block.getByRole("status")).toHaveCount(0);
      await expect(evidence).toHaveCount(0);
      api.answerGet(
        reading(
          { status: "done" },
          syntheticProfile("screen-member", screenJobId),
        ),
      );
      await page.clock.runFor(5000);
      await expect(evidence).toBeVisible();
      await expect(block.getByRole("listitem")).toHaveText(summary);
      expect(api.calls.posts).toEqual([{ url: address }]);
    });
  }

  for (const latest of [
    "previous",
    "empty",
    "expired on POST",
    "expired on GET",
    "other account",
    "same account, other request",
  ] as const) {
    test(`an unacknowledged POST with ${latest} stays unconfirmed and retries only on request`, async ({
      page,
    }) => {
      await account(page, true);
      const api = await analysisApi(page);
      const previousId = "00000000-0000-4000-8000-000000000014";
      const previous = reading(
        { id: previousId, status: "done" },
        syntheticProfile("screen-member", previousId),
      );
      api.answerGet(previous);
      await page.clock.install({ time: loaded });
      await page.goto("/analysis");
      const block = page.getByRole("region", { name: title });
      const evidence = block.getByRole("link", { name: "역량 근거" });
      await expect(evidence).toBeVisible();
      await block.getByPlaceholder("https://github.com/아이디").fill(address);
      await page.clock.pauseAt(paused);
      api.answerPost("lost");
      const otherLogin =
        latest === "other account" ? "synthetic-other" : "synthetic-user";
      const other = reading(
        {
          status: "done",
          login: otherLogin,
          clientRequestId: "00000000-0000-4000-8000-000000000015",
        },
        {
          ...syntheticProfile("screen-member", screenJobId),
          login: otherLogin,
        },
      );
      api.answerGet(
        latest === "previous"
          ? previous
          : latest === "empty"
            ? { status: 200, json: { job: null, profile: null } }
            : other,
      );
      const before = api.calls.get;
      await block
        .getByRole("button", { name: "다시 분석", exact: true })
        .click();
      await expect.poll(() => api.calls.get).toBe(before + 1);
      await expect(evidence).toHaveCount(0);
      for (let completed = 2; completed <= 3; completed++) {
        await settle(page);
        await page.clock.runFor(5000);
        await expect.poll(() => api.calls.get).toBe(before + completed);
        await expect(evidence).toHaveCount(0);
      }
      await expect(block.getByRole("alert")).toContainText(
        "분석 요청의 접수를 확인하지 못했어요.",
      );
      const retry = block.getByRole("button", {
        name: "다시 시도",
        exact: true,
      });
      await expect(retry).toBeEnabled();
      await page.clock.runFor(30000);
      await settle(page);
      expect(api.calls.get).toBe(before + 3);
      expect(api.calls.posts).toHaveLength(1);
      if (latest === "expired on POST" || latest === "expired on GET") {
        const expired = { status: 401, json: { error: "로그인이 필요해요." } };
        api.answerPost(latest === "expired on POST" ? expired : "lost");
        api.answerGet(expired);
        await retry.click();
        await expect(block.getByRole("link", { name: "로그인, 회원가입" })).toBeVisible();
        await expect(block.getByRole("alert")).toHaveCount(0);
        return;
      }
      api.answerPost({ status: 202, json: { job: job({}) } });
      await submitQueued(retry, block);
      expect(api.calls.posts).toEqual([{ url: address }, { url: address }]);
      expect(api.calls.receipts[0]).toMatch(uuid);
      expect(api.calls.receipts[1]).not.toBe(api.calls.receipts[0]);
    });
  }

  test("a 409 shows the API's error and reads the running job at once, then every 5 seconds", async ({
    page,
  }) => {
    const { api, block, first } = await followedAfter409(page);
    api.answerGet(
      reading({
        status: "running",
        stage: "색인",
        progress: { done: 2, total: 4 },
      }),
    );
    await page.clock.runFor(5000);
    await expect(block.getByRole("status")).toHaveCount(0);
    await expect(block.getByRole("alert")).toHaveText(busy);
    expect(api.calls.get).toBe(first + 2);
  });

  test("a 409 whose follow-up read is lost reports the connection error while locating the active request", async ({
    page,
  }) => {
    const { api, block, start, first } = await started(page);
    api.answerPost({ status: 409, json: { error: busy } });
    api.answerGet("lost");
    await start.click();
    await expect(block.getByRole("alert")).toHaveText("연결을 확인해 주세요.");
    await expect(start).toBeDisabled();
    expect(api.calls.get).toBe(first + 1);
    await expect(block.getByRole("status")).toHaveCount(0);
  });

  test("after a 409 the block follows the job to its end: the summary shows, the 409 text goes and reading stops", async ({
    page,
  }) => {
    const { api, block, first } = await followedAfter409(page);
    api.answerGet(
      reading(
        { status: "done", stage: "끝", progress: { done: 4, total: 4 } },
        syntheticProfile("screen-member", screenJobId),
      ),
    );
    await page.clock.runFor(5000);
    await expect(block.getByRole("listitem")).toHaveText(summary);
    await expect(block.getByRole("alert")).toHaveCount(0);
    await expect(block.getByRole("status")).toHaveCount(0);
    await runFor60s(page);
    expect(api.calls.get).toBe(first + 2);
  });

  test("after a 409, a followed job that fails shows the worker's error and 다시 시도 without the 409 text", async ({
    page,
  }) => {
    const { api, block } = await followedAfter409(page);
    api.answerGet(
      reading({ status: "failed", stage: "실패", error: "합성 분석 실패" }),
    );
    await page.clock.runFor(5000);
    await expect(
      block.getByRole("button", { name: "다시 시도", exact: true }),
    ).toBeVisible();
    await expect(block.getByRole("alert")).toHaveText(["합성 분석 실패"]);
  });

  test("after a 409, a failed read while the job runs shows its own error in place of the 409 text, which does not come back", async ({
    page,
  }) => {
    const { api, block, first } = await followedAfter409(page);
    api.answerGet({ status: 500, json: { error: "합성 서버 오류" } });
    await page.clock.runFor(5000);
    await expect(block.getByRole("alert")).toHaveText("합성 서버 오류");
    await expect(block.getByRole("status")).toHaveCount(0);
    api.answerGet(
      reading({
        status: "running",
        stage: "색인",
        progress: { done: 2, total: 4 },
      }),
    );
    await page.clock.runFor(5000);
    await expect(block.getByRole("status")).toHaveCount(0);
    await expect(block.getByRole("alert")).toHaveCount(0);
    expect(api.calls.get).toBe(first + 3);
  });

  test("after a 409, a 401 while the job runs shows the login prompt without the 409 text", async ({
    page,
  }) => {
    const { api, block } = await followedAfter409(page);
    api.answerGet({ status: 401, json: { error: "로그인이 필요합니다." } });
    await page.clock.runFor(5000);
    await expect(
      block.getByRole("link", { name: "로그인, 회원가입" }),
    ).toBeVisible();
    await expect(block.getByRole("alert")).toHaveCount(0);
  });

  test("after a 409, a followed job that is done without its result shows each failed extra read's text, and the last one when reading stops", async ({
    page,
  }) => {
    const { api, block, first, readAgain } = await followedAfter409(page);
    // done인데 결과는 다른 분석의 것이다: 그 요청의 결과를 기다리며 3번 더 읽는다.
    api.answerGet(
      reading(
        { status: "done", stage: "끝" },
        syntheticProfile("screen-member"),
      ),
    );
    await readAgain(2);
    await expect(block.getByRole("alert")).toHaveCount(0);
    api.answerGet(notJson);
    await readAgain(3);
    await expect(block.getByRole("alert")).toHaveText("연결을 확인해 주세요.");
    api.answerGet("lost");
    await readAgain(4);
    await expect(block.getByRole("alert")).toHaveText("연결을 확인해 주세요.");
    api.answerGet({ status: 500, json: { error: "합성 서버 오류" } });
    await readAgain(5);
    await runFor60s(page);
    expect(api.calls.get).toBe(first + 5);
    await expect(block.getByRole("alert")).toHaveText("합성 서버 오류");
    await expect(block.getByRole("listitem")).toHaveCount(0);
  });

  test("a conflict starts looking for the new job even after a previous job was waiting for its result", async ({
    page,
  }) => {
    const { api, block, first, readAgain } = await startedThenDone(
      page,
      syntheticProfile("screen-member"),
    );
    const register = block.getByRole("button", { name: "GitHub 등록", exact: true });
    await readAgain(1);
    await expect(register).toBeDisabled();
    for (let count = 2; count <= 4; count++) await readAgain(count);
    await expect(block.getByRole("alert")).toHaveText("분석 결과를 불러오지 못했어요.");
    const afterResultWait = api.calls.get;
    expect(afterResultWait).toBe(first + 4);
    api.answerPost({ status: 409, json: { error: busy } });
    api.answerGet("lost");
    await register.click();
    await expect.poll(() => api.calls.get).toBe(afterResultWait + 1);
    await expect(block.getByRole("alert")).toHaveText("연결을 확인해 주세요.");
    for (let count = 6; count <= 9; count++) await readAgain(count);
    await expect(block.getByRole("status")).toHaveCount(0);
    await expect(block.getByRole("listitem")).toHaveCount(0);
    api.answerGet(
      reading({
        id: "00000000-0000-4000-8000-000000000017",
        status: "running",
        stage: "계산",
      }),
    );
    await readAgain(10);
    await expect(block.getByRole("status")).toHaveCount(0);
  });

  // 분석 칸의 경쟁자 안내와 2판 결과 표시. 안내 줄은 칸을 그릴 때 늘 있다(로그인 안내와 입력 칸 모두).
  const notice = "지원 완료한 공고에서 내 LV가 경쟁자 평균에 익명으로 반영돼요.";
  test("the block says postings applied to use the result without names, for visitors and members", async ({
    page,
  }) => {
    await account(page, false);
    const api = await analysisApi(page);
    api.answerGet({ status: 401, json: { error: "로그인이 필요합니다." } });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    await expect(
      block.getByRole("link", { name: "로그인, 회원가입" }),
    ).toBeVisible();
    await expect(block).toContainText(notice);
    api.answerGet({ status: 200, json: { job: null, profile: null } });
    await page.reload();
    await expect(
      block.getByPlaceholder("https://github.com/아이디"),
    ).toBeVisible();
    await expect(block).toContainText(notice);
  });

  test("a v1 result shows the measured levels and an unrated category", async ({
    page,
  }) => {
    await account(page, true);
    const api = await analysisApi(page);
    api.answerGet(
      reading(
        { status: "done", stage: "끝" },
        syntheticProfile("screen-member", screenJobId),
      ),
    );
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    await expect(block.getByRole("listitem")).toHaveText(summary);
    await expect(block).not.toContainText(internalDetails);
  });

  // 2판 결과(합성 v2Profile)를 이 화면의 요청(screenJobId)이 낸 것으로 두고 기술별 계산(phase2) 상태만 바꾼다.
  const inPhase2 = (phase2: LvPhase2) =>
    v2Profile("screen-member", (p) => {
      p.jobId = screenJobId;
      p.phase2 = phase2;
    });
  // 분석을 요청하고, 다음 읽기에서 끝난 요청과 아직 2단계(phase2 running)인 2판 결과를 받는다. first는 그 읽기까지 읽은
  // 수다. 시계는 started가 걸린 읽기가 없을 때 멈춘다(pauseAt이 걸린 타이머를 한 번 쏘지 않게).
  async function inPhase2Wait(page: Page) {
    const { api, block, start, first, readAgain } = await started(page);
    await submitQueued(start, block);
    api.answerGet(
      reading({ status: "done", stage: "끝" }, inPhase2("running")),
    );
    await readAgain(1);
    await expect(block.getByRole("listitem")).toHaveCount(7);
    await expect(block).not.toContainText(internalDetails);
    return { api, block, first: first + 1 };
  }

  test("a result still in phase 2 silently refreshes its summary after 30 seconds and stops when done", async ({
    page,
  }) => {
    const { api, block, first } = await inPhase2Wait(page);
    await expect(block.getByRole("listitem")).toHaveCount(7); // 2판 결과도 읽는다
    await expect(block.getByRole("alert")).toHaveCount(0);
    await expect(
      block.getByRole("listitem").filter({ hasText: "백엔드 개발 LV 2.0" }),
    ).toBeVisible();
    await page.clock.runFor(29900);
    await settle(page);
    expect(api.calls.get).toBe(first);
    const completed = inPhase2("done");
    completed.categories.B.lv = 3.2;
    api.answerGet(reading({ status: "done", stage: "끝" }, completed));
    await page.clock.runFor(100);
    await expect.poll(() => api.calls.get).toBe(first + 1);
    await expect(
      block.getByRole("listitem").filter({ hasText: "백엔드 개발 LV 3.2" }),
    ).toBeVisible();
    await page.clock.runFor(60000);
    await settle(page);
    expect(api.calls.get).toBe(first + 1);
    await expect(block.getByRole("listitem")).toHaveCount(7);
    await expect(block).not.toContainText(internalDetails);
  });

  test("phase 2 that never ends stops reading after 24 more reads and keeps the summary", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const { api, block, first } = await inPhase2Wait(page);
    for (let count = 1; count <= 24; count++) {
      await page.clock.runFor(30000);
      await expect.poll(() => api.calls.get).toBe(first + count);
      await settle(page);
    }
    await page.clock.runFor(120000);
    await settle(page);
    expect(api.calls.get).toBe(first + 24);
    await expect(block.getByRole("listitem")).toHaveCount(7);
    await expect(block).not.toContainText(internalDetails);
    await expect(block.getByRole("alert")).toHaveCount(0);
  });

  for (const phase2 of ["skipped", "cut"] as const)
    test(`a v2 result whose phase 2 is ${phase2} shows only the summary`, async ({
      page,
    }) => {
      await account(page, true);
      const api = await analysisApi(page);
      api.answerGet(reading({ status: "done", stage: "끝" }, inPhase2(phase2)));
      await page.goto("/analysis");
      const block = page.getByRole("region", { name: title });
      await expect(block.getByRole("listitem")).toHaveCount(7);
      await expect(block).not.toContainText(internalDetails);
    });

  for (const { what, reply } of [
    {
      what: "a failed latest job",
      reply: reading(
        { status: "failed", stage: "실패", error: "합성 실패 글" },
        v2Profile("screen-member", (p) => {
          p.phase2 = "running";
        }),
      ),
    },
    {
      what: "no job",
      reply: {
        status: 200,
        json: { job: null, profile: inPhase2("running") },
      },
    },
  ])
    test(`${what} over a v2 result still in phase 2 keeps the summary and does not read again`, async ({
      page,
    }) => {
      await account(page, true);
      const api = await analysisApi(page);
      api.answerGet(reply);
      await page.clock.install({ time: loaded });
      await page.goto("/analysis");
      const block = page.getByRole("region", { name: title });
      await expect(block.getByRole("listitem")).toHaveCount(7);
      await expect(block).not.toContainText(internalDetails);
      await page.clock.pauseAt(paused);
      const first = api.calls.get;
      await page.clock.runFor(120000);
      await settle(page);
      expect(api.calls.get).toBe(first);
    });

  test("a new running job hides the older summary and its evidence", async ({
    page,
  }) => {
    const { api, block, start, readAgain } = await started(page);
    api.answerGet(
      reading(
        { status: "running", stage: "레포 받기" },
        v2Profile("screen-member", (p) => {
          p.phase2 = "running";
        }),
      ),
    );
    await submitQueued(start, block);
    await readAgain(1);
    await expect(block.getByRole("status")).toHaveCount(0);
    await expect(block.getByRole("listitem")).toHaveCount(0);
    await expect(block.getByRole("link", { name: "역량 근거" })).toHaveCount(0);
    await readAgain(2); // 5초마다 다시 읽는 중이다
    await expect(block).not.toContainText(internalDetails);
  });

  for (const { answer, what, error } of [
    {
      answer: { status: 500, json: { error: "합성 서버 오류" } } as Answer,
      what: "a 500",
      error: "합성 서버 오류",
    },
    {
      answer: "lost" as Answer,
      what: "a lost connection",
      error: "연결을 확인해 주세요.",
    },
  ]) {
    test(`during the phase-2 wait, ${what} counts as one of the 24 reads: its error shows, the result stays and reading goes on`, async ({
      page,
    }) => {
      test.setTimeout(90_000);
      const { api, block, first } = await inPhase2Wait(page);
      api.answerGet(answer);
      await page.clock.runFor(30000);
      await expect.poll(() => api.calls.get).toBe(first + 1);
      await expect(block.getByRole("alert")).toHaveText(error);
      await expect(block.getByRole("listitem")).toHaveCount(7);
      await settle(page);
      for (let count = 2; count <= 24; count++) {
        await page.clock.runFor(30000);
        await expect.poll(() => api.calls.get).toBe(first + count);
        await settle(page);
      }
      await page.clock.runFor(120000);
      await settle(page);
      expect(api.calls.get).toBe(first + 24);
      // 마지막 읽기가 실패해도 요약과 오류를 유지한다.
      await expect(block.getByRole("alert")).toHaveText(error);
      await expect(block.getByRole("listitem")).toHaveCount(7);
      await expect(block).not.toContainText(internalDetails);
    });
  }

  // 결과를 기다릴 때처럼 waitEnders(401·404)만 2단계 기다림도 바로 끝낸다.
  for (const { answer, what, then, check } of waitEnders) {
    test(`during the phase-2 wait, ${what} ends the wait: the block ${then} and reading stops`, async ({
      page,
    }) => {
      const { api, block, first } = await inPhase2Wait(page);
      api.answerGet(answer);
      await page.clock.runFor(30000);
      await expect.poll(() => api.calls.get).toBe(first + 1);
      await settle(page);
      await page.clock.runFor(120000);
      await settle(page);
      expect(api.calls.get).toBe(first + 1);
      await check(page, block);
      await expect(block.getByRole("listitem")).toHaveCount(0);
    });
  }

  test("a done job whose result is another analysis's, still in phase 2, gets only the 3 extra reads, not the phase-2 wait", async ({
    page,
  }) => {
    // 2단계 기다림은 그 요청의 결과일 때만이다. 다른 분석(fixture의 jobId)의 2판 결과는 아직 2단계여도 그 요청의 결과를
    // 기다리는 3번만 더 읽는다.
    const { api, block, first, readAgain } = await startedThenDone(
      page,
      v2Profile("screen-member", (p) => {
        p.phase2 = "running";
      }),
    );
    for (let count = 1; count <= 4; count++) await readAgain(count);
    await runFor60s(page);
    expect(api.calls.get).toBe(first + 4);
    await expect(block.getByRole("alert")).toHaveText(
      "분석 결과를 불러오지 못했어요.",
    );
    await expect(block.getByRole("listitem")).toHaveCount(0);
  });

  test("a finished analysis shows the summary when the page opens, without reading again", async ({
    page,
  }) => {
    await account(page, true);
    const api = await analysisApi(page);
    api.answerGet(
      reading(
        { status: "done", stage: "끝", progress: { done: 1, total: 1 } },
        expectedMemberProfile(syntheticProfile("screen-member", screenJobId)),
      ),
    );
    await page.clock.install({ time: loaded });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    await expect(block.getByRole("listitem")).toHaveText(summary);
    await expect(block).not.toContainText(internalDetails);
    // 아무 공개 계정이나 넣을 수 있으므로 어느 계정을 언제(한국 시각) 분석했는지, 찾은 레포 수와 분석·실패한 수를 보인다.
    await expect(block).toContainText(
      "synthetic-user · 2026. 11. 28. 09:05 분석",
    );
    await expect(block).toContainText("레포 2개 찾음 · 분석 1개 · 실패 1개");
    await expect(block.getByText("합성 메모", { exact: true })).toHaveCount(0);
    await page.clock.pauseAt(paused);
    const first = api.calls.get;
    await page.clock.runFor(30000);
    await settle(page);
    expect(api.calls.get).toBe(first);
  });

  test("a failed analysis shows the worker's error as written, stops reading, and 다시 시도 asks again with the same address", async ({
    page,
  }) => {
    await account(page, true);
    const api = await analysisApi(page);
    const error = "GitHub 호출 한도에 걸렸습니다(12분 뒤 다시 시도)";
    api.answerGet(
      reading({
        status: "failed",
        stage: "실패",
        error,
        login: "Synthetic-User",
        input: "https://github.com/Synthetic-User/legacy-repo",
      }),
    );
    await page.clock.install({ time: loaded });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    await expect(block.getByRole("alert")).toHaveText(error);
    const retry = block.getByRole("button", { name: "다시 시도", exact: true });
    await expect(retry).toBeVisible();
    await page.clock.pauseAt(paused);
    const first = api.calls.get;
    await page.clock.runFor(30000);
    await settle(page);
    expect(api.calls.get).toBe(first);

    await submitQueued(retry, block);
    expect(api.calls.posts).toEqual([
      { url: "https://github.com/Synthetic-User" },
    ]);
    await expect(block.getByRole("alert")).toHaveCount(0);
    await expect(retry).toHaveCount(0);
  });

  test("a refused request shows the API's error as written, and a 401 turns the form into the login prompt", async ({
    page,
  }) => {
    await account(page, true);
    const api = await analysisApi(page);
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    const input = block.getByPlaceholder("https://github.com/아이디");
    const start = block.getByRole("button", { name: "GitHub 등록", exact: true });
    await input.fill(address);
    for (const reply of [
      { status: 403, error: "데모 계정은 GitHub 분석을 할 수 없어요." },
      { status: 409, error: "이미 분석 중이에요. 끝나면 다시 시도해 주세요." },
    ]) {
      api.answerPost({ status: reply.status, json: { error: reply.error } });
      await start.click();
      await expect(block.getByRole("alert")).toHaveText(reply.error);
      if (reply.status === 409) await expect(start).toBeDisabled();
      else await expect(start).toBeEnabled();
      await expect(input).toHaveValue(address);
      await expect(block.getByRole("status")).toHaveCount(0);
    }
    api.answerPost({ status: 401, json: { error: "로그인이 필요합니다." } });
    const retry = block.getByRole("button", { name: "다시 시도", exact: true });
    await expect(retry).toBeEnabled({ timeout: 15000 });
    await retry.click();
    await expect(block.getByText("로그인이 필요합니다.")).toBeVisible();
    await expect(
      block.getByRole("link", { name: "로그인, 회원가입" }),
    ).toBeVisible();
    await expect(input).toHaveCount(0);
    // 앞의 409 글은 다음 요청이 지운다.
    await expect(block.getByRole("alert")).toHaveCount(0);
    expect(api.calls.posts).toHaveLength(3);
  });

  // analysis-flow.spec.ts의 휴대폰 폭·axe 시험은 그 앞(홈 메뉴 글)에서 이미 실패해 /analysis까지 가지 않는다
  // (ad977ff에서도 같음). 그래서 새 칸이 가장 넓을 때(요약·실패 글·오류 글)를 여기서 본다.
  test("the block fits phone widths and passes axe with the summary, the failure and an error", async ({
    page,
  }) => {
    await account(page, true);
    const api = await analysisApi(page);
    api.answerGet(
      reading(
        {
          status: "failed",
          stage: "실패",
          error: "GitHub 호출 한도에 걸렸습니다(12분 뒤 다시 시도)",
        },
        syntheticProfile("screen-member"),
      ),
    );
    api.answerPost({
      status: 429,
      json: { error: "요청이 많습니다. 15분 후 다시 시도해 주세요." },
    });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    await block.getByPlaceholder("https://github.com/아이디").fill(address);
    await block.getByRole("button", { name: "다시 시도", exact: true }).click();
    await expect(block.getByRole("alert")).toHaveCount(2);
    await expect(block.getByRole("listitem")).toHaveText(summary);
    for (const width of [768, 390, 320]) {
      await page.setViewportSize({ width, height: 960 });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
    }
    await block.screenshot({ path: "work/github-lv-analysis-mobile.png" });
    expect(
      (
        await new AxeBuilder({ page })
          .include(".github-lv-analysis")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze()
      ).violations,
    ).toEqual([]);
  });

  test("leaving the page stops reading", async ({ page }) => {
    await account(page, true);
    const api = await analysisApi(page);
    await page.clock.install({ time: loaded });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    await block.getByPlaceholder("https://github.com/아이디").fill(address);
    const start = block.getByRole("button", { name: "GitHub 등록", exact: true });
    await expect(start).toBeEnabled();
    await page.clock.pauseAt(paused);
    await submitQueued(start, block);
    api.answerGet(
      reading({
        status: "running",
        stage: "색인",
        progress: { done: 1, total: 3 },
      }),
    );
    await page.clock.runFor(5000);
    await expect(block.getByRole("status")).toHaveCount(0);
    await page
      .getByRole("navigation", { name: "주 메뉴" })
      .getByRole("link", { name: "채용 공고" })
      .click();
    await expect(page).toHaveURL(/\/jobs$/);
    await expect(block).toHaveCount(0);
    const left = api.calls.get;
    await page.clock.runFor(30000);
    await settle(page);
    expect(api.calls.get).toBe(left);
  });

  // 아래는 분석한 회원(작업 공간 자료는 없음)의 공고 상세 역량 분석 탭. 화면은 my-levels의 2판 답(약속 C5)으로 그린다:
  // 축 값은 답의 axes, 파란 선은 reference(경쟁자 평균)다. 점수를 낸 줄이
  // 없는 공고에서도 '분석 자료 미등록'을 보이지 않아야 한다(분석은 /analysis에서 이미 끝났다).
  const postingStats = "/jobs?job=study-demo-backend&demo=low&view=stats";
  const unregistered = "분석 자료 미등록";
  const emptyRadar = "현재 표시할 카테고리의 평가 결과가 없습니다.";
  const unclassified = "이 공고의 분류된 역량 정보가 아직 없습니다.";
  type Sentence = { id: string; text: string; codes: string[] };

  // my-levels의 2판 LV_STAT 답(약속 C5, 합성 값). 행 점수(L 90)는 일부러 축(L 40)과 다르게 둔다: 축 값은 axes에서만
  // 나와야 한다. F는 줄이 모두 모름인 카테고리(unknownAxes)라 축이 없고, 경쟁자 평균에는 공고의 모든 축(F 포함)이 있다.
  function lvAnswer(patch: Partial<PostingLevels> = {}): PostingLevels {
    return {
      jobId: "study-demo-backend",
      taxonomyVersion: examples.version,
      source: "LV_STAT",
      levels: [
        {
          keywordId: key(1),
          text: "",
          categoryCodes: ["L"],
          usedCodes: ["L"],
          score: 90,
          referenceScore: null,
          referenceKind: null,
          evaluationKind: "CONFIRMED",
          evaluatedAt: "2026-11-28T00:05:00.000Z",
          categoryValues: { L: 90 },
          unknownCodes: [],
        },
      ],
      sources: [
        {
          id: "lv-stat:synthetic-user",
          kind: "GITHUB",
          title: "synthetic-user",
          simulated: false,
        },
      ],
      labels: ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"],
      identityVerified: false,
      methodVersion: "lv-stat-s2-20261128",
      axes: {
        L: { score: 40, lines: 3, unknownLines: 0 },
        B: { score: 30, lines: 4, unknownLines: 1 },
        D: { score: 60, lines: 1, unknownLines: 2 },
        O: { score: 20, lines: 2, unknownLines: 0 },
      },
      unknownAxes: { F: 2 },
      reference: {
        kind: "APPLIED_MEMBERS",
        count: 3,
        axes: { L: 50, B: 45, D: 41, O: 30, F: 20 },
      },
      mapping: { status: "mapped", lines: 16 },
      profileVersion: 2,
      phase2: "done",
      ...patch,
    };
  }

  // 공고 문장(keywords, version이 null이면 분류 버전 없는 공고)과 my-levels 답(reply)을 흉내 낸다. calls.versions는
  // my-levels 요청마다 물은 분류 버전이다(없으면 null). 기본 역량은 끝난 계정 분석 결과를 읽는다.
  // answer(reply)는 그 뒤의 공고별 my-levels 답만 바꾼다.
  async function analyzedMemberOn(
    page: Page,
    sentences: Sentence[],
    reply: Reply = { status: 200, json: lvAnswer() },
    version: string | null = examples.version,
  ) {
    await account(page, true);
    await page.route("**/api/career", (route) =>
      route.fulfill({ json: { workspace: { runs: [], documents: [] } } }),
    );
    await page.route("**/api/growth", (route) =>
      route.fulfill({ json: { growth: { reviews: [], tasks: [] } } }),
    );
    await page.route("**/api/jobs/keywords?**", (route) =>
      route.fulfill({
        json: {
          source: version ? "SAVED_REVIEW" : "UNAVAILABLE",
          ...(version ? { version } : {}),
          keywords: sentences.map((sentence) => ({
            id: sentence.id,
            text: sentence.text,
            categoryCodes: sentence.codes,
            level: null,
          })),
          levelScoringEnabled: false,
        },
      }),
    );
    const calls = { versions: [] as (string | null)[] };
    let current = reply;
    await page.route("**/api/jobs/my-levels?**", (route) => {
      calls.versions.push(
        new URL(route.request().url()).searchParams.get("version"),
      );
      return route.fulfill({
        ...current,
        headers: { "x-lv-member-checked": "1" },
      });
    });
    await page.route("**/api/lv-stat/analysis", (route) => {
      return route.fulfill(
        reading(
          { status: "done", stage: "끝" },
          syntheticProfile("screen-member", screenJobId),
        ),
      );
    });
    return { calls, answer: (next: Reply) => void (current = next) };
  }

  test("the posting radar displays measured axes, an accessible score description and the competitor count", async ({
    page,
  }) => {
    const { calls, answer } = await analyzedMemberOn(page, []);
    await page.goto(postingStats);
    const card = page.locator(".saved-level-radar"),
      radar = page.getByTestId("saved-level-radar");
    await expect(
      page.locator(".posting-competency-card .saved-level-radar"),
    ).toHaveCount(1);
    await expect(
      page.getByRole("img", { name: "기본 역량 7각형" }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "기본 역량 근거", exact: true }),
    ).toHaveCount(0);
    await expect(radar.locator("[data-analysis-axis]")).toHaveCount(4);
    const highlight = radar.locator("[data-highlighted='true']");
    await expect(highlight.locator(".analysis-lv-halo")).toHaveCount(1);
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await expect(highlight.locator(".analysis-lv-pulse")).toHaveCSS(
      "animation-iteration-count",
      "infinite",
    );
    const description =
      "프로그래밍 언어 활용: 내 LV 2.0, 경쟁자 평균 LV 2.5. 백엔드 개발: 내 LV 1.5, 경쟁자 평균 LV 2.25. " +
      "데이터베이스: 내 LV 3.0, 경쟁자 평균 LV 2.05. 인프라·배포·운영: 내 LV 1.0, 경쟁자 평균 LV 1.5";
    await expect(card).toContainText("0–5");
    await expect(radar.locator(":scope > text")).toHaveText(["1", "2", "3", "4", "5"]);
    await expect(radar).toHaveAttribute("aria-label", description);
    await expect(radar.locator("desc")).toHaveText(description);
    for (const series of ["mine", "reference"])
      expect(
        (await radar
          .locator(`polygon[data-series="${series}"]`)
          .getAttribute("points"))!.split(" "),
      ).toHaveLength(4);
    // 파란 선의 점 이름(점에 마우스를 올리거나 선택하면 보이는 글).
    await expect(
      radar.locator(
        '.radar-point[aria-label="데이터베이스: 경쟁자 평균 LV 2.05"]',
      ),
    ).toHaveCount(1);
    await expect(card.locator(".saved-level-legend span")).toHaveText([
      "경쟁자 평균(3명)",
      "내 LV",
    ]);
    await expect(card).not.toContainText(internalDetails);
    await expect(card).not.toContainText("(더미)");
    await expect(card).not.toContainText(
      "지원 완료한 다른 회원 중 평가 가능한 경쟁자가 3명 이상이면 평균이 표시돼요.",
    );
    expect(calls.versions).toEqual([examples.version]);
    answer({
      status: 200,
      json: lvAnswer({
        acceptedReference: {
          kind: "ACCEPTED_MEMBERS",
          count: 3,
          axes: { L: 80, B: 60, D: 70, O: 50 },
        },
      }),
    });
    await page.reload();
    await expect(radar.locator('polygon[data-series="accepted"]')).toBeVisible();
    await expect(card.getByText("합격자 평균(총 3명)")).toBeVisible();
    await expect(
      radar.getByRole("button", { name: "데이터베이스: 합격자 평균 LV 3.5" }),
    ).toHaveCount(1);
  });

  test("a confirmed result without axes uses its labels to suppress the legacy reference line", async ({
    page,
  }) => {
    const saved = lvAnswer({ axes: undefined });
    saved.levels = ["L", "D", "B"].map((code, index) => ({
      ...saved.levels[0],
      keywordId: key(index + 1),
      categoryCodes: [code],
      usedCodes: [code],
      score: 30,
      referenceKind: "VERIFIED_APPLICANTS",
      referenceScore: 40,
    }));
    const { answer } = await analyzedMemberOn(page, [], {
      status: 200,
      json: saved,
    });
    await page.goto(postingStats);
    const radar = page.getByTestId("saved-level-radar");
    await expect(radar.locator('[data-series="mine"]')).toHaveCount(1);
    await expect(radar.locator('[data-series="reference"]')).toHaveCount(0);
    await expect(page.locator(".saved-level-radar")).not.toContainText(
      internalDetails,
    );

    answer({ status: 200, json: { ...saved, labels: [] } });
    await page.reload();
    await expect(radar.locator('[data-series="reference"]')).toHaveCount(1);
  });

  test("without a competitor average the blue line is hidden and the 3-member note shows", async ({
    page,
  }) => {
    const raw = lvAnswer();
    // 회원 전송 형식만으로 차트를 그린다. 같은 화면의 다른 시험은 관리자 전체 응답을 받는다.
    await analyzedMemberOn(page, [], {
      status: 200,
      json: {
        jobId: raw.jobId,
        taxonomyVersion: raw.taxonomyVersion,
        source: "LV_STAT",
        sources: raw.sources,
        levels: [],
        axes: {
          L: { score: 40, lines: 3 },
          B: { score: 30, lines: 4 },
          D: { score: 60, lines: 1 },
        },
        reference: null,
        mapping: { status: "mapped" },
      },
    });
    await page.goto(postingStats);
    const card = page.locator(".saved-level-radar"),
      radar = page.getByTestId("saved-level-radar");
    await expect(radar).toBeVisible();
    await expect(
      radar.locator(
        '[data-series="reference"], [data-series-point="reference"]',
      ),
    ).toHaveCount(0);
    await expect(card).toContainText(
      "지원 완료한 다른 회원 중 평가 가능한 경쟁자가 3명 이상이면 평균이 표시돼요.",
    );
    await expect(card.locator(".saved-level-legend")).not.toContainText(
      "경쟁자",
    );
  });

  test("the posting radar shows scores for every profile version and phase without analysis details", async ({
    page,
  }) => {
    const { answer } = await analyzedMemberOn(page, []);
    for (const phase2 of [null, "running", "skipped", "cut", "done"] as const) {
      answer({
        status: 200,
        json: lvAnswer({ profileVersion: phase2 === null ? 1 : 2, phase2 }),
      });
      await page.goto(postingStats);
      await expect(page.getByTestId("saved-level-radar")).toBeVisible();
      await expect(page.locator(".saved-level-radar")).not.toContainText(
        internalDetails,
      );
    }
  });

  test("an unmapped posting shows the mapping-pending note with its empty result", async ({
    page,
  }) => {
    await analyzedMemberOn(page, [], {
      status: 200,
      json: lvAnswer({
        levels: [],
        axes: {},
        unknownAxes: {},
        reference: null,
        mapping: { status: "not_mapped_yet", lines: 0 },
      }),
    });
    await page.goto(postingStats);
    const card = page.locator(".saved-level-radar");
    for (const text of [emptyRadar, "이 공고의 요건 줄은 아직 매핑 전이에요."])
      await expect(card).toContainText(text);
    await expect(card).not.toContainText(internalDetails);
    await expect(page.getByText(unclassified)).toHaveCount(0);
    await expect(page.getByText(unregistered)).toHaveCount(0);
  });

  test("a posting with only unknown lines shows the empty result", async ({
    page,
  }) => {
    await analyzedMemberOn(page, [], {
      status: 200,
      json: lvAnswer({
        levels: [],
        axes: {},
        unknownAxes: { A: 1, F: 2 },
        reference: null,
      }),
    });
    await page.goto(postingStats);
    const card = page.locator(".saved-level-radar");
    await expect(card).toContainText(emptyRadar);
    await expect(card).not.toContainText(internalDetails);
    await expect(page.getByTestId("saved-level-radar")).toHaveCount(0);
  });

  test("a posting without a classification version asks my-levels without a version; an LV_STAT answer is the member's source and a 400 is not", async ({
    page,
  }) => {
    const { calls, answer } = await analyzedMemberOn(page, [], undefined, null);
    await page.goto(postingStats);
    await expect(page.getByTestId("saved-level-radar")).toBeVisible();
    expect(calls.versions).toEqual([null]);
    answer({
      status: 400,
      json: { error: "공고와 분류 버전을 확인해 주세요." },
    });
    await page.reload();
    await expect(
      page.getByRole("heading", { name: unregistered, exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText("저장된 LV를 불러오지 못했습니다."),
    ).toHaveCount(0);
    await expect(page.getByRole("link", { name: "자료 등록, 분석" })).toHaveAttribute("href", "/analysis");
    await expect(page.getByRole("img", { name: "기본 역량 7각형" })).toHaveCount(0);
    await expect(page.getByTestId("saved-level-radar")).toHaveCount(0);
  });

  // 아래 둘은 공고 화면의 두 규칙이다: LV_STAT 답이면 키워드 오류 줄을 보이지 않고, my-levels가 503(저장소 미연결)이나
  // '버전 없이 물은 400'(분석 결과가 없는 회원) 말고 다른 실패로 답하면 저장된 LV 오류 줄을 보인다.
  test("a posting whose sentences fail to load asks my-levels without a version: an LV_STAT answer hides the keyword error, a 502 shows the level error", async ({
    page,
  }) => {
    const { calls, answer } = await analyzedMemberOn(page, []);
    // 공고 문장 답이 실패하면 분류 버전도 없다. 분석 결과로 계산한 답은 우리 줄 기록에서 나와 문장과 관계없다.
    await page.route("**/api/jobs/keywords?**", (route) =>
      route.fulfill({ status: 502, json: { error: "합성 백엔드 오류" } }),
    );
    await page.goto(postingStats);
    await expect(page.getByTestId("saved-level-radar")).toBeVisible();
    await expect(
      page.getByText("공고의 역량 키워드를 불러오지 못했습니다."),
    ).toHaveCount(0);
    expect(calls.versions).toEqual([null]);
    answer({
      status: 502,
      json: { error: "저장된 사용자 LV를 불러오지 못했습니다." },
    });
    await page.reload();
    await expect(
      page.getByText("저장된 LV를 불러오지 못했습니다."),
    ).toBeVisible();
    await expect(
      page.getByText("공고의 역량 키워드를 불러오지 못했습니다."),
    ).toBeVisible();
    // 조회 실패는 자료 미등록을 뜻하지 않는다. 오류 안내와 미등록 안내를 함께 보이지 않는다.
    await expect(
      page.getByRole("heading", { name: unregistered, exact: true }),
    ).toHaveCount(0);
  });

  test("on a posting with a classification version, a 400 from my-levels shows the level error", async ({
    page,
  }) => {
    // 버전을 붙여 물었는데 400이면 자료 없음이 아니라 오류다(버전 없는 400만 자료 없음).
    await analyzedMemberOn(page, [], {
      status: 400,
      json: { error: "공고와 분류 버전을 확인해 주세요." },
    });
    await page.goto(postingStats);
    await expect(
      page.getByText("저장된 LV를 불러오지 못했습니다."),
    ).toBeVisible();
  });

  test("an analyzed member sees the empty chart when only Q, S or H sentences are on the posting", async ({
    page,
  }) => {
    // 공고 줄이 모두 Q·S·H라 뺀 줄뿐이다: 행·축·모름 축이 없고 경쟁자 평균도 없다(약속 C5).
    await analyzedMemberOn(
      page,
      [
        { id: "synthetic-q", text: "합성 품질 문장", codes: ["Q"] },
        { id: "synthetic-s", text: "합성 보안 문장", codes: ["S"] },
        { id: "synthetic-h", text: "합성 장비 문장", codes: ["H"] },
      ],
      {
        status: 200,
        json: lvAnswer({
          levels: [],
          axes: {},
          unknownAxes: {},
          reference: null,
          mapping: { status: "mapped", lines: 3 },
        }),
      },
    );
    await page.goto(postingStats);
    const card = page.locator(".saved-level-radar");
    await expect(card).toContainText(emptyRadar);
    await expect(card).not.toContainText(internalDetails);
    await expect(page.getByText(unregistered)).toHaveCount(0);
    await expect(page.getByText(unclassified)).toHaveCount(0);
    await expect(card).not.toContainText(
      "이 공고의 요건 줄은 아직 매핑 전이에요.",
    );
  });

  test("two categories overlay both cohort averages on each personal LV bar", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 950 });
    const sentences = [
      { id: "synthetic-l", text: "합성 문장 하나", codes: ["L"] },
      { id: "synthetic-b", text: "합성 문장 둘", codes: ["B"] },
    ];
    const result = lvAnswer({
      axes: {
        L: { score: 50, lines: 1, unknownLines: 0 },
        B: { score: 40, lines: 1, unknownLines: 0 },
      },
      unknownAxes: {},
      reference: { kind: "APPLIED_MEMBERS", count: 3, axes: { L: 55, B: 45 } },
      acceptedReference: {
        kind: "ACCEPTED_MEMBERS",
        count: 4,
        axes: { L: 80, B: 45 },
      },
    });
    const { answer } = await analyzedMemberOn(page, sentences, {
      status: 200,
      json: result,
    });
    await page.goto(postingStats);
    const card = page.locator(".saved-level-radar");
    const meter = (name: string) =>
      card.getByRole("meter", { name, exact: true });
    for (const [name, value] of [
      ["프로그래밍 언어 활용 내 LV", "2.5"],
      ["프로그래밍 언어 활용 경쟁자 평균", "2.75"],
      ["프로그래밍 언어 활용 합격자 평균", "4"],
      ["백엔드 개발 내 LV", "2"],
      ["백엔드 개발 경쟁자 평균", "2.25"],
      ["백엔드 개발 합격자 평균", "2.25"],
    ]) {
      await expect(meter(name)).toHaveAttribute("aria-valuemax", "5");
      await expect(meter(name)).toHaveAttribute("aria-valuenow", value);
    }
    await expect(
      card.getByText("경쟁자 평균(3명)", { exact: true }),
    ).toBeVisible();
    await expect(
      card.getByText("합격자 평균(총 4명)", { exact: true }),
    ).toBeVisible();
    const tracks = card.locator(".saved-level-track");
    await expect(tracks).toHaveCount(2);
    await expect(card).toContainText("LV 2.75 / 5");
    await expect(card).toContainText("LV 4.0 / 5");
    await expect(tracks.first().locator('[data-series="mine"]')).toHaveAttribute(
      "style",
      /width:\s*50%/,
    );
    const sharedScore = tracks.nth(1);
    const rival = sharedScore.locator('[data-series="reference"]');
    const accepted = sharedScore.locator('[data-series="accepted"]');
    await expect(rival).toBeVisible();
    await expect(accepted).toBeVisible();
    expect((await accepted.boundingBox())?.y).toBeGreaterThan(
      (await rival.boundingBox())!.y,
    );
    await expect(card).not.toContainText(internalDetails);
    await expect(card).not.toContainText("(더미)");
    await expect(page.getByTestId("saved-level-radar")).toHaveCount(0);
    await expect(page.getByText(unregistered)).toHaveCount(0);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(390);

    answer({ status: 200, json: { ...result, reference: null } });
    await page.reload();
    await expect(meter("프로그래밍 언어 활용 합격자 평균")).toHaveAttribute(
      "aria-valuenow",
      "4",
    );
    await expect(card.getByRole("meter", { name: /경쟁자 평균/ })).toHaveCount(0);

    answer({
      status: 200,
      json: { ...result, reference: null, acceptedReference: null },
    });
    await page.reload();
    await expect(meter("프로그래밍 언어 활용 내 LV")).toHaveAttribute(
      "aria-valuenow",
      "2.5",
    );
    await expect(meter("백엔드 개발 내 LV")).toHaveAttribute(
      "aria-valuenow",
      "2",
    );
    await expect(card.getByRole("meter", { name: /경쟁자 평균|합격자 평균/ })).toHaveCount(
      0,
    );
    await expect(card).toContainText(
      "지원 완료한 다른 회원 중 평가 가능한 경쟁자가 3명 이상이면 평균이 표시돼요.",
    );
  });
});
