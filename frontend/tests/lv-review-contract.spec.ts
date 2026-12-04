import { expect, test as base } from "@playwright/test";
import fs from "node:fs/promises";
import { createHash, randomUUID } from "node:crypto";
import {
  mkdir,
  mkdtemp,
  readFile,
  readdir,
  rm,
  stat,
  symlink,
  writeFile,
} from "node:fs/promises";
import { registerHooks } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import {
  loadContractModule,
  loadContractRoute,
  answer,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import { v2Profile } from "./fixtures/lv-stat-v2";

const root = "app/api/lv-stat/admin/review";
const routes = ["members", "items", "variables", "decisions"] as const;

const originals = {
  dir: process.env.CAREER_DATA_DIR,
  namespace: process.env.CAREER_PROFILE_NAMESPACE,
  enabled: process.env.CAREER_LV_STAT,
};
const ns = "review-contract-synthetic";
const nsKey = createHash("sha256").update(ns).digest("hex");
const subject = "review-test-member";
const memberId = createHash("sha256")
  .update(ns + ":" + subject)
  .digest("hex")
  .slice(0, 32);
const session = {
  actor: "review-admin",
  role: "ADMIN",
  email: "test@example.invalid",
  guest: false,
  calls: [] as string[],
};
let dir: string;
let fakes: string;
let authHook: ReturnType<typeof registerHooks>;

// Node의 모듈 해석 캐시는 hook 해제 후에도 남는다. 이 worker fixture가 세션 대역을 쓰는
// API 시험과 실제 역할 조회를 쓰는 기존 계약 시험의 프로세스를 분리한다.
const test = base.extend<object, { reviewSession: void }>({
  reviewSession: [
    async ({}, runTests) => {
      const restore = registerServerOnlyHook();
      fakes = await mkdtemp(path.join(tmpdir(), "lv-review-session-"));
      Object.assign(globalThis, { reviewTestSession: session });
      for (const [name, mocks] of Object.entries({
        store:
          "exports.user = async () => { s.calls.push('user'); return s.actor ? { id: s.actor, email: s.email } : null; }; exports.isGuest = () => s.guest;",
        notices:
          "exports.memberRole = async () => { s.calls.push('role'); return s.role; };",
      })) {
        const source = require.resolve("../lib/server/" + name);
        await writeFile(
          path.join(fakes, name + ".cjs"),
          "Object.assign(exports, require(" +
            JSON.stringify(source) +
            ")); const s = globalThis.reviewTestSession; " +
            mocks,
        );
      }
      authHook = registerHooks({
        resolve(spec, ctx, next) {
          const match = /^@\/lib\/server\/(store|notices)$/.exec(spec);
          if (
            match &&
            (ctx.parentURL?.endsWith("/lv-review.ts") ||
              ctx.parentURL?.includes("/admin/review/"))
          ) {
            return next(path.join(fakes, match[1] + ".cjs"), ctx);
          }
          return next(spec, ctx);
        },
      });
      try {
        await runTests();
      } finally {
        authHook?.deregister();
        Reflect.deleteProperty(globalThis, "reviewTestSession");
        restore();
        await rm(fakes, { recursive: true, force: true });
        for (const [name, val] of Object.entries({
          CAREER_DATA_DIR: originals.dir,
          CAREER_PROFILE_NAMESPACE: originals.namespace,
          CAREER_LV_STAT: originals.enabled,
        })) {
          if (val === undefined) delete process.env[name];
          else process.env[name] = val;
        }
      }
    },
    { scope: "worker", auto: true },
  ],
});
test.beforeEach(async () => {
  dir = await mkdtemp(path.join(tmpdir(), "lv-review-contract-"));
  Object.assign(process.env, {
    CAREER_DATA_DIR: dir,
    CAREER_PROFILE_NAMESPACE: ns,
    CAREER_LV_STAT: "on",
  });
  Object.assign(session, {
    actor: "review-admin",
    email: "test@example.invalid",
    role: "ADMIN",
    guest: false,
  });
  session.calls.length = 0;
});
test.afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

async function call(
  route: (typeof routes)[number],
  query = "",
  body?: unknown,
  origin = "http://test.local",
) {
  const file = path.resolve(root, route, "route.ts");
  const handlers = loadContractRoute(file);
  const method = body === undefined ? "GET" : "POST";
  const request = new Request(
    "http://test.local/api/lv-stat/admin/review/" + route + query,
    {
      method,
      headers: {
        origin,
        host: "test.local",
        "content-type": "application/json",
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    },
  );
  const reply = await answer(await handlers[method](request));
  expect(reply.cacheControl).toBe("private, no-store");
  return reply;
}

test("네 조회와 쓰기는 스위치·세션·역할을 자료와 입력보다 먼저 검사한다", async () => {
  const requests = [
    ...routes.map((route) => () => call(route, "?bad=1")),
    () => call("decisions", "", {}),
  ];
  for (const request of requests) {
    session.calls.length = 0;
    process.env.CAREER_LV_STAT = "off";
    expect((await request()).status).toBe(404);
    expect(session.calls).toEqual([]);
    process.env.CAREER_LV_STAT = "on";
    session.actor = "";
    expect((await request()).status).toBe(401);
    Object.assign(session, { actor: "guest", guest: true });
    expect((await request()).status).toBe(401);
    Object.assign(session, { actor: "member", guest: false, role: "MEMBER" });
    expect((await request()).status).toBe(403);
    const { demoAccount } = loadContractModule("@/lib/server/demo-account");
    Object.assign(session, { email: demoAccount.email, role: "ADMIN" });
    expect((await request()).status).toBe(403);
    Object.assign(session, { email: "test@example.invalid" });
    expect((await request()).status).toBe(400);
  }
  expect(
    (await call("decisions", "", {}, "https://different.invalid")).status,
  ).toBe(403);
});

const jobId = "20000000-0000-4000-8000-000000000001";
const requestId = "10000000-0000-4000-8000-000000000001";
const relativeReview = path.join("review", nsKey);
const reanalyse = { action: "reanalyse", memberId, jobId, requestId };
const received = {
  memberId,
  jobId,
  requestId,
  state: "received",
  code: null,
  decisionId: null,
  revision: null,
  targetJobId: null,
  observedJobId: null,
};

async function put(relative: string, value: unknown) {
  const file = path.join(dir, "lv-stat", relative);
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, JSON.stringify(value));
  return file;
}
async function publish(review?: { analyzedAt: string; ruleRevision: number }) {
  const profile = v2Profile(subject, (p) => {
    p.jobId = jobId;
    p.namespace = ns;
  });
  await put("profiles/" + memberId + ".json", { ...profile, ...review });
  await put("jobs/" + jobId + ".json", {
    id: jobId,
    namespace: ns,
    subjectId: subject,
    login: profile.login,
    input: "",
    createdAt: profile.analyzedAt,
    status: "done",
    profileKey: memberId,
  });
  return profile;
}
const itemsQuery = "?memberId=" + memberId + "&jobId=" + jobId;

test("게시된 프로필의 소유권·키를 대조하고 옛 프로필은 실제 요약만 준다", async () => {
  const profile = await publish();
  expect((await call("members")).body).toMatchObject({
    offset: 0,
    pageSize: 20,
    total: 1,
    members: [
      {
        memberId,
        jobId,
        newAnalysisPending: false,
        detailAvailability: "needsReanalysis",
        counts: {
          open: null,
          pending: null,
          needsEvidence: null,
          needsReanalysis: null,
        },
      },
    ],
  });
  expect((await call("members", "?offset=20")).body.members).toEqual([]);
  const result = await call("items", itemsQuery);
  expect(result.status).toBe(200);
  expect(result.body).toMatchObject({
    memberId,
    jobId,
    catalogRevision: null,
    ruleRevision: 0,
    detailAvailability: "needsReanalysis",
    items: [],
    total: 0,
  });
  expect(result.body.summary).toContainEqual({ category: "F", unknown: 2 });
  expect(JSON.stringify(result.body)).not.toContain(profile.login);
  expect((await call("items", itemsQuery + "&itemId=item-a")).status).toBe(404);
  for (const q of ["?offset=-1", "?extra=1", "?offset=0&offset=1"])
    expect((await call("members", q)).status).toBe(400);
  expect(
    (await call("items", "?memberId=" + "c".repeat(32) + "&jobId=" + jobId))
      .status,
  ).toBe(404);
  await put("profiles/" + memberId + ".json", {
    ...profile,
    namespace: "different",
  });
  expect((await call("members")).body.total).toBe(0);
  expect((await call("items", itemsQuery)).status).toBe(404);
});

test("재수집 명령을 한 번만 비공개 파일로 접수하고 상태를 조회한다", async () => {
  await publish();
  const replies = await Promise.all([
    call("decisions", "", reanalyse),
    call("decisions", "", reanalyse),
  ]);
  for (const reply of replies) {
    expect(reply.status).toBe(202);
    expect(reply.body).toEqual(received);
  }
  expect((await call("decisions", "?requestId=" + requestId)).body).toEqual(
    received,
  );
  const directory = path.join(dir, "lv-stat", relativeReview, "requests");
  expect(await readdir(directory)).toEqual([requestId + ".json"]);
  const file = path.join(directory, requestId + ".json");
  expect((await stat(file)).mode & 0o777).toBe(0o600);
  expect((await stat(directory)).mode & 0o777).toBe(0o700);
  expect(JSON.parse(await readFile(file, "utf8"))).toMatchObject({
    actor: "review-admin",
    namespaceKey: nsKey,
    command: reanalyse,
  });
  expect((await call("decisions", "", { ...reanalyse, lv: 5 })).status).toBe(
    400,
  );
  expect(
    (await call("decisions", "", { ...reanalyse, memberId: "d".repeat(32) }))
      .status,
  ).toBe(409);
  session.actor = "synthetic-admin-2";
  expect((await call("decisions", "", reanalyse)).status).toBe(409);
  expect((await call("decisions", "?memberId=" + memberId)).body).toEqual({
    memberId,
    jobId,
    total: 0,
    pageSize: 20,
    offset: 0,
    events: [],
  });
  process.env.CAREER_PROFILE_NAMESPACE = "different";
  expect((await call("decisions", "?requestId=" + requestId)).status).toBe(404);
});

test("수신 폴더가 일반 디렉터리가 아니면 503으로 응답하고 원문 오류를 숨긴다", async () => {
  await publish();
  const blocked = await put(path.join(relativeReview, "requests"), {});
  const result = await call("decisions", "", reanalyse);
  expect(result.status).toBe(503);
  expect(JSON.stringify(result.body)).not.toContain(blocked);
});

test("다른 계정의 새 요청이 있으면 이전 게시 분석으로 명령을 발행하지 않는다", async () => {
  await publish();
  const next = "30000000-0000-4000-8000-000000000002";
  await put("jobs/" + next + ".json", {
    id: next,
    namespace: ns,
    subjectId: subject,
    login: "synthetic-changed",
    input: "",
    createdAt: "2026-12-01T00:00:00.000Z",
    status: "queued",
  });
  expect((await call("members")).body.members[0].newAnalysisPending).toBe(true);
  expect((await call("decisions", "", reanalyse)).status).toBe(409);
});

// 계약 작성자가 발행한 Python·TypeScript 공용 예제를 사용한다. 배포 소유자에 맞게 합성 핸들과 job만 결속한다.
async function fixture() {
  return JSON.parse(
    await readFile(
      path.resolve("../lv-stat/service/tests/fixtures/lv-review-contract.json"),
      "utf8",
    ),
  );
}
async function currentObservation() {
  const fx = await fixture();
  const owner = { memberId, jobId };
  const ob = { ...fx.observations[0], ...owner, phase2: "done" };
  await publish({ analyzedAt: ob.analyzedAt, ruleRevision: ob.ruleRevision });
  await put(
    path.join(relativeReview, "members", memberId, jobId + ".json"),
    ob,
  );
  await put(path.join(relativeReview, "catalog.json"), fx.catalog);
  return { fx, owner, ob };
}

test("변수 카탈로그는 이전 분류의 L 표시 이름을 통일한다", async () => {
  const { fx } = await currentObservation();
  const { schema, ...publicCatalog } = fx.catalog;
  expect(schema).toBe("lv-review-catalog/1");
  expect((await call("variables")).body).toEqual({
    ...publicCatalog,
    categories: publicCatalog.categories.map((category: { code: string }) =>
      category.code === "L"
        ? { ...category, label: "프로그래밍 언어 활용" }
        : category,
    ),
  });
});

test("목록·상세·변수의 고정 계약과 안전한 pinned 링크를 반환한다", async () => {
  const { fx, owner, ob } = await currentObservation();
  expect((await call("items", itemsQuery)).body).toEqual({
    ...fx.http.itemPage,
    ...owner,
  });
  const itemId = ob.items[0].itemId;
  const detailed = await call("items", itemsQuery + "&itemId=" + itemId);
  expect(detailed.body).toEqual({ ...fx.http.itemDetail, ...owner });
  const privateValue = "private_synthetic_text";
  Object.assign(ob.items[0], {
    label: privateValue,
    title: privateValue,
    secret: privateValue,
  });
  Object.assign(ob.items[0].facts[0], {
    label: privateValue,
    extra: { raw: privateValue },
  });
  Object.assign(ob.items[0].sourceRefs[0], {
    url: "https://example.invalid/",
    label: privateValue,
  });
  fx.catalog.categories[0].label = privateValue;
  fx.catalog.categories[0].variables[0].private = { text: privateValue };
  await put(path.join(relativeReview, "catalog.json"), fx.catalog);
  const obPath = path.join(
    relativeReview,
    "members",
    memberId,
    jobId + ".json",
  );
  await put(obPath, ob);
  const safe = await call("items", itemsQuery + "&itemId=" + itemId);
  expect(safe.body).toEqual(detailed.body);
  expect(JSON.stringify((await call("variables")).body)).not.toContain(
    privateValue,
  );
  for (const mutate of [
    { public: false },
    { path: ".env.synthetic" },
    { commit: "main" },
    { path: "../outside" },
    { repoFullName: "bad/name/extra" },
    { repoFullName: undefined },
    { path: "config/private-key.pem" },
  ]) {
    const changed = structuredClone(ob);
    Object.assign(changed.items[0].sourceRefs[0], mutate);
    await put(obPath, changed);
    const result = await call("items", itemsQuery + "&itemId=" + itemId);
    expect(result.body.sources).toEqual([]);
    expect(result.body.choices[0]).toMatchObject({
      availability: "needsEvidence",
      verdicts: ["needs_evidence"],
      factIds: [],
    });
    expect(
      (
        await call("decisions", "", {
          ...fx.request.command,
          ...owner,
          requestId: randomUUID(),
        })
      ).status,
    ).toBe(422);
    expect(
      (
        await call("decisions", "", {
          ...fx.request.command,
          ...owner,
          requestId: randomUUID(),
          verdict: "needs_evidence",
          selectedFactIds: [],
          semantic: {},
        })
      ).status,
    ).toBe(202);
    for (const fact of result.body.facts) expect(fact.sourceRefIds).toEqual([]);
  }
});
test("공용 예제의 연결·취소와 음성 의미 선택, 판·범위·처리 후 멱등성을 검사한다", async () => {
  const { fx, owner } = await currentObservation();
  const link = { ...fx.commands[0].command, ...owner };
  const initial = { ...fx.commands[0].receipt, ...owner };
  for (const invalid of fx.invalidCommands) {
    const result = await call("decisions", "", {
      ...invalid.command,
      ...owner,
    });
    expect(result.status, invalid.case).toBe(
      invalid.case === "unexpected_final_lv" ? 400 : 422,
    );
  }
  expect(
    (
      await call("decisions", "", {
        ...link,
        selectedFactIds: [link.selectedFactIds[0], link.selectedFactIds[0]],
      })
    ).status,
  ).toBe(400);
  for (const patch of [
    { expectedRuleRevision: 1 },
    { expectedItemRevision: 3 },
    { catalogRevision: "old" },
  ])
    expect((await call("decisions", "", { ...link, ...patch })).status).toBe(
      409,
    );
  expect(
    (await call("decisions", "", { ...link, itemId: "foreign-item" })).status,
  ).toBe(404);
  expect(
    (
      await call("decisions", "", {
        ...link,
        jobId: "30000000-0000-4000-8000-000000000001",
      })
    ).status,
  ).toBe(404);
  expect((await call("decisions", "", link)).body).toEqual(initial);
  const ledger = fx.ledger;
  Object.assign(ledger.decisions[0], owner);
  const finished = ledger.receipts[link.requestId];
  Object.assign(finished, owner);
  function canonical(v: unknown): string {
    if (Array.isArray(v)) return "[" + v.map(canonical).join(",") + "]";
    if (v && typeof v === "object")
      return (
        "{" +
        Object.entries(v)
          .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
          .map(([k, v]) => JSON.stringify(k) + ":" + canonical(v))
          .join(",") +
        "}"
      );
    return JSON.stringify(v);
  }
  finished.commandDigest = createHash("sha256")
    .update(
      canonical({ actor: session.actor, namespaceKey: nsKey, command: link }),
    )
    .digest("hex");
  await put(path.join(relativeReview, "ledger.json"), ledger);
  await rm(
    path.join(
      dir,
      "lv-stat",
      relativeReview,
      "requests",
      link.requestId + ".json",
    ),
  );
  const { commandDigest, ...publicReceipt } = finished;
  expect(commandDigest).toMatch(/^[a-f0-9]{64}$/);
  expect((await call("decisions", "", link)).body).toEqual(publicReceipt);
  expect(
    (await call("decisions", "?requestId=" + link.requestId)).body,
  ).toEqual(publicReceipt);
  expect((await call("decisions", "?memberId=" + memberId)).body).toEqual({
    ...fx.http.historyPage,
    ...owner,
    events: fx.http.historyPage.events.map((e: Record<string, unknown>) => ({
      ...e,
      jobId,
    })),
  });
  expect(
    (await call("decisions", "", { ...link, verdict: "fail" })).status,
  ).toBe(409);
  expect(
    (await call("decisions", "", { ...fx.commands[1].command, ...owner })).body,
  ).toEqual({ ...fx.commands[1].receipt, ...owner });
  expect(
    (
      await call("decisions", "", {
        ...fx.commands[1].command,
        ...owner,
        requestId,
        decisionId: "foreign-decision",
      })
    ).status,
  ).toBe(404);
});
test("파일명·본문과 다른 영수증이나 손상한 원장은 성공으로 처리하지 않는다", async () => {
  const { fx, owner } = await currentObservation();
  const cmd = { ...fx.request.command, ...owner };
  const l = fx.ledger;
  const row = l.receipts[cmd.requestId];
  Object.assign(row, owner);
  l.receipts = { [requestId]: row };
  await put(path.join(relativeReview, "ledger.json"), l);
  expect((await call("decisions", "?requestId=" + cmd.requestId)).status).toBe(
    503,
  );
  l.receipts = [row];
  await put(path.join(relativeReview, "ledger.json"), l);
  expect((await call("decisions", "?requestId=" + cmd.requestId)).status).toBe(
    503,
  );
});
test("합성 저장 자료의 심볼릭 링크와 바뀐 소유자는 발행된 자료로 읽지 않는다", async () => {
  const { fx, owner, ob } = await currentObservation();
  const op = path.join(relativeReview, "members", memberId, jobId + ".json");
  await put(op, { ...ob, memberId: "c".repeat(32) });
  expect(
    (await call("items", itemsQuery + "&itemId=" + ob.items[0].itemId)).status,
  ).toBe(404);
  const target = await put("fixture-only.json", ob);
  const filename = path.join(dir, "lv-stat", op);
  await rm(filename);
  await symlink(target, filename);
  expect(
    (await call("items", itemsQuery + "&itemId=" + ob.items[0].itemId)).status,
  ).toBe(404);
  const profile = path.join(dir, "lv-stat", "profiles", memberId + ".json");
  const saved = JSON.parse(await readFile(profile, "utf8"));
  const mock = await put("synthetic-profile.json", saved);
  await rm(profile);
  await symlink(mock, profile);
  expect((await call("members")).body.total).toBe(0);
  expect(
    (await call("decisions", "", { ...fx.request.command, ...owner })).status,
  ).toBe(404);
});

test("다른 프로젝트의 단위와 민감한 경로는 확인 가능한 판정 입력에서 뺀다", async () => {
  const { fx, owner, ob } = await currentObservation();
  const item = ob.items[0];
  item.optionId = "fe.api_file";
  item.facts.push({ ...item.facts[0], id: "fact-two" });
  item.localUnits.push({
    ...item.localUnits[0],
    factId: "fact-two",
    project: "other-project",
    unitId: "other-unit",
  });
  const op = path.join(relativeReview, "members", memberId, jobId + ".json");
  await put(op, ob);
  const cmd = {
    ...fx.request.command,
    ...owner,
    optionId: item.optionId,
    selectedFactIds: [item.facts[0].id, "fact-two"],
    semantic: {
      routes: [
        ...fx.request.command.semantic.routes,
        { anchorFactId: "fact-two", method: "GET", path: "/other" },
      ],
    },
  };
  expect((await call("decisions", "", cmd)).status).toBe(422);
  const local = cmd.semantic.routes[0];
  expect(
    (
      await call("decisions", "", {
        ...cmd,
        selectedFactIds: [item.facts[0].id],
        semantic: { routes: [{ ...local, path: "/api-token" }] },
      })
    ).status,
  ).toBe(422);
  item.sourceRefs[0].path = "config/api-token.txt";
  await put(op, ob);
  expect(
    (await call("items", itemsQuery + "&itemId=" + item.itemId)).body.sources,
  ).toEqual([]);
});
test("참고 자료는 고정 링크로 열 수 있고 판정 선택에서는 제외된다", async () => {
  const { fx, ob, owner } = await currentObservation();
  const item = ob.items[0];
  const material = {
    ...item.facts[0],
    id: "material",
    kind: "source",
    role: "material",
  };
  Object.assign(item, {
    scope: "unavailable",
    facts: [material],
    localUnits: [],
  });
  await put(
    path.join(relativeReview, "members", memberId, jobId + ".json"),
    ob,
  );
  const detail = (await call("items", itemsQuery + "&itemId=" + item.itemId))
    .body;
  expect(detail.facts.map((f: { id: string }) => f.id)).toEqual([material.id]);
  expect(detail.sources[0].url).toContain(
    "/blob/" + item.sourceRefs[0].commit + "/",
  );
  expect(detail.choices[0]).toMatchObject({
    availability: "needsEvidence",
    factIds: [],
  });
  const requestId = randomUUID();
  expect(
    (
      await call("decisions", "", {
        ...fx.request.command,
        ...owner,
        requestId,
        verdict: "needs_evidence",
        selectedFactIds: [material.id],
        semantic: {},
      })
    ).status,
  ).toBe(422);
});

test("문자열 중간의 발급자 표식은 링크와 의미 입력에서 거절한다", async () => {
  const { fx, ob, owner } = await currentObservation();
  const item = ob.items[0],
    ref = item.sourceRefs[0],
    original = ref.path;
  const file = path.join(relativeReview, "members", memberId, jobId + ".json");
  const route = fx.request.command.semantic.routes[0];
  for (const issuer of ["ghp_", "github_pat_", "sk-ant-", "sk-proj-", "AKIA"]) {
    const value = "prefix" + issuer + "X".repeat(16);
    for (const semantic of [
      { routes: [{ ...route, path: "/" + value }] },
      {
        baas: [
          {
            anchorFactId: route.anchorFactId,
            sdk: "firebase",
            collection: value,
            operation: "getDoc",
          },
        ],
      },
    ]) {
      const requestId = randomUUID();
      expect(
        (
          await call("decisions", "", {
            ...fx.request.command,
            ...owner,
            requestId,
            semantic,
          })
        ).status,
      ).toBe(422);
      await expect(
        stat(
          path.join(
            dir,
            "lv-stat",
            relativeReview,
            "requests",
            requestId + ".json",
          ),
        ),
      ).rejects.toMatchObject({ code: "ENOENT" });
    }
    ref.path = "src/" + value + ".ts";
    await put(file, ob);
    expect(
      (await call("items", itemsQuery + "&itemId=" + item.itemId)).body.sources,
    ).toEqual([]);
    ref.path = original;
    await put(file, ob);
  }
  for (const value of ["task-list", "flask-app"]) {
    ref.path = "src/" + value + ".ts";
    await put(file, ob);
    expect(
      (await call("items", itemsQuery + "&itemId=" + item.itemId)).body.sources,
    ).toHaveLength(1);
    expect(
      (
        await call("decisions", "", {
          ...fx.request.command,
          ...owner,
          requestId: randomUUID(),
          semantic: { routes: [{ ...route, path: "/" + value }] },
        })
      ).status,
    ).toBe(202);
  }
});

test("판정 이력의 실행과 개인 자동 반영은 해당 회원의 근거에서만 읽는다", async () => {
  const { fx, owner, ob } = await currentObservation();
  const otherJob = "30000000-0000-4000-8000-000000000007";
  const foreignId = "b".repeat(32);
  const d = fx.ledger.decisions[0];
  const app = {
    itemId: ob.items[0].itemId,
    decisionId: d.decisionId,
    revision: d.revision,
    source: "auto",
    effect: "applied",
  };
  const op = path.join(relativeReview, "members", memberId, jobId + ".json");
  const lp = path.join(relativeReview, "ledger.json");
  const writer = { ...d, ...owner, jobId: otherJob };
  await put(lp, { ...fx.ledger, decisions: [writer], receipts: {} });
  expect(
    (await call("decisions", "?memberId=" + memberId)).body.events,
  ).toEqual([]);
  Object.assign(writer, { memberId: foreignId, scope: "individual" });
  await put(lp, { ...fx.ledger, decisions: [writer], receipts: {} });
  ob.applications = [app];
  await put(op, ob);
  expect((await call("items", itemsQuery)).body.items[0].state).not.toBe(
    "applied",
  );
  expect(
    (await call("decisions", "?memberId=" + memberId)).body.events,
  ).toEqual([]);
  Object.assign(writer, { memberId, scope: "individual", jobId });
  await put(lp, { ...fx.ledger, decisions: [writer], receipts: {} });
  ob.applications = [{ ...app, source: "admin" }];
  await put(op, ob);
  expect((await call("items", itemsQuery)).body.items[0].state).toBe("applied");
});

test("같은 ID를 두 근거나 출처에 붙인 관측은 판정 명령을 만들 수 없다", async () => {
  const { fx, owner, ob } = await currentObservation();
  for (const field of ["facts", "sourceRefs"]) {
    const copy = structuredClone(ob);
    copy.items[0][field].push({ ...copy.items[0][field][0] });
    await put(
      path.join(relativeReview, "members", memberId, jobId + ".json"),
      copy,
    );
    expect(
      (await call("decisions", "", { ...fx.request.command, ...owner })).status,
    ).toBe(422);
  }
});

test("작업자와 웹이 조건별 사실·단위·SDK 동작을 같은 계약으로 검사한다", async () => {
  const { fx, owner, ob } = await currentObservation();
  const op = path.join(relativeReview, "members", memberId, jobId + ".json");
  for (const example of fx.optionCases) {
    await put(op, { ...ob, items: [example.item] });
    const cmd = { ...example.command, ...owner, requestId: randomUUID() };
    const detail = await call("items", itemsQuery + "&itemId=" + cmd.itemId);
    expect(detail.status, example.case).toBe(200);
    expect(detail.body.choices[0].factIds, example.case).toEqual(
      expect.arrayContaining(cmd.selectedFactIds),
    );
    expect((await call("decisions", "", cmd)).status, example.case).toBe(
      example.valid ? 202 : 422,
    );
  }
  const firebase = fx.optionCases.find(
    (e: { case: string }) => e.case === "firestore_get_count",
  );
  const item = structuredClone(firebase.item);
  item.localUnits[0].baasOperation = "signInWithOtp";
  await put(op, { ...ob, items: [item] });
  for (const [operation, expected] of [
    ["signInWithOtp", 202],
    ["update", 422],
  ] as const) {
    const cmd = {
      ...firebase.command,
      ...owner,
      requestId: randomUUID(),
      semantic: {
        baas: [
          {
            anchorFactId: "f0",
            sdk: "supabase",
            collection: "auth",
            operation,
          },
        ],
      },
    };
    expect((await call("decisions", "", cmd)).status, operation).toBe(expected);
  }
});

test("파일을 발행하는 동안 같은 요청 ID가 다른 명령으로 처리되면 409를 돌려준다", async () => {
  const { fx, owner } = await currentObservation();
  const receipt = {
    ...fx.http.receipt,
    ...owner,
    requestId,
    commandDigest: "0".repeat(64),
    state: "queued",
  };
  const realLink = fs.link;
  fs.link = async (from, to) => {
    // 첫 조회 뒤, 파일을 배타적으로 발행하기 직전에 다른 worker가 원장을 확정하고 파일을 지운 시점.
    await put(path.join(relativeReview, "ledger.json"), {
      schema: "lv-review-ledger/1",
      revision: 0,
      decisions: [],
      receipts: { [requestId]: receipt },
    });
    return realLink(from, to);
  };
  try {
    expect((await call("decisions", "", reanalyse)).status).toBe(409);
  } finally {
    fs.link = realLink;
  }
});

test("프론트 미지원 스택의 고정 출처 다섯 종류를 열고 민감한 이름은 가린다", async () => {
  const { ob } = await currentObservation();
  const item = ob.items[0],
    op = path.join(relativeReview, "members", memberId, jobId + ".json");
  for (const extension of ["astro", "pug", "jade", "marko", "elm"]) {
    for (const filename of ["View", "credentials"]) {
      const source = "src/" + filename + "." + extension;
      item.sourceRefs[0].path = source;
      await put(op, ob);
      const response = await call(
        "items",
        itemsQuery + "&itemId=" + item.itemId,
      );
      expect(response.status).toBe(200);
      const sources = response.body.sources as { url: string }[];
      expect(sources.length).toBe(filename === "View" ? 1 : 0);
      if (filename === "View")
        expect(sources[0].url).toContain(
          "/blob/" + item.sourceRefs[0].commit + "/" + source + "#L",
        );
    }
  }
});

test("저장한 판정과 그 취소, 새 관측의 자동 적용 이력을 구별한다", async () => {
  const { fx, owner, ob } = await currentObservation();
  const source = { ...fx.ledger.decisions[0], ...owner };
  const cancellation = {
    ...source,
    decisionId: "decision-revoked",
    active: false,
    revision: 2,
    supersedes: source.decisionId,
  };
  await put(path.join(relativeReview, "ledger.json"), {
    ...fx.ledger,
    revision: 2,
    decisions: [source, cancellation],
    receipts: {},
  });
  ob.applications = [
    { ...fx.applications[0], itemId: ob.items[0].itemId, source: "auto" },
  ];
  await put(
    path.join(relativeReview, "members", memberId, jobId + ".json"),
    ob,
  );
  const response = await call("decisions", "?memberId=" + memberId);
  expect(response.status).toBe(200);
  expect(response.body.events).toEqual(
    expect.arrayContaining([
      expect.objectContaining({
        decisionId: source.decisionId,
        source: "admin",
        canRevoke: false,
        action: "link",
      }),
      expect.objectContaining({
        decisionId: cancellation.decisionId,
        source: "admin",
        canRevoke: false,
        action: "revoke",
      }),
      expect.objectContaining({
        decisionId: source.decisionId,
        source: "auto",
        canRevoke: false,
        action: "apply",
      }),
    ]),
  );
});

test("게시 프로필과 판·시각이 맞는 관측만 상세·적용 이력·접수에 사용한다", async () => {
  const { fx, owner, ob } = await currentObservation();
  const local = path.join(relativeReview, "members", memberId, jobId + ".json");
  const requests = path.join(dir, "lv-stat", relativeReview, "requests");
  const decision = {
    ...fx.ledger.decisions[0],
    memberId: "b".repeat(32),
    scope: "common",
  };
  await put(path.join(relativeReview, "ledger.json"), {
    ...fx.ledger,
    decisions: [decision],
    receipts: {},
  });
  const application = { ...fx.applications[0], itemId: ob.items[0].itemId };
  const detailQuery = itemsQuery + "&itemId=" + ob.items[0].itemId;
  for (const mismatch of ["ruleRevision", "analyzedAt", "legacy"]) {
    const snapshot = { ...ob, applications: [application] };
    if (mismatch === "ruleRevision") snapshot.ruleRevision++;
    if (mismatch === "analyzedAt")
      snapshot.analyzedAt = "2026-11-29T00:00:00.001Z";
    if (mismatch === "legacy") await publish();
    await put(local, snapshot);
    const page = await call("items", itemsQuery);
    expect(page.body, mismatch).toMatchObject({
      detailAvailability: "needsReanalysis",
      catalogRevision: null,
      total: 0,
      items: [],
    });
    expect(page.body.summary).toContainEqual({ category: "F", unknown: 2 });
    expect((await call("members")).body.members[0].detailAvailability).toBe(
      "needsReanalysis",
    );
    expect((await call("items", detailQuery)).status).toBe(404);
    expect(
      (await call("decisions", "?memberId=" + memberId)).body.events,
    ).toEqual([]);
    const cmd = {
      ...fx.request.command,
      ...owner,
      requestId: randomUUID(),
      expectedRuleRevision: fx.ledger.revision,
    };
    expect((await call("decisions", "", cmd)).status).toBe(404);
    await expect(
      stat(path.join(requests, cmd.requestId + ".json")),
    ).rejects.toMatchObject({ code: "ENOENT" });
  }
  await publish({ analyzedAt: ob.analyzedAt, ruleRevision: ob.ruleRevision });
  await put(local, { ...ob, applications: [application] });
  expect((await call("items", detailQuery)).status).toBe(200);
  expect(
    (await call("decisions", "?memberId=" + memberId)).body.events[0],
  ).toMatchObject({ action: "apply" });
  expect(
    (
      await call("decisions", "", {
        ...fx.request.command,
        ...owner,
        expectedRuleRevision: fx.ledger.revision,
      })
    ).status,
  ).toBe(202);
});

test("백엔드에서 재사용한 DB 깊이와 원래 판정 규칙의 이력 카테고리를 구분한다", async () => {
  const { fx, owner } = await currentObservation();
  const db = fx.optionCases.find(
    (c: { case: string }) => c.case === "db_tuning_coverage",
  );
  const orig = {
    ...fx.ledger.decisions[0],
    ...owner,
    variableId: db.command.variableId,
    optionId: db.command.optionId,
  };
  await put(path.join(relativeReview, "ledger.json"), {
    ...fx.ledger,
    decisions: [orig],
  });
  const r = await call("decisions", "?memberId=" + memberId);
  expect(r.body.events).toEqual([
    expect.objectContaining({
      category: "D",
      variableId: "database.depth",
      action: "link",
    }),
  ]);
});

test("프로필과 관측이 모두 완료된 뒤 현재 항목과 이력에 실제 적용이 나타난다", async () => {
  const { fx, ob } = await currentObservation();
  const profile = JSON.parse(
    await readFile(
      path.join(dir, "lv-stat/profiles", memberId + ".json"),
      "utf8",
    ),
  );
  const decision = {
    ...fx.ledger.decisions[0],
    memberId: "b".repeat(32),
    scope: "common",
  };
  await put(path.join(relativeReview, "ledger.json"), {
    ...fx.ledger,
    decisions: [decision],
    receipts: {},
  });
  const app = {
    ...fx.applications[0],
    itemId: ob.items[0].itemId,
    source: "auto",
  };
  for (const [published, observed] of [
    ["running", "done"],
    ["done", "running"],
    ["cut", "done"],
    ["skipped", "skipped"],
    ["done", "done"],
  ]) {
    await put("profiles/" + memberId + ".json", {
      ...profile,
      phase2: published,
    });
    await put(path.join(relativeReview, "members", memberId, jobId + ".json"), {
      ...ob,
      phase2: observed,
      applications: [app],
    });
    const visible = published === "done" && observed === "done";
    const detail = await call(
      "items",
      itemsQuery + "&itemId=" + ob.items[0].itemId,
    );
    expect(detail.status).toBe(200);
    expect(detail.body.state === "applied").toBe(visible);
    expect(
      detail.body.history.some((e: { action: string }) => e.action === "apply"),
    ).toBe(visible);
    const history = await call("decisions", "?memberId=" + memberId);
    expect(
      history.body.events.some((e: { action: string }) => e.action === "apply"),
    ).toBe(visible);
  }
});

async function modelFixture() {
  const { fx, owner, ob } = await currentObservation();
  const item = { ...ob.items[0], ...owner };
  const app = {
    decisionId: "llm-" + "a".repeat(64),
    revision: 1,
    source: "llm",
    effect: "applied",
    itemId: item.itemId,
    variableId: item.observedVariable,
    optionId: item.optionId,
  };
  const local = path.join(relativeReview, "members", memberId, jobId + ".json");
  const save = (patch: Record<string, unknown> = {}) =>
    put(local, { ...ob, items: [item], modelApplications: [app], ...patch });
  const detail = () => call("items", itemsQuery + "&itemId=" + item.itemId);
  const history = () => call("decisions", "?memberId=" + memberId);
  return { fx, owner, ob, item, app, save, detail, history };
}

test("모델 근거는 원장 없이 실제 적용 이력과 남은 후보 수에 반영한다", async () => {
  const { item, ob, app, save, detail, history } = await modelFixture();
  for (const [effect, remaining, state] of [
    ["applied", false, "applied"],
    ["applied", true, "open"],
    ["needsEvidence", false, "needsEvidence"],
  ] as const) {
    await save({
      items: [{ ...item, hasRemainingCandidates: remaining }],
      modelApplications: [{ ...app, effect }],
    });
    const event = {
      decisionId: app.decisionId,
      revision: 1,
      at: ob.analyzedAt,
      jobId,
      itemId: item.itemId,
      category: "F",
      variableId: "api_calls",
      source: "llm",
      action: "apply",
      state: effect,
      canRevoke: false,
    };
    expect((await detail()).body).toMatchObject({ state, history: [event] });
    expect((await history()).body.events).toEqual([event]);
    expect((await call("members")).body.members[0].counts).toMatchObject({
      open: state === "open" ? 1 : 0,
      needsEvidence: state === "needsEvidence" ? 1 : 0,
    });
  }
});

test("관리자는 모델 판정을 직접 취소할 수 없고 새 수동 판정의 대기·취소 권한을 유지한다", async () => {
  const { fx, owner, app, save, detail, history } = await modelFixture();
  await save();
  const revoke = {
    ...owner,
    requestId: randomUUID(),
    action: "revoke",
    decisionId: app.decisionId,
    expectedRuleRevision: 0,
  };
  expect((await call("decisions", "", revoke)).status).toBe(409);
  expect(
    (await call("decisions", "", { ...fx.request.command, ...owner })).status,
  ).toBe(202);
  const decision = { ...fx.ledger.decisions[0], ...owner };
  const receipt = {
    ...fx.ledger.receipts[decision.requestId],
    ...owner,
    state: "queued",
  };
  await put(path.join(relativeReview, "ledger.json"), {
    ...fx.ledger,
    decisions: [decision],
    receipts: { [decision.requestId]: receipt },
  });
  expect((await detail()).body.state).toBe("pending");
  expect((await history()).body.events).toEqual(
    expect.arrayContaining([
      expect.objectContaining({
        decisionId: decision.decisionId,
        source: "admin",
        canRevoke: true,
      }),
      expect.objectContaining({
        decisionId: app.decisionId,
        source: "llm",
        canRevoke: false,
      }),
    ]),
  );
  expect(
    (
      await call("decisions", "", {
        ...revoke,
        requestId: randomUUID(),
        expectedRuleRevision: fx.ledger.revision,
        decisionId: decision.decisionId,
      })
    ).status,
  ).toBe(202);
});

test("모델 적용은 현재 게시된 회원·작업의 완료 관측과 사전 선택지에만 결속한다", async () => {
  const { ob, item, app, save, history } = await modelFixture();
  for (const patch of [
    { applications: [app], modelApplications: undefined },
    { modelApplications: [{ ...app, effect: "needsEvidence" }, app] },
    {
      modelApplications: [{ ...app, itemId: "other-item" }, app],
      items: [item, { ...item, itemId: "other-item" }],
    },
    ...[
      { source: "admin" },
      { decisionId: "llm-invalid" },
      { revision: 2 },
      { effect: "saved" },
      { itemId: "other" },
      { variableId: "data_io" },
      { optionId: "fe.api_file" },
    ].map((change) => ({ modelApplications: [{ ...app, ...change }] })),
    { items: [{ ...item, jobId: randomUUID() }] },
    { items: [{ ...item, memberId: "b".repeat(32) }] },
    { items: [{ ...item, hasRemainingCandidates: "false" }] },
    { items: [{ ...item, scope: "unavailable" }] },
    { items: [{ ...item, category: "A" }] },
    { catalogRevision: "stale" },
    { ruleRevision: ob.ruleRevision + 1 },
    { analyzedAt: "2026-11-29T00:00:01Z" },
    { phase2: "running" },
    { jobId: randomUUID() },
    { memberId: "b".repeat(32) },
  ]) {
    await save(patch);
    const list = await call("items", itemsQuery);
    expect(list.status).toBe(200);
    expect(list.body.items?.[0]?.state, JSON.stringify(patch)).not.toBe(
      "applied",
    );
    expect((await history()).body.events, JSON.stringify(patch)).toEqual([]);
  }
  await save();
  const profile = await publish({
    analyzedAt: ob.analyzedAt,
    ruleRevision: ob.ruleRevision,
  });
  await put("profiles/" + memberId + ".json", {
    ...profile,
    ruleRevision: ob.ruleRevision,
    analyzedAt: ob.analyzedAt,
    phase2: "running",
  });
  expect((await call("items", itemsQuery)).body.items[0].state).toBe("open");
  expect((await history()).body.events).toEqual([]);
});

test("1판 프로필의 완료 관측은 관리자 적용 이력만 표시한다", async () => {
  const { fx, owner, ob, item, save, detail, history } = await modelFixture();
  const profile = await publish();
  await put("profiles/" + memberId + ".json", {
    ...profile,
    schema: "lv-stat-profile/1",
    phase2: "done",
    analyzedAt: ob.analyzedAt,
    ruleRevision: ob.ruleRevision,
  });
  const adminItem = { ...item, itemId: "admin-item" };
  const decision = {
    ...fx.ledger.decisions[0],
    ...owner,
    itemId: adminItem.itemId,
  };
  await put(path.join(relativeReview, "ledger.json"), {
    ...fx.ledger,
    decisions: [decision],
    receipts: {},
  });
  await save({
    items: [item, adminItem],
    applications: [
      { ...fx.applications[0], source: "admin", itemId: adminItem.itemId },
    ],
  });
  expect((await detail()).body).toMatchObject({ state: "open", history: [] });
  expect((await call("items", itemsQuery)).body.items).toEqual([
    expect.objectContaining({ itemId: item.itemId, state: "open" }),
    expect.objectContaining({ itemId: adminItem.itemId, state: "applied" }),
  ]);
  expect((await history()).body.events).toEqual([
    expect.objectContaining({
      source: "admin",
      decisionId: decision.decisionId,
    }),
  ]);
});
