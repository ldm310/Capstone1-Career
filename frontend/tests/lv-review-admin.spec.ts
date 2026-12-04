import { expect, test, type Page } from "@playwright/test";
import { createRequire } from "node:module";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import ts from "typescript";
import type {
  ReviewCatalog,
  ReviewCommand,
  ReviewItemDetail,
  ReviewMemberPage,
  ReviewReceipt,
  ReviewHistoryPage,
  ReviewItemPage,
  ReviewState,
} from "@/types/lv-review";

// 실제 관리자 페이지와 React 화면을 브라우저에서 연다. 서버 인증 경계와 HTTP 응답만 합성해
// 관리자 권한을 만들려고 팀 DB에 쓰지 않는다. 권한·API DTO는 별도 route 계약시험에서도 검증한다.
const requireHere = createRequire(path.resolve("package.json"));
const fx = requireHere(
  "../lv-stat/service/tests/fixtures/lv-review-contract.json",
) as {
  catalog: ReviewCatalog;
  http: {
    memberPage: ReviewMemberPage;
    itemPage: ReviewItemPage;
    legacyItemPage: ReviewItemPage;
    itemDetail: ReviewItemDetail;
    historyPage: ReviewHistoryPage;
    receipt: ReviewReceipt;
  };
};
let bundle: string;
test.beforeAll(async () => {
  const work = await mkdtemp(path.join(tmpdir(), "lv-review-browser-"));
  const transpile = async (from: string, to: string) =>
    writeFile(
      path.join(work, to),
      ts.transpileModule(await readFile(from, "utf8"), {
        compilerOptions: {
          jsx: ts.JsxEmit.ReactJSX,
          module: ts.ModuleKind.ESNext,
          target: ts.ScriptTarget.ES2022,
        },
      }).outputText,
    );
  try {
    await transpile("app/(features)/admin/page.tsx", "admin.js");
    await transpile("lib/lv-review-sensitive.ts", "sensitive.js");
    const board = path.join(work, "board.js");
    await transpile("components/admin/lv-review-board.tsx", "board.js");
    await writeFile(
      path.join(work, "entry.js"),
      `
      import {createRoot} from "react-dom/client";
      import Admin from "./admin";
      Admin({searchParams: Promise.resolve(Object.fromEntries(new URLSearchParams(location.search)))})
        .then(out => createRoot(document.getElementById("app")).render(out));
    `,
    );
    const webpack = requireHere("next/dist/compiled/webpack/webpack").webpack;
    await new Promise<void>((resolve, reject) =>
      webpack(
        {
          mode: "production",
          optimization: { minimize: false },
          devtool: false,
          entry: path.join(work, "entry.js"),
          output: { path: work, filename: "bundle.js" },
          resolve: {
            modules: [path.resolve("node_modules")],
            alias: {
              "@/components/admin/lv-review-board": board,
              "@/lib/lv-review-sensitive": path.join(work, "sensitive.js"),
            },
          },
          externals: [
            (
              { request }: { request: string },
              done: (err?: Error | null, result?: string) => void,
            ) => {
              if (
                (request.startsWith("@/components/") &&
                  !request.endsWith("/lv-review-board")) ||
                request.startsWith("@/lib/server/") ||
                request === "next/navigation" ||
                request.endsWith(".css")
              )
                return done(null, "window.adminBoundary");
              done();
            },
          ],
        },
        (
          err: Error | null,
          stats: { hasErrors(): boolean; toString(): string },
        ) =>
          err || stats.hasErrors()
            ? reject(err ?? new Error(stats.toString()))
            : resolve(),
      ),
    );
    bundle = await readFile(path.join(work, "bundle.js"), "utf8");
  } finally {
    await rm(work, { recursive: true, force: true });
  }
});
const first = fx.http.memberPage.members[0],
  second = fx.http.memberPage.members[1];
const owner = (member = first) => ({
  memberId: member.memberId,
  jobId: member.jobId,
});
const front = fx.http.itemDetail;
function evidence(
  category: "B" | "A" | "D",
  variableId: string,
  optionId: string,
  kind: string,
): ReviewItemDetail {
  const option = fx.catalog.categories
    .find((c) => c.code === category)!
    .variables.find((v) => v.id === variableId)!
    .options.find((o) => o.id === optionId)!;
  return {
    ...front,
    itemId: "item-" + category,
    category,
    title: option.label,
    facts: [{ ...front.facts[0], kind, label: "관측 " + kind }],
    choices: [
      {
        variableId,
        optionId,
        availability: "available",
        verdicts: option.verdicts,
        semanticFields: option.semanticFields,
        factIds: [front.facts[0].id],
      },
    ],
  };
}
const back = evidence(
  "B",
  "backend.api.API4",
  "API4.response_shape",
  "response",
);
const ai = evidence("A", "ai.integrations", "ai.integration", "ai_call");
async function screen(
  page: Page,
  options: {
    empty?: boolean;
    delayFirst?: Promise<void>;
    failOnce?: boolean;
    details?: ReviewItemDetail[];
  } = {},
) {
  const commands: ReviewCommand[] = [];
  let receiptState: ReviewState = "received",
    posts = 0;
  const detail = options.details ?? [front, back, ai];
  await page.route("**/admin?*", async (r) =>
    r.fulfill({
      contentType: "text/html",
      body: '<!doctype html><html lang="ko"><head><meta charset="utf-8"></head><body><div id="app"></div><script>window.adminBoundary={user:async()=>({id:"fixture-admin",email:"admin@example.invalid"}),isGuest:()=>false,memberRole:async()=>"ADMIN",demoAccount:{email:"demo@example.invalid"},lvStatEnabled:()=>true,ExtractionReviewBoard:()=>null}</script><script src="/test-lv-board.js"></script></body></html>',
    }),
  );
  await page.route("**/test-lv-board.js", (r) =>
    r.fulfill({
      contentType: "application/javascript; charset=utf-8",
      body: bundle,
    }),
  );
  await page.route("**/api/lv-stat/admin/review/**", async (r) => {
    const url = new URL(r.request().url()),
      q = url.searchParams,
      route = url.pathname.split("/").pop();
    const legacy = q.get("memberId") === second.memberId;
    if (route === "members")
      return r.fulfill({
        json: options.empty
          ? { ...fx.http.memberPage, total: 0, members: [] }
          : {
              ...fx.http.memberPage,
              members: [
                first,
                {
                  ...second,
                  newAnalysisPending: true,
                  detailAvailability: "needsReanalysis",
                },
              ],
            },
      });
    if (route === "variables") return r.fulfill({ json: fx.catalog });
    if (route === "items") {
      if (!legacy && options.delayFirst) await options.delayFirst;
      if (q.has("itemId"))
        return r.fulfill({
          json: detail.find((d) => d.itemId === q.get("itemId")),
        });
      return r.fulfill({
        json: legacy
          ? { ...fx.http.legacyItemPage, ...owner(second) }
          : {
              ...fx.http.itemPage,
              items: detail,
              total: detail.length,
              ruleRevision: receiptState === "applied" ? 1 : 0,
            },
      });
    }
    if (route === "decisions") {
      if (r.request().method() === "POST") {
        const command: ReviewCommand = r.request().postDataJSON();
        commands.push(command);
        posts++;
        if (options.failOnce && posts === 1) return r.abort("failed");
        return r.fulfill({
          status: 202,
          json: {
            ...fx.http.receipt,
            memberId: command.memberId,
            jobId: command.jobId,
            requestId: command.requestId,
            state: "received",
          },
        });
      }
      if (q.has("requestId")) {
        const command = commands.find(
          (c) => c.requestId === q.get("requestId"),
        )!;
        return r.fulfill({
          json: {
            ...fx.http.receipt,
            ...owner(command.memberId === first.memberId ? first : second),
            requestId: command.requestId,
            state: receiptState,
          },
        });
      }
      return r.fulfill({
        json: {
          ...fx.http.historyPage,
          ...owner(legacy ? second : first),
          events: receiptState === "applied" ? fx.http.historyPage.events : [],
          total: receiptState === "applied" ? 1 : 0,
        },
      });
    }
    return r.abort();
  });
  page.setDefaultTimeout(7000);
  await page.goto("/admin?tab=home");
  await page
    .getByRole("link", { name: "회원별 미확인 근거", exact: true })
    .click();
  return {
    commands,
    state: (s: ReviewState) => {
      receiptState = s;
    },
  };
}

test("회원의 미확인 근거를 변수에 연결하고 처리 결과와 취소를 확인한다", async ({
  page,
}) => {
  const ui = await screen(page);
  await page.getByRole("button", { name: first.label, exact: true }).click();
  const category = page.getByLabel("카테고리 선택");
  await expect(category.locator("option")).toHaveCount(7);
  for (const cat of fx.catalog.categories) {
    await category.selectOption(cat.code);
    await expect(page.getByLabel("변수 선택").locator("option")).toHaveCount(
      cat.variables.length,
    );
  }
  for (const d of [back, ai, front]) {
    await page.getByRole("button", { name: d.title, exact: true }).click();
    await expect(page.getByRole("region", { name: "근거 상세" })).toContainText(
      d.title,
    );
    await expect(
      page.getByRole("link", { name: d.sources[0].label }),
    ).toHaveAttribute("rel", /noreferrer/);
  }
  await page.getByLabel("연결할 규칙").selectOption({ index: 0 });
  await page.getByLabel("판정 결과").selectOption("accept");
  await page.getByRole("checkbox", { name: /요청 호출/ }).check();
  await page.getByLabel("인정 단위").selectOption("routes");
  await page.getByLabel("HTTP 메서드").selectOption("GET");
  await page.getByLabel("정규 경로").fill("/example/{x}");
  await page
    .getByRole("button", { name: "판정 저장" })
    .dblclick({ force: true });
  await expect(
    page.getByRole("status").filter({ hasText: "접수 완료" }),
  ).toBeVisible();
  expect(ui.commands).toHaveLength(1);
  expect(ui.commands[0]).toMatchObject({
    ...owner(),
    action: "link",
    itemId: front.itemId,
    variableId: front.choices[0].variableId,
    verdict: "accept",
    selectedFactIds: [front.facts[0].id],
    semantic: {
      routes: [
        {
          anchorFactId: front.facts[0].id,
          method: "GET",
          path: "/example/{x}",
        },
      ],
    },
  });
  ui.state("queued");
  await expect(
    page.getByRole("status").filter({ hasText: "재분석 대기" }),
  ).toBeVisible();
  ui.state("applied");
  await expect(
    page.getByRole("status").filter({ hasText: "적용 완료" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "판정 취소", exact: true }).click();
  await expect.poll(() => ui.commands.length).toBe(2);
  expect(ui.commands[1]).toMatchObject({
    ...owner(),
    action: "revoke",
    expectedRuleRevision: 1,
  });
});
test("새 회원으로 바꾸면 늦은 응답을 버리고 구판은 재수집한다", async ({
  page,
}) => {
  let release!: () => void;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  const ui = await screen(page, { delayFirst: wait, failOnce: true });
  await page.getByRole("button", { name: first.label, exact: true }).click();
  await page.getByRole("button", { name: second.label, exact: true }).click();
  release();
  await expect(
    page.getByText("상세 근거를 보려면 재분석이 필요합니다."),
  ).toBeVisible();
  await expect(
    page.getByText("새 분석 진행 중", { exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: front.title })).toHaveCount(0);
  await page.getByRole("button", { name: "재분석 요청" }).click();
  await page.getByRole("button", { name: "같은 요청 다시 보내기" }).click();
  await expect.poll(() => ui.commands.length).toBe(2);
  expect(ui.commands[0]).toEqual(ui.commands[1]);
  expect(ui.commands[1]).toMatchObject({
    ...owner(second),
    action: "reanalyse",
  });
});
test("게시된 분석이 없는 목록은 빈 상태를 표시한다", async ({ page }) => {
  await screen(page, { empty: true });
  await expect(page.getByText("게시된 회원 분석이 없습니다.")).toBeVisible();
});
test("백엔드 응답 형태와 AI 호출 단위는 선택한 관측에 연결한다", async ({
  page,
}) => {
  const ui = await screen(page);
  await page.getByRole("button", { name: first.label, exact: true }).click();
  await page.getByRole("button", { name: back.title, exact: true }).click();
  await page.getByLabel("판정 결과").selectOption("fail");
  await page.getByRole("checkbox", { name: /관측 response/ }).check();
  await page.getByLabel("응답 형태").selectOption("model");
  await page.getByRole("button", { name: "판정 저장" }).click();
  await expect.poll(() => ui.commands.length).toBe(1);
  expect(ui.commands[0]).toMatchObject({
    verdict: "fail",
    semantic: { shape: "model" },
  });
  ui.state("needsEvidence");
  await expect(
    page.getByRole("status").filter({ hasText: "근거 필요" }),
  ).toBeVisible();
  await page.getByRole("button", { name: ai.title, exact: true }).click();
  await page.getByLabel("판정 결과").selectOption("accept");
  await page.getByRole("checkbox", { name: /관측 ai_call/ }).check();
  await page.getByLabel("제공자", { exact: true }).selectOption("OpenAI");
  await page.getByLabel("호출 종류").selectOption("chat");
  await page.getByRole("button", { name: "판정 저장" }).click();
  await expect.poll(() => ui.commands.length).toBe(2);
  expect(ui.commands[1]).toMatchObject({
    verdict: "accept",
    semantic: {
      integrations: [
        { anchorFactId: ai.facts[0].id, provider: "OpenAI", kind: "chat" },
      ],
    },
  });
});

test("공개 고정 출처만 표시하고 기준에 필요한 목록·여부를 구조화한다", async ({
  page,
}) => {
  const detail = structuredClone(back);
  const original = detail.sources[0];
  detail.sources.push(
    ...[
      original.url.replace("github.com", "example.invalid"),
      original.url.replace(/\/blob\/[a-f0-9]{40}\//, "/blob/main/"),
      original.url.replace("src/client.ts", ".env"),
      original.url.replace(
        "src/client.ts",
        "src/fake" + "sk-proj-" + "X".repeat(16) + ".ts",
      ),
    ].map((url, i) => ({ id: "other" + i, url, label: "허용되지 않은 출처" })),
  );
  detail.facts[0].sourceRefIds = detail.sources.map((s) => s.id);
  detail.sources.push({
    ...original,
    id: "ref-context",
    label: "응답 처리기 소스",
    url: original.url.replace("src/client.ts", "src/handler.ts"),
  });
  detail.facts.push({
    id: "context",
    kind: "handler",
    label: "요청 처리기",
    sourceRefIds: ["ref-context"],
  });
  detail.choices[0].semanticFields = [
    {
      key: "proofTypes",
      type: "enumList",
      required: true,
      allowed: ["request", "response"],
    },
    {
      key: "verified",
      type: "flags",
      required: true,
      allowed: ["scope_coverage", "tuning"],
    },
  ];
  const ui = await screen(page, { details: [detail] });
  await page.getByRole("button", { name: first.label, exact: true }).click();
  await page.getByRole("button", { name: detail.title, exact: true }).click();
  await expect(page.getByRole("link", { name: original.label })).toBeVisible();
  await expect(
    page.getByRole("link", { name: "응답 처리기 소스" }),
  ).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /요청 처리기/ })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("link", { name: "허용되지 않은 출처" }),
  ).toHaveCount(0);
  await page.getByLabel("판정 결과").selectOption("accept");
  await page.getByRole("checkbox", { name: /관측 response/ }).check();
  await page.getByRole("checkbox", { name: "응답", exact: true }).check();
  await page.getByLabel("전체 범위 검토", { exact: true }).selectOption("yes");
  await page.getByLabel("튜닝", { exact: true }).selectOption("no");
  await page.getByRole("button", { name: "판정 저장" }).click();
  await expect.poll(() => ui.commands.length).toBe(1);
  expect(ui.commands[0]).toMatchObject({
    semantic: {
      proofTypes: ["response"],
      verified: { scope_coverage: true, tuning: false },
    },
  });
});
test("구판 응답이 늦게 도착해도 새 분석의 항목과 판정을 복원하지 않는다", async ({
  page,
}) => {
  const ui = await screen(page);
  await page.getByRole("button", { name: first.label, exact: true }).click();
  await page.getByRole("button", { name: front.title, exact: true }).click();
  await page.getByLabel("판정 결과").selectOption("needs_evidence");
  const replacement = "10000000-0000-4000-8000-000000000077";
  await page.route("**/review/members?*", (r) =>
    r.fulfill({
      json: {
        ...fx.http.memberPage,
        members: [{ ...first, jobId: replacement }],
      },
    }),
  );
  await page.route("**/review/items?*", (r) =>
    r.fulfill({
      json: { ...fx.http.legacyItemPage, ...owner(), jobId: replacement },
    }),
  );
  await page.getByRole("button", { name: "새로고침", exact: true }).click();
  await expect(
    page.getByText("상세 근거를 보려면 재분석이 필요합니다."),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "판정 저장" })).toHaveCount(0);
  await page.getByRole("button", { name: "재분석 요청" }).click();
  await expect.poll(() => ui.commands.length).toBe(1);
  expect(ui.commands[0]).toMatchObject({
    action: "reanalyse",
    memberId: first.memberId,
    jobId: replacement,
  });
});
test("회원 페이지 이동과 조회 재시도는 이전 회원의 처리 상태를 섞지 않는다", async ({
  page,
}) => {
  const ui = await screen(page);
  await page.route("**/review/members?*", (r) => {
    const offset = Number(
      new URL(r.request().url()).searchParams.get("offset"),
    );
    return r.fulfill({
      json: {
        ...fx.http.memberPage,
        pageSize: 1,
        total: 2,
        offset,
        members: [offset ? second : first],
      },
    });
  });
  await page.getByRole("button", { name: "새로고침", exact: true }).click();
  await page.getByRole("button", { name: "다음 회원" }).click();
  await page.getByRole("button", { name: second.label, exact: true }).click();
  await expect(
    page.getByText("상세 근거를 보려면 재분석이 필요합니다."),
  ).toBeVisible();
  await page.route(
    "**/review/decisions?requestId=*",
    (r) => r.fulfill({ status: 503, json: {} }),
    { times: 1 },
  );
  await page.getByRole("button", { name: "재분석 요청" }).click();
  await expect(
    page.getByRole("button", { name: "처리 상태 다시 조회" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "이전 회원" }).click();
  await page.getByRole("button", { name: first.label, exact: true }).click();
  await expect(
    page.getByRole("button", { name: "처리 상태 다시 조회" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "다음 회원" }).click();
  await page.getByRole("button", { name: second.label, exact: true }).click();
  ui.state("applied");
  await page.getByRole("button", { name: "처리 상태 다시 조회" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "적용 완료" }),
  ).toBeVisible();
  expect(ui.commands).toHaveLength(1);
});

test("BaaS 요청은 선택한 관측과 SDK 대상의 실제 동작으로 저장한다", async ({
  page,
}) => {
  const detail = structuredClone(front);
  detail.facts.push({
    ...detail.facts[0],
    id: "fact-extra",
    label: "두 번째 요청",
  });
  detail.choices[0].factIds.push("fact-extra");
  const ui = await screen(page, { details: [detail] });
  await page.getByRole("button", { name: first.label, exact: true }).click();
  await page.getByRole("button", { name: detail.title, exact: true }).click();
  await page.getByLabel("판정 결과").selectOption("accept");
  await page.getByRole("checkbox", { name: /두 번째 요청/ }).check();
  await page.getByLabel("인정 단위").selectOption("baas");
  await page.getByLabel("SDK", { exact: true }).selectOption("firebase");
  await page.getByLabel("테이블·컬렉션 또는 서비스 대상").fill("storage");
  const operation = page.getByRole("combobox", {
    name: "SDK 동작",
    exact: true,
  });
  await expect(operation.locator('option[value="uploadBytes"]')).toHaveCount(1);
  await expect(operation.locator('option[value="signOut"]')).toHaveCount(0);
  await operation.selectOption("uploadBytes");
  await page.getByRole("button", { name: "판정 저장" }).click();
  await expect.poll(() => ui.commands.length).toBe(1);
  expect(ui.commands[0]).toMatchObject({
    selectedFactIds: ["fact-extra"],
    semantic: {
      baas: [
        {
          anchorFactId: "fact-extra",
          sdk: "firebase",
          collection: "storage",
          operation: "uploadBytes",
        },
      ],
    },
  });
});

test("DB 깊이 관측은 데이터베이스 원래 규칙의 단위와 필요 근거를 안내한다", async ({
  page,
}) => {
  const d = evidence("D", "database.depth", "db.depth.unruled", "db_operation");
  const variable = fx.catalog.categories
    .find((c) => c.code === "D")!
    .variables.find((v) => v.id === "database.depth")!;
  await screen(page, { details: [d] });
  await page.getByRole("button", { name: first.label, exact: true }).click();
  await page.getByRole("button", { name: d.title, exact: true }).click();
  const panel = page.getByRole("region", { name: "근거 상세" });
  await expect(panel.getByLabel("연결할 규칙").locator("option")).toHaveText(
    variable.label + " · " + d.title,
  );
  await expect(panel).toContainText(variable.description);
  await expect(panel).toContainText(variable.unit);
  await expect(panel).toContainText("필요 근거 · DB 동작");
});

test("재분석 대기 중 다른 근거를 저장하고 활성 판정을 취소하며 각 영수증을 추적한다", async ({
  page,
}) => {
  const ui = await screen(page);
  await page.route("**/review/decisions?memberId=*", (r) =>
    r.fulfill({ json: fx.http.historyPage }),
  );
  await page.getByRole("button", { name: first.label, exact: true }).click();
  await page.getByRole("button", { name: front.title, exact: true }).click();
  await page.getByLabel("판정 결과").selectOption("needs_evidence");
  await page.getByRole("button", { name: "판정 저장" }).click();
  ui.state("queued");
  await expect(
    page.getByRole("status").filter({ hasText: "재분석 대기" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "판정 저장" })).toBeDisabled();
  await page.getByRole("button", { name: back.title, exact: true }).click();
  await page.getByLabel("판정 결과").selectOption("needs_evidence");
  await page.getByRole("button", { name: "판정 저장" }).click();
  await page.getByRole("button", { name: "판정 취소", exact: true }).click();
  await page.getByRole("button", { name: "재분석 요청" }).click();
  await expect
    .poll(() => ui.commands.map((c) => c.action))
    .toEqual(["link", "link", "revoke", "reanalyse"]);
  await expect(
    page.getByRole("status").filter({ hasText: "재분석 대기" }),
  ).toHaveCount(4);
  ui.state("applied");
  await expect(
    page.getByRole("status").filter({ hasText: "적용 완료" }),
  ).toHaveCount(4);
});

test("모델 적용 이력에 LLM 출처를 표시하고 수동 판정만 취소할 수 있다", async ({
  page,
}) => {
  const admin = fx.http.historyPage.events[0];
  const model = {
    ...admin,
    decisionId: "llm-" + "a".repeat(64),
    source: "llm",
    action: "apply",
    state: "applied",
    canRevoke: false,
  } as const;
  const ui = await screen(page, {
    details: [{ ...front, state: "applied", history: [model] }],
  });
  await page.route("**/review/decisions?memberId=*", (r) =>
    r.fulfill({
      json: { ...fx.http.historyPage, total: 2, events: [admin, model] },
    }),
  );
  await page.getByRole("button", { name: first.label, exact: true }).click();
  const event = page.getByRole("listitem").filter({ hasText: "LLM 추출" });
  await expect(event).toContainText("적용 완료");
  await expect(event.getByRole("button", { name: "판정 취소" })).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "판정 취소", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: front.title, exact: true }).click();
  const detail = page.getByRole("region", { name: "근거 상세" });
  await expect(detail).toContainText("적용 완료");
  await detail.getByLabel("판정 결과").selectOption("needs_evidence");
  await detail.getByRole("button", { name: "판정 저장" }).click();
  await expect
    .poll(() => ui.commands)
    .toMatchObject([
      { action: "link", itemId: front.itemId, verdict: "needs_evidence" },
    ]);
});
