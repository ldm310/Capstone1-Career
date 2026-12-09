import { expect, test } from "@playwright/test";
import {
  mkdtemp,
  mkdir,
  readFile,
  rm,
  symlink,
  writeFile,
} from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { registerHooks } from "node:module";
import { mock } from "node:test";
import { lstat } from "node:fs/promises";
import { createHash, randomUUID } from "node:crypto";
import {
  answer,
  closeDb,
  fakeRouteSession,
  loadContractModule,
  loadContractRoute,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import { v2Profile, writeProfile } from "./fixtures/lv-stat-v2";
import type { PostingFocus } from "@/types/public-job";
import type {
  PostingDetailEvidence,
  PostingDetailItem,
} from "@/types/posting-detail";
import { emptyWorkspace } from "@/types/workspace";

const marker = "synthetic-sensitive-marker";
import fixture from "../../lv-stat/service/tests/fixtures/posting-detail-protocol.json";
const base = "https://synthetic.invalid/api/lv-stat/posting-detail";
const session = fakeRouteSession("/app/api/lv-stat/posting-detail/route.ts", {
  bodyHelpers: true,
});
const deregister = registerServerOnlyHook();
let temp: string,
  file: string,
  mockDir: string,
  focusHook: ReturnType<typeof registerHooks>;
let sql: DatabaseSync;
const data = globalThis as typeof globalThis & {
  syntheticPostingFocus?: Map<number, PostingFocus[]>;
};
const subject = "synthetic-member";
const keys = [
  "CAREER_DATA_DIR",
  "CAREER_PROFILE_DATABASE_URL",
  "CAREER_PROFILE_NAMESPACE",
  "CAREER_LV_STAT",
] as const;
const previous = keys.map((key) => process.env[key]);
const current = (id = subject) =>
  v2Profile(id, (p) => {
    p.labels.push(marker);
    p.categories.L.variables = {
      "prog.commits:Python": { value: 7, stage: 2, unknown: false },
    };
    p.categories.O.variables = {
      "deploy.repos": { value: 2, stage: 2, unknown: false },
    };
    p.categories.E.variables = {
      "dataeng.dags": { value: 2, stage: 2, unknown: false },
    };
    p.categories.F.variables = {
      events: { value: 10, stage: 2, unknown: false },
    };
    p.categories.B.byTech[marker] = { lv: 3, repos: 1, unknown: 0 };
    p.memberEvidence = {
      schema: "lv-stat-member-evidence/1",
      jobId: p.jobId,
      analyzedAt: p.analyzedAt,
      variables: {
        "deploy.repos": {
          aggregation: "sum",
          availability: "available",
          repositories: [
            { name: "synthetic-one/synthetic-part", value: 1 },
            { name: "synthetic-two/synthetic-part", value: 1 },
          ],
        },
      },
    };
  });
test.beforeAll(async () => {
  await session.install();
  mockDir = await mkdtemp(path.join(tmpdir(), "detail-focus-"));
  const fake = path.join(mockDir, "pool.cjs");
  await writeFile(
    fake,
    "exports.profilePool=()=>({query:async (query,[id])=>({rows:globalThis.syntheticPostingFocus.get(id)??[]})});",
  );
  focusHook = registerHooks({
    resolve: (s, c, next) =>
      next(
        c.parentURL?.endsWith("/posting-focus.ts") &&
          s === "@/lib/server/posting-levels"
          ? fake
          : s,
        c,
      ),
  });
});
test.afterAll(async () => {
  focusHook.deregister();
  deregister();
  await session.teardown();
  await rm(mockDir, { recursive: true, force: true });
});
test.beforeEach(async () => {
  closeDb();
  session.reset();
  session.member(subject);
  delete process.env.CAREER_PROFILE_DATABASE_URL;
  temp = await mkdtemp(path.join(tmpdir(), "detail-contract-"));
  Object.assign(process.env, {
    CAREER_LV_STAT: "on",
    CAREER_DATA_DIR: temp,
    CAREER_PROFILE_NAMESPACE: "staging",
  });
  data.syntheticPostingFocus = new Map([
    [17, structuredClone(fixture.focus)],
    [18, structuredClone(fixture.focus)],
  ]);
  await writeProfile(temp, current());
  const dir = path.join(temp, "lv-stat", "detail");
  await mkdir(dir, { recursive: true, mode: 0o700 });
  file = path.join(dir, "queue.sqlite");
  await writeFile(file, "", { mode: 0o600 });
  sql = new DatabaseSync(file);
  const spec = await readFile(
    "../lv-stat/docs/superpowers/specs/2026-12-03-posting-detail-protocol.md",
    "utf8",
  );
  sql.exec(spec.replaceAll("\r\n", "\n").split("```sql\n")[1].split("```")[0]);
  sql.prepare("INSERT INTO detail_runtime VALUES(1,1,NULL,?)").run(Date.now());
});
test.afterEach(async () => {
  closeDb();
  if (sql.isOpen) sql.close();
  delete data.syntheticPostingFocus;
  keys.forEach((key, i) => {
    if (previous[i] === undefined) delete process.env[key];
    else process.env[key] = previous[i];
  });
  await rm(temp, { recursive: true, force: true });
});
async function request(
  method = "GET",
  input: unknown = "jobId=be:17",
  origin = "https://synthetic.invalid",
  headers: Record<string, string> = {},
) {
  const url = method === "GET" ? base + "?" + input : base;
  const route = loadContractRoute("@/app/api/lv-stat/posting-detail/route");
  const response = await route[method](
    new Request(url, {
      method,
      headers: {
        origin,
        host: "synthetic.invalid",
        "content-type": "application/json",
        ...headers,
      },
      ...(method === "POST" ? { body: JSON.stringify(input) } : {}),
    }),
  );
  expect(response.headers.get("x-lv-member-checked")).toBe(
    response.ok && headers["x-lv-member"] ? "1" : null,
  );
  const result = await answer(response);
  expect(result.cacheControl).toBe("private, no-store");
  return result;
}
async function post(id = 17, retry?: boolean) {
  const read = await request("GET", "jobId=be:" + id);
  const key = read.body.evaluation?.contextKey;
  return request(
    "POST",
    { jobId: "be:" + id, retry },
    undefined,
    key ? { "if-match": '"' + key + '"' } : {},
  );
}
function conditionalPost(match?: string, retry = false, member?: string) {
  return request("POST", { jobId: "be:17", retry }, undefined, {
    ...(match !== undefined && { "if-match": match }),
    ...(member !== undefined && { "x-lv-member": member }),
  });
}
function admissionSnapshot() {
  const local = loadContractModule("@/lib/server/store").db();
  return {
    jobs: sql.prepare("SELECT * FROM detail_jobs ORDER BY cache_key").all(),
    spend: sql
      .prepare("SELECT * FROM detail_spend ORDER BY cache_key,attempt")
      .all(),
    attempts: local.prepare("SELECT * FROM attempts ORDER BY key").all(),
  };
}
const row = () => sql.prepare("SELECT * FROM detail_jobs").get()!;
const count = () => sql.prepare("SELECT COUNT(*) n FROM detail_jobs").get()!.n;
const result = (id: string) => ({
  items: [
    {
      seq: 1,
      score: 70,
      coverage: "partial",
      evidenceIds: [id],
      gaps: ["integration"],
    },
    {
      seq: 2,
      score: 0,
      coverage: "none",
      evidenceIds: [],
      gaps: ["insufficient_evidence"],
    },
  ],
});
function complete(value: unknown) {
  sql
    .prepare(
      "UPDATE detail_jobs SET status='complete',result_json=?,updated_at=?",
    )
    .run(JSON.stringify(value), Date.now());
}
function pdf(owner = subject, simulated = false) {
  const { db, saveWorkspace } = loadContractModule("@/lib/server/store");
  const doc = randomUUID(),
    run = randomUUID();
  const state = structuredClone(emptyWorkspace);
  db()
    .prepare("INSERT INTO documents VALUES(?,?,?,?,?,?)")
    .run(doc, owner, marker, "application/pdf", Buffer.from(""), marker);
  state.documents = [{ id: doc, name: marker, at: "2030-01-01T00:00:00Z" }];
  const finding = {
    id: randomUUID(),
    skill: "Python",
    type: "career" as const,
    title: marker,
    url: "/documents/" + doc + "#L1",
    quote: marker,
    detectedAt: "2030-01-01T00:00:00Z",
  };
  state.runs = [
    {
      id: run,
      sourceId: "document:" + doc,
      simulated,
      title: marker,
      at: finding.detectedAt,
      findings: [finding, { ...finding, id: randomUUID(), skill: marker }],
    },
  ];
  saveWorkspace(subject, state);
  return { doc, run };
}
test("세션과 출처만 신뢰하며 조회로 작업을 예약하지 않는다", async () => {
  process.env.CAREER_LV_STAT = "off";
  expect((await request()).status).toBe(404);
  process.env.CAREER_LV_STAT = "on";
  session.as(null);
  expect((await request()).status).toBe(401);
  session.guest("fixture-guest");
  expect((await post()).status).toBe(401);
  session.as({
    id: "demo",
    email: loadContractModule("@/lib/server/demo-account").demoAccount.email,
    name: "합성",
  });
  expect((await post()).status).toBe(403);
  session.member(subject);
  expect(
    (await request("POST", { jobId: "be:17" }, "https://else.invalid")).status,
  ).toBe(403);
  expect(
    (await request("POST", { jobId: "be:17" }, "http://synthetic.invalid"))
      .status,
  ).toBe(403);
  for (const body of [
    { jobId: "be:17", subjectId: "other" },
    { jobId: "be:17", score: 100 },
    { jobId: "be:17", retry: "yes" },
    { jobId: "be:01" },
    { jobId: "be:9007199254740992" },
  ])
    expect((await request("POST", body)).status).toBe(400);
  for (const query of [
    "jobId=be:17&subjectId=other",
    "jobId=be:17&jobId=be:17",
    "jobId=be:17%0A",
  ])
    expect((await request("GET", query)).status).toBe(400);
  expect((await request()).body.evaluation.status).toBe("absent");
  expect(count()).toBe(0);
  expect((await post(19)).body.evaluation.status).toBe("no_criteria");
  expect(count()).toBe(0);
});
test("동시 예약은 한 행이고 완료 결과의 기준과 검증 근거만 결합한다", async () => {
  const answers = await Promise.all([post(), post(), post()]);
  expect(answers.map((x) => x.body.evaluation.status)).toEqual([
    "queued",
    "queued",
    "queued",
  ]);
  expect(count()).toBe(1);
  const stored = row(),
    packet = JSON.parse(String(stored.packet_json));
  expect(stored.packet_json).not.toContain(marker);
  expect(stored.packet_json).not.toContain("synthetic-user");
  expect(stored.packet_json).not.toContain("합성 기준");
  expect(packet.availability).toBe("partial");
  expect(stored.packet_json).not.toContain("synthetic-part");
  const deployment = packet.evidence.find(
    (e: PostingDetailEvidence) =>
      e.label === "배포 저장소 수" && e.category === "O",
  );
  complete(result(deployment.id));
  expect(
    (await request()).body.evaluation.items[0].evidence[0].sources,
  ).toContainEqual({
    name: "synthetic-one/synthetic-part",
    href: "https://github.com/synthetic-one/synthetic-part",
  });
  expect(
    new Set(packet.evidence.map((e: PostingDetailEvidence) => e.category)),
  ).toEqual(new Set("LOBEDFA".split("")));
  expect(packet.evidence).toContainEqual(
    expect.objectContaining({ label: "Python 커밋 수", value: 7, level: 2 }),
  );
  expect(stored.evidence_hash).toBe(
    createHash("sha256").update(String(stored.packet_json)).digest("hex"),
  );
  expect(stored.focus_hash).toBe(fixture.focusHash);
  complete(result(packet.evidence[0].id));
  const got = (await request()).body.evaluation;
  expect(got.status).toBe("complete");
  expect(got.items.map((x: { score: number }) => x.score)).toEqual([70, 0]);
  expect(got.items[0].evidence[0].label).toBe(packet.evidence[0].label);
  expect(got.items[0].gaps[0]).not.toBe("integration");
  expect(JSON.stringify(got)).not.toContain(String(stored.subject_key));
  expect((await post()).body.evaluation.status).toBe("complete");
  data.syntheticPostingFocus!.get(17)![0].criterion = "합성 교체";
  expect((await request()).body.evaluation.status).toBe("absent");
  expect((await request("GET", "jobId=be:18")).body.evaluation.status).toBe(
    "absent",
  );
  session.member("other");
  expect((await request()).body.evaluation.status).toBe("no_analysis");
  process.env.CAREER_PROFILE_NAMESPACE = "other";
  session.member(subject);
  expect((await request()).body.evaluation.status).toBe("no_analysis");
});
test("조회 지문은 같은 평가에서 유지되고 회원·개인 자료·기준마다 달라진다", async () => {
  const getKey = async () => {
    const got = (await request()).body.evaluation;
    expect(got.status).toBe("absent");
    expect(got.contextKey).toEqual(expect.stringMatching(/^[a-f0-9]{64}$/));
    return got.contextKey;
  };
  const first = await getKey();
  expect(await getKey()).toBe(first);
  pdf();
  const doc = await getKey();
  data.syntheticPostingFocus!.get(17)![0].criterion = "합성 새 기준";
  const focus = await getKey();
  const profile = current();
  profile.aiTool.prStage = 3;
  await writeProfile(temp, profile);
  const analysis = await getKey();
  const other = "synthetic-other-member";
  await writeProfile(temp, current(other));
  session.member(other);
  const member = await getKey();
  expect(new Set([first, doc, focus, analysis, member]).size).toBe(5);
  expect(count()).toBe(0);
  expect(sql.prepare("SELECT COUNT(*) n FROM detail_spend").get()!.n).toBe(0);
  const queued = (await post()).body.evaluation;
  expect(queued.contextKey).toBe(member);
  expect(row().cache_key).toBe(member);
  complete(result("e0001"));
  expect((await request()).body.evaluation.contextKey).toBe(member);
});
for (const change of ["회원", "PDF", "기준"] as const) {
  test(`${change} 교체 후 이전 지문의 접수는 현재 상태와 비용·입장 횟수를 변경하지 않는다`, async () => {
    await post();
    sql.exec(
      "UPDATE detail_jobs SET status='failed', error_code='interrupted'",
    );
    const failed = (await request()).body.evaluation;
    expect(failed.status).toBe("failed");
    const initial = failed.contextKey;
    if (change === "회원") {
      const other = "synthetic-next-member";
      await writeProfile(temp, current(other));
      session.member(other);
    } else if (change === "PDF") pdf();
    else data.syntheticPostingFocus!.get(17)![0].criterion = "합성 새 기준";
    const key = (await request()).body.evaluation.contextKey;
    expect(key).not.toBe(initial);
    for (const status of ["absent", "queued", "failed", "complete"] as const) {
      if (status === "queued")
        expect((await conditionalPost('"' + key + '"')).status).toBe(202);
      if (status === "failed") {
        sql
          .prepare(
            "UPDATE detail_jobs SET status='failed', error_code='interrupted' WHERE cache_key=?",
          )
          .run(key);
        sql
          .prepare("INSERT INTO detail_spend VALUES(?,1,1,NULL,?)")
          .run(key, Date.now());
      }
      if (status === "complete")
        sql
          .prepare(
            "UPDATE detail_jobs SET status='complete',result_json=? WHERE cache_key=?",
          )
          .run(JSON.stringify(result("e0001")), key);
      const before = admissionSnapshot();
      for (const retry of [false, true]) {
        const stale = await conditionalPost('"' + initial + '"', retry);
        expect.soft(stale.status).toBe(412);
        expect.soft(stale.body.evaluation).toBeUndefined();
        expect(admissionSnapshot()).toEqual(before);
      }
    }
  });
}
test("구판 접수와 불량 조건은 입장하지 않고 같은 지문의 명시 재시도만 실패 행을 바꾼다", async () => {
  const key = (await request()).body.evaluation.contextKey;
  const tag = '"' + key + '"';
  const before = admissionSnapshot();
  expect.soft((await conditionalPost()).body.evaluation).toMatchObject({
    status: "unavailable",
    message: expect.stringContaining("새로고침"),
  });
  for (const match of [
    key,
    "*",
    "W/" + tag,
    tag + ", " + tag,
    tag.toUpperCase(),
    "",
  ])
    expect.soft((await conditionalPost(match)).status).toBe(412);
  expect(admissionSnapshot()).toEqual(before);
  expect((await conditionalPost(tag)).status).toBe(202);
  const queued = admissionSnapshot();
  expect((await conditionalPost()).body.evaluation.status).toBe("queued");
  expect((await conditionalPost(tag, true)).body.evaluation.status).toBe(
    "queued",
  );
  expect(admissionSnapshot()).toEqual(queued);
  sql.exec("UPDATE detail_jobs SET status='failed',error_code='interrupted'");
  const failed = admissionSnapshot();
  expect((await conditionalPost()).body.evaluation.status).toBe("failed");
  expect(
    (await conditionalPost(undefined, true)).body.evaluation,
  ).toMatchObject({
    status: "unavailable",
    message: expect.stringContaining("새로고침"),
  });
  expect(admissionSnapshot()).toEqual(failed);
  expect((await conditionalPost(tag, true)).body.evaluation.status).toBe(
    "queued",
  );
  expect(row().cache_key).toBe(key);
  expect(admissionSnapshot().attempts[0].count).toBe(2);
});
test("상세 조회와 접수의 기대 회원은 조회 대상을 바꿀 수 없다", async () => {
  const read = () =>
    request("GET", "jobId=be:17", undefined, { "x-lv-member": subject });
  const own = await read();
  const tag = '"' + own.body.evaluation.contextKey + '"';
  expect(own.body.evaluation.status).toBe("absent");
  const before = admissionSnapshot();
  session.member("synthetic-next-member");
  expect((await read()).status).toBe(412);
  expect((await conditionalPost(tag, false, subject)).status).toBe(412);
  expect(admissionSnapshot()).toEqual(before);
  session.member(subject);
  expect((await conditionalPost(tag, false, subject)).status).toBe(202);
});
test("입장 잠금을 기다리는 사이 기준이 교체되면 같은 지문도 거절한다", async () => {
  const tag = '"' + (await request()).body.evaluation.contextKey + '"';
  const before = admissionSnapshot();
  const original = DatabaseSync.prototype.exec;
  const intercept = mock.method(
    DatabaseSync.prototype,
    "exec",
    function (this: DatabaseSync, query: string) {
      if (query === "BEGIN IMMEDIATE")
        data.syntheticPostingFocus!.get(17)![0].criterion = "합성 교체";
      return original.call(this, query);
    },
  );
  try {
    expect.soft((await conditionalPost(tag)).status).toBe(412);
    expect(admissionSnapshot()).toEqual(before);
  } finally {
    intercept.mock.restore();
  }
});
test("입장이 끝난 직후 기준이 교체되면 이전 접수는 유지하고 읽기 전용 복구를 알린다", async () => {
  const key = (await request()).body.evaluation.contextKey;
  const original = DatabaseSync.prototype.exec;
  const intercept = mock.method(
    DatabaseSync.prototype,
    "exec",
    function (this: DatabaseSync, query: string) {
      const answer = original.call(this, query);
      if (query === "COMMIT")
        data.syntheticPostingFocus!.get(17)![0].criterion = "합성 새 기준";
      return answer;
    },
  );
  try {
    const accepted = await conditionalPost('"' + key + '"');
    expect(accepted.status).toBe(200);
    expect(accepted.body.evaluation).toMatchObject({ status: "unavailable" });
    expect(accepted.body.evaluation.contextKey).toBeUndefined();
    expect(row().cache_key).toBe(key);
    expect((await request()).body.evaluation.status).toBe("absent");
    expect(count()).toBe(1);
  } finally {
    intercept.mock.restore();
  }
});
test("새 프로필 원본과 삭제 표식은 이전 결과를 숨기고 DELETE는 패킷만 지운다", async () => {
  await post();
  const old = row();
  const p = current();
  sql
    .prepare("INSERT INTO detail_spend VALUES(?,1,1,NULL,?)")
    .run(old.cache_key, Date.now());
  complete(result("e0001"));
  const profile = await writeProfile(temp, p);
  await writeFile(profile, JSON.stringify(p, null, 2));
  expect((await request()).body.evaluation.status).toBe("absent");
  await loadContractModule("@/lib/server/lv-stat").deleteAnalysis(
    "staging",
    subject,
    p.jobId,
  );
  await writeProfile(temp, p);
  expect((await post()).body.evaluation.status).toBe("no_analysis");
  expect(count()).toBe(0);
  expect(sql.prepare("SELECT COUNT(*) n FROM detail_spend").get()!.n).toBe(1);
});
test("소유 문서의 현존 서버 추출 정규 기술만 자기서술로 포함하고 삭제 즉시 결과를 숨긴다", async () => {
  const { doc, run } = pdf();
  await post();
  const packet = JSON.parse(String(row().packet_json));
  expect(packet.documents).toEqual([{ documentId: doc, runId: run }]);
  expect(
    packet.evidence.filter(
      (e: PostingDetailEvidence) => e.kind === "document_claim",
    ),
  ).toEqual([expect.objectContaining({ label: "Python" })]);
  expect(row().packet_json).not.toContain(marker);
  const id = packet.evidence.find(
    (e: PostingDetailEvidence) => e.kind === "document_claim",
  ).id;
  const only = result(id);
  Object.assign(only.items[0], { score: 100, coverage: "full", gaps: [] });
  complete(only);
  expect((await request()).body.evaluation.status).toBe("failed");
  complete(result(id));
  expect((await request()).body.evaluation.status).toBe("complete");
  loadContractModule("@/lib/server/store")
    .db()
    .prepare("DELETE FROM documents WHERE id=?")
    .run(doc);
  expect((await request()).body.evaluation.status).toBe("absent");
  sql.exec("DELETE FROM detail_jobs");
  pdf("other");
  await post();
  expect(JSON.parse(String(row().packet_json)).documents).toEqual([]);
  sql.exec("DELETE FROM detail_jobs");
  pdf(subject, true);
  await post();
  expect(JSON.parse(String(row().packet_json)).documents).toEqual([]);
});
test("저장 결과 형식과 ID·점수·문맥 필드를 모두 확인한다", async () => {
  await post();
  for (const item of [
    { seq: 3 },
    { score: 101 },
    { score: -1 },
    { score: 0.2 },
    { evidenceIds: ["e9999"] },
    { evidenceIds: [] },
    { evidenceIds: ["e0001", "e0001"] },
    { gaps: [marker] },
    { score: 100 },
    { coverage: "none" },
    { explanation: marker },
  ]) {
    const value = result("e0001");
    Object.assign(value.items[0], item);
    complete(value);
    const evaluation = (await request()).body.evaluation;
    expect(evaluation.status).toBe("failed");
    expect(evaluation.items[0].score).toBeUndefined();
    expect(JSON.stringify(evaluation)).not.toContain(marker);
  }
  complete(result("e0001"));
  sql.exec("UPDATE detail_jobs SET packet_json='{}'");
  expect((await request()).body.evaluation.status).not.toBe("complete");
});
test("0점은 충족 근거 없음으로만 게시하고 확인한 0의 출처 ID를 보존한다", async () => {
  const p = current();
  p.categories.F.variables = { events: { value: 0, stage: 0, unknown: false } };
  await writeProfile(temp, p);
  await post();
  const packet = JSON.parse(String(row().packet_json));
  const zero = packet.evidence.find(
    (e: PostingDetailEvidence) => e.label === "이벤트 처리 수" && e.value === 0,
  );
  const value = result("e0001");
  Object.assign(value.items[1], { evidenceIds: [zero.id], gaps: [] });
  for (const coverage of ["full", "partial", "none"]) {
    value.items[1].coverage = coverage;
    complete(value);
    const got = (await request()).body.evaluation;
    if (coverage === "none") {
      expect(got.status).toBe("complete");
      expect(got.items[1].evidence).toMatchObject([{ id: zero.id, value: 0 }]);
    } else {
      expect.soft(got.status).toBe("failed");
      expect.soft(got.message).toBe("평가 결과를 확인할 수 없어요.");
      expect
        .soft(got.items.every((i: PostingDetailItem) => i.score === undefined))
        .toBe(true);
    }
  }
});
test("실패만 명시적으로 재시도하고 동시 개수·15분 6회·작업자 heartbeat를 확인한다", async () => {
  await post();
  expect((await post(18)).status).toBe(409);
  sql.exec("UPDATE detail_jobs SET status='failed',error_code='interrupted'");
  expect((await post()).body.evaluation.status).toBe("failed");
  expect((await post(17, true)).body.evaluation.status).toBe("queued");
  for (let i = 2; i < 6; i++) {
    sql.exec("UPDATE detail_jobs SET status='failed'");
    expect((await post(17, true)).body.evaluation.status).toBe("queued");
  }
  sql.exec("UPDATE detail_jobs SET status='failed'");
  expect((await post(17, true)).status).toBe(429);
  sql.exec("DELETE FROM detail_jobs; UPDATE detail_runtime SET updated_at=0");
  expect((await post()).body.evaluation.status).toBe("unavailable");
  expect(count()).toBe(0);
});
test("프로필 및 큐 symlink·손상과 살아 있지 않은 작업자에서 점수가 노출되지 않는다", async () => {
  await post();
  sql.exec("UPDATE detail_runtime SET updated_at=0");
  expect((await request()).body.evaluation.status).toBe("unavailable");
  sql.close();
  await rm(file);
  await symlink(path.join(temp, "private-target"), file);
  expect((await request()).body.evaluation.status).toBe("unavailable");
  await rm(file);
  await writeFile(file, "broken", { mode: 0o600 });
  expect((await request()).body.evaluation.status).toBe("unavailable");
  const profile = await writeProfile(temp, current());
  await rm(profile);
  await symlink(file, profile);
  expect((await request()).body.evaluation.status).toBe("unavailable");
});
test("공용 벡터의 정렬·Unicode·원본 바이트는 양쪽에서 같은 키를 만든다", () => {
  const { detailContext } = loadContractModule(
    "@/lib/server/posting-detail-input",
  );
  expect(
    detailContext(
      fixture.subjectKey,
      fixture.jobId,
      fixture.focus,
      fixture.packetJson,
    ),
  ).toMatchObject({
    focusHash: fixture.focusHash,
    evidenceHash: fixture.evidenceHash,
    cacheKey: fixture.cacheKey,
  });
});

test("삭제와 입장이 겹쳐도 개인 패킷을 다시 만들지 않는다", async () => {
  const p = current();
  const key = loadContractModule("@/lib/server/lv-stat").profileKey(
    "staging",
    subject,
  );
  const markerDir = path.join(temp, "lv-stat", "deleted");
  await mkdir(markerDir, { mode: 0o700 });
  const { writeFileSync } = await import("node:fs");
  const original = DatabaseSync.prototype.exec;
  let removed = false;
  const intercept = mock.method(
    DatabaseSync.prototype,
    "exec",
    function (this: DatabaseSync, query: string) {
      if (!removed && query === "BEGIN IMMEDIATE") {
        removed = true;
        writeFileSync(
          path.join(markerDir, key + ".json"),
          JSON.stringify({
            analysisId: p.jobId,
            through: 0,
            jobId: null,
            profileId: p.jobId,
          }),
          { mode: 0o600 },
        );
      }
      return original.call(this, query);
    },
  );
  try {
    expect((await post()).status).toBe(412);
    expect(removed).toBe(true);
    expect(count()).toBe(0);
  } finally {
    intercept.mock.restore();
  }
});

test("입장 대기 중 문서 추출 내용이 바뀌면 이전 패킷을 예약하지 않는다", async () => {
  const { doc } = pdf();
  const { db } = loadContractModule("@/lib/server/store");
  const local = db();
  const original = DatabaseSync.prototype.exec;
  let changed = false;
  const intercept = mock.method(
    DatabaseSync.prototype,
    "exec",
    function (this: DatabaseSync, query: string) {
      if (!changed && query === "BEGIN IMMEDIATE") {
        changed = true;
        local.prepare("DELETE FROM documents WHERE id=?").run(doc);
      }
      return original.call(this, query);
    },
  );
  try {
    expect((await post()).status).toBe(412);
    expect(changed).toBe(true);
    expect(count()).toBe(0);
  } finally {
    intercept.mock.restore();
  }
});
test("조회 중 문서가 삭제되면 이전 지문이나 완료 점수를 내보내지 않는다", async () => {
  const local = loadContractModule("@/lib/server/store").db();
  const original = DatabaseSync.prototype.prepare;
  for (const cached of [false, true]) {
    const { doc } = pdf();
    if (cached) {
      await post();
      complete(result("e0001"));
    }
    let changed = false;
    const intercept = mock.method(
      DatabaseSync.prototype,
      "prepare",
      function (this: DatabaseSync, query: string) {
        if (!changed && query.includes("SELECT * FROM detail_jobs")) {
          changed = true;
          local.prepare("DELETE FROM documents WHERE id=?").run(doc);
        }
        return original.call(this, query);
      },
    );
    try {
      const { status, contextKey } = (await request()).body.evaluation;
      expect(status).toBe("unavailable");
      expect(contextKey).toBeUndefined();
      expect(changed).toBe(true);
    } finally {
      intercept.mock.restore();
    }
  }
});
test("PDF만, 중단된 일부 분석, 잘못된 변수와 백엔드 게이트를 구분한다", async () => {
  const p = current(),
    filename = await writeProfile(temp, p);
  pdf();
  await rm(filename);
  expect((await post()).body.evaluation.status).toBe("no_analysis");
  const vars = {
    "backend.gate": { value: 0, stage: null, unknown: false },
    "backend.api": { value: 4, stage: null, unknown: false },
  };
  p.categories.B.variables = vars;
  p.phase2 = "cut";
  p.categories.F.variables = {
    events: { value: 10, stage: 2, unknown: true },
    api_calls: { value: 0, stage: 0, unknown: true },
    data_io: { value: null, stage: null, unknown: true },
    unknownVariable: { value: 30, stage: 3, unknown: false },
  };
  p.memberEvidence = {
    schema: "lv-stat-member-evidence/1",
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    variables: {
      events: {
        aggregation: "sum",
        availability: "partial",
        repositories: [{ name: "synthetic-one/synthetic-part", value: 10 }],
      },
    },
  };
  p.categories.O.variables = {
    "deploy.repos": { value: 2, stage: 5, unknown: false },
  };
  await writeProfile(temp, p);
  await post();
  const packet = JSON.parse(String(row().packet_json));
  expect(packet.availability).toBe("partial");
  expect(packet.evidence).not.toContainEqual(
    expect.objectContaining({
      kind: "code_metric",
      category: "B",
      label: "API",
    }),
  );
  const events = packet.evidence.filter(
    (e: PostingDetailEvidence) =>
      e.category === "F" && e.kind === "code_metric",
  );
  expect(events).toEqual([
    expect.objectContaining({
      label: "이벤트 처리 수 (일부 확인)",
      value: 10,
      level: 2,
    }),
  ]);
  complete(result(events[0].id));
  expect((await request()).body.evaluation.items[0].evidence).toMatchObject([
    {
      ...events[0],
      sources: [
        {
          name: "synthetic-one/synthetic-part",
          href: "https://github.com/synthetic-one/synthetic-part",
        },
      ],
    },
  ]);
  expect(packet.evidence).not.toContainEqual(
    expect.objectContaining({ category: "O", label: "배포 저장소 수" }),
  );
});
test("전체 20건과 비공개 DB 부속파일·꺼진 워커·고장난 기준은 안전하게 거절한다", async () => {
  await post();
  sql.exec("UPDATE detail_jobs SET subject_key='synthetic-0'");
  const copy = sql.prepare(
    "INSERT INTO detail_jobs(cache_key,subject_key,job_id,policy_version,focus_hash,evidence_hash,packet_json,status,created_at,updated_at) SELECT ?,?,job_id,policy_version,focus_hash,evidence_hash,packet_json,status,created_at,updated_at FROM detail_jobs LIMIT 1",
  );
  for (let i = 1; i < 20; i++) copy.run("synthetic-" + i, "synthetic-" + i);
  expect((await post(18)).status).toBe(503);
  expect(count()).toBe(20);
  sql.exec("DELETE FROM detail_jobs; UPDATE detail_runtime SET enabled=0");
  expect((await post()).body.evaluation.status).toBe("unavailable");
  expect(count()).toBe(0);
  await symlink(path.join(temp, "hidden"), file + "-wal");
  expect((await post()).body.evaluation.status).toBe("unavailable");
  expect((await lstat(file + "-wal")).isSymbolicLink()).toBe(true);
  await rm(file + "-wal");
  data.syntheticPostingFocus!.set(17, [
    { seq: 1, focus: "합성", criterion: "합성" },
    { seq: 1, focus: "합성", criterion: "합성" },
  ]);
  expect((await post()).body.evaluation.status).toBe("unavailable");
  expect(count()).toBe(0);
});

test("새 예약이 불가능한 설정과 끊긴 작업자를 별도 메시지로 반환한다", async () => {
  sql.exec("UPDATE detail_runtime SET enabled=0,reason='no_key'");
  const off = (await post()).body.evaluation;
  sql.exec("UPDATE detail_runtime SET enabled=1,updated_at=0");
  const offline = (await post()).body.evaluation;
  expect(off.status).toBe("unavailable");
  expect(offline.status).toBe("unavailable");
  expect(off.message).not.toBe(offline.message);
  expect(count()).toBe(0);
});
test("조회 도중 같은 seq 기준이 바뀌면 이전 지문이나 점수를 게시하지 않는다", async () => {
  const original = DatabaseSync.prototype.prepare;
  for (const cached of [false, true]) {
    if (cached) {
      await post();
      complete(result("e0001"));
    }
    const intercept = mock.method(
      DatabaseSync.prototype,
      "prepare",
      function (this: DatabaseSync, query: string) {
        if (query.includes("SELECT * FROM detail_jobs"))
          data.syntheticPostingFocus!.get(17)![1].criterion =
            "합성 변경 " + cached;
        return original.call(this, query);
      },
    );
    try {
      const got = (await request()).body.evaluation;
      expect(got.status).not.toBe("complete");
      expect(got.items[0].score).toBeUndefined();
      expect(got.contextKey).toBeUndefined();
    } finally {
      intercept.mock.restore();
    }
  }
});

test("손상된 완료 행은 명시적 재시도로만 재예약하고 정상 완료는 그대로 재사용한다", async () => {
  await post();
  complete(result("e0001"));
  expect((await post(17, true)).body.evaluation.status).toBe("complete");
  const malformed = JSON.stringify(result("e0001")).replace(
    '"score":70',
    '"score":101,"score":70',
  );
  sql.prepare("UPDATE detail_jobs SET result_json=?").run(malformed);
  expect((await request()).body.evaluation.status).toBe("failed");
  expect((await post()).body.evaluation.status).toBe("failed");
  expect((await post(17, true)).body.evaluation.status).toBe("queued");
  expect(count()).toBe(1);
  expect(row().result_json).toBeNull();
  complete({ items: [] });
  expect((await post(17, true)).body.evaluation.status).toBe("queued");
});
test("백엔드 체크 점수와 원래 출처를 연결하고 없는 측정값을 추가하지 않는다", async () => {
  const p = current();
  p.categories.B.variables = {
    "backend.gate": { value: 1, stage: null, unknown: false },
    "backend.api": { value: 0.5, stage: null, unknown: false },
  };
  p.memberEvidence = {
    schema: "lv-stat-member-evidence/1",
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    variables: {
      "backend.api": {
        aggregation: "score",
        availability: "available",
        repositories: [],
        score: {
          earned: 1,
          max: 10,
          cap: null,
          ownPointsZero: false,
          checks: [
            {
              id: "API1",
              points: 1,
              repositories: [{ name: "synthetic-one/synthetic-part" }],
            },
          ],
        },
      },
    },
  };
  await writeProfile(temp, p);
  await post();
  const packet = JSON.parse(String(row().packet_json)),
    check = packet.evidence.find(
      (e: PostingDetailEvidence) => e.kind === "code_check",
    );
  expect(check).toMatchObject({
    category: "B",
    value: 1,
    label: "API 기본 구현",
    unit: "점",
  });
  complete(result(check.id));
  expect(
    (await request()).body.evaluation.items[0].evidence[0].sources,
  ).toEqual([
    {
      name: "synthetic-one/synthetic-part",
      href: "https://github.com/synthetic-one/synthetic-part",
    },
  ]);
  const fresh = current();
  fresh.jobId = randomUUID();
  await writeProfile(temp, fresh);
  expect((await request()).body.evaluation.status).toBe("absent");
});
test("전체 근거 입력이 한도를 넘으면 일부만 넣은 작업을 만들지 않는다", async () => {
  const p = current(),
    languages = JSON.parse(
      await readFile("lib/lv-stat/evidence-languages.json", "utf8"),
    ) as string[];
  p.categories.L.languages = Object.fromEntries(
    languages.map((name) => [name, 1]),
  );
  p.categories.L.variables = Object.fromEntries(
    languages.flatMap((name) =>
      ["prog.commits", "prog.lines", "prog.period"].map((id) => [
        id + ":" + name,
        { value: 1, stage: 1, unknown: false },
      ]),
    ),
  );
  await writeProfile(temp, p);
  expect((await post()).body.evaluation.status).toBe("blocked");
  expect(count()).toBe(0);
});

test("큐 손상으로 정리 재시도가 필요해도 원본 프로필과 이전 점수는 즉시 지운다", async () => {
  const p = current(),
    filename = await writeProfile(temp, p);
  await post();
  sql.close();
  await writeFile(file, "synthetic corruption", { mode: 0o600 });
  const { deleteAnalysis } = loadContractModule("@/lib/server/lv-stat");
  const deletion = deleteAnalysis("staging", subject, p.jobId);
  if (process.getuid) await expect(deletion).rejects.toThrow();
  else await deletion;
  await expect(lstat(filename)).rejects.toMatchObject({ code: "ENOENT" });
  expect((await request()).body.evaluation.status).toBe("no_analysis");
  await rm(file);
  await deleteAnalysis("staging", subject, p.jobId);
});

async function packetFor(profile: ReturnType<typeof current>) {
  await writeProfile(temp, profile);
  const input = await loadContractModule(
    "@/lib/server/posting-detail-input",
  ).readDetailInput("staging", subject);
  expect(input).not.toBeNull();
  return JSON.parse(input!.packetJson) as {
    availability: string;
    evidence: Omit<PostingDetailEvidence, "sources">[];
  };
}
test("본인 득점의 귀속이 확인된 경우에만 프로젝트 체크를 포함한다", async () => {
  for (const ownPointsZero of [false, true, null]) {
    const p = current();
    const value = ownPointsZero === false ? 0.5 : 0;
    p.categories.B.variables = {
      "backend.gate": { value: 1, stage: null, unknown: false },
      "backend.api": { value, stage: null, unknown: false },
    };
    p.memberEvidence = {
      schema: "lv-stat-member-evidence/1",
      jobId: p.jobId,
      analyzedAt: p.analyzedAt,
      variables: {
        "backend.api": {
          aggregation: "score",
          availability: "available",
          repositories: [],
          score: {
            earned: 1,
            max: 10,
            cap: null,
            ownPointsZero,
            checks: [
              {
                id: "API1",
                points: 1,
                repositories: [{ name: "synthetic-one/synthetic-part" }],
              },
            ],
          },
        },
      },
    };
    const packet = await packetFor(p);
    expect(packet.evidence).toContainEqual(
      expect.objectContaining({ kind: "code_metric", label: "API", value }),
    );
    expect(
      packet.evidence
        .filter((e) => e.kind === "code_check")
        .map((e) => e.label),
    ).toEqual(ownPointsZero === false ? ["API 기본 구현"] : []);
  }
});
test("AI 코딩 도구의 확인된 PR 단계와 흔적을 원래 의미로 전달한다", async () => {
  const p = current();
  const facts = async () =>
    (await packetFor(p)).evidence.filter((fact) =>
      fact.label.startsWith("AI 코딩 도구"),
    );
  p.aiTool = { prStage: 4, trace: true };
  expect(await facts()).toEqual([
    expect.objectContaining({
      kind: "code_metric",
      category: "A",
      label: "AI 코딩 도구 검증 PR 단계",
      value: 4,
      unit: "단계",
      level: null,
    }),
    expect.objectContaining({
      kind: "code_metric",
      category: "A",
      label: "AI 코딩 도구 흔적 확인",
      value: 1,
      unit: "건",
      level: null,
    }),
  ]);
  for (const trace of [null, false]) {
    p.aiTool = { prStage: 0, trace };
    expect(await facts()).toEqual([]);
  }
});
test("본인 기술 사용은 미측정 기술의 관측 한 건으로만 전달한다", async () => {
  const p = current();
  p.usedTechs = [
    "React",
    "Redis",
    "React",
    "Docker",
    "Spring",
    "Python",
    "S3",
    "AWS",
    "Cursor",
    marker,
  ];
  p.categories.O.byTech.S3 = { lv: 0, unknown: 0, repos: 0 };
  p.categories.O.byTech.AWS = { lv: 0, unknown: 0, repos: 0 };
  p.categories.B.byTech.S3 = { lv: null, unknown: 0, repos: 1 };
  const facts = async () =>
    (await packetFor(p)).evidence.filter((f) => f.label.includes("사용 관측"));
  expect(await facts()).toEqual([
    expect.objectContaining({
      label: "Redis 사용 관측",
      category: "B",
      value: 1,
      unit: "건",
      level: null,
    }),
    expect.objectContaining({
      label: "S3 사용 관측",
      category: "B",
      value: 1,
      unit: "건",
      level: null,
    }),
    expect.objectContaining({
      label: "React 사용 관측",
      category: "F",
      value: 1,
      unit: "건",
      level: null,
    }),
  ]);
  p.phase2 = "cut";
  expect((await facts()).map((f) => f.label)).toEqual([
    "Redis 사용 관측 (일부 확인)",
    "S3 사용 관측 (일부 확인)",
    "React 사용 관측 (일부 확인)",
  ]);
  p.phase2 = "skipped";
  expect(await facts()).toEqual([]);
  expect(JSON.stringify(await packetFor(p))).not.toContain(marker);
});
test("검산된 AI 기법별 개수로 총값을 대체하고 종류별 출처는 추정하지 않는다", async () => {
  const p = current();
  const cell = { value: 2, stage: 2, unknown: false };
  p.categories.A.variables = { "ai.techniques": cell };
  const detail = {
    aggregation: "union",
    availability: "available",
    repositories: [{ name: "synthetic-one/synthetic-part", value: 2 }],
    parts: { llm: 2, ml: 0 },
  };
  const snap = {
    schema: "lv-stat-member-evidence/1",
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    variables: { "ai.techniques": detail },
  };
  p.memberEvidence = snap;
  const techniques = async () =>
    (await packetFor(p)).evidence.filter((f) => f.label.includes("기법 수"));
  expect(await techniques()).toEqual([
    expect.objectContaining({ label: "LLM 기법 수", value: 2, unit: "개" }),
    expect.objectContaining({ label: "ML 기법 수", value: 0, unit: "개" }),
  ]);
  await post();
  const first = (await techniques())[0];
  complete(result(first.id));
  expect(
    (await request()).body.evaluation.items[0].evidence[0].sources,
  ).toEqual([]);
  cell.unknown = true;
  detail.parts = { llm: 0, ml: 2 };
  expect(await techniques()).toEqual([
    expect.objectContaining({ label: "ML 기법 수 (일부 확인)", value: 2 }),
  ]);
  cell.unknown = false;
  p.repos.failed = 1;
  p.repos.found = 3;
  expect(await techniques()).toEqual([
    expect.objectContaining({ label: "ML 기법 수 (일부 확인)", value: 2 }),
  ]);
  detail.availability = "unavailable";
  expect
    .soft(await techniques())
    .toEqual([
      expect.objectContaining({ label: "AI 기법 수 (일부 확인)", value: 2 }),
    ]);
  Object.assign(cell, { value: 0, stage: 0 });
  expect.soft(await techniques()).toEqual([]);
  Object.assign(cell, { value: 2, stage: 2 });
  detail.availability = "available";
  p.repos.failed = 0;
  p.repos.found = 2;
  const fallback = [expect.objectContaining({ label: "AI 기법 수", value: 2 })];
  detail.parts = { llm: 1, ml: 1 }; // 합은 맞지만 두 단계의 최댓값은 1
  expect(await techniques()).toEqual(fallback);
  detail.parts = { llm: 2, ml: 1 };
  expect(await techniques()).toEqual(fallback);
  detail.parts = { llm: 2, ml: 0 };
  detail.availability = "unavailable";
  expect(await techniques()).toEqual(fallback);
  detail.availability = "available";
  detail.repositories[0].value = 1;
  expect(await techniques()).toEqual(fallback);
  detail.repositories[0].value = 2;
  detail.repositories.push({ name: "../synthetic-invalid", value: 1 });
  expect(await techniques()).toEqual(fallback);
  detail.repositories.pop();
  snap.jobId = randomUUID();
  expect(await techniques()).toEqual(fallback);
});
test("AI 기법의 합집합과 출처는 화면에 표시되지 않는 저장소까지 검산한다", async () => {
  const p = current();
  p.repos = { ...p.repos, found: 41, analyzed: 41 };
  p.categories.A.variables = {
    "ai.techniques": { value: 2, stage: 2, unknown: false },
  };
  const repositories = Array.from({ length: 41 }, (_, i) => ({
    name: "synthetic-owner/part-" + i,
    value: 0,
  }));
  const detail = {
    aggregation: "union",
    availability: "available",
    repositories,
    parts: { llm: 2, ml: 0 },
  };
  p.memberEvidence = {
    schema: "lv-stat-member-evidence/1",
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    variables: { "ai.techniques": detail },
  };
  const labels = async () =>
    (await packetFor(p)).evidence
      .filter((f) => f.label.includes("기법 수"))
      .map((f) => f.label);
  const fallback = ["AI 기법 수"],
    split = ["LLM 기법 수", "ML 기법 수"];
  expect.soft(await labels()).toEqual(fallback); // 전체 합이 0이라 전체 합집합 2는 불가능하다.
  const last = repositories[40];
  last.value = 2;
  expect(await labels()).toEqual(split);
  for (const name of [
    "../synthetic-invalid",
    repositories[0].name.toUpperCase(),
  ]) {
    last.name = name;
    expect.soft(await labels()).toEqual(fallback);
  }
  last.name = "synthetic-owner/part-40";
  detail.availability = "partial";
  for (const value of [-1, 3]) {
    last.value = value;
    expect.soft(await labels()).toEqual(fallback);
  }
  last.value = 1; // 다른 저장소 내역이 빠지면 열거된 수보다 전체 합집합이 클 수 있다.
  expect(await labels()).toEqual(split);
});
test("배포 기술의 확인된 0과 미확인 기술·미관찰 갈래를 분리한다", async () => {
  const p = current();
  p.categories.O.byTech.Docker = { lv: 0, unknown: 0, repos: 0 };
  p.categories.O.byTech.AWS = { lv: null, unknown: 0, repos: 0 };
  p.categories.O.byKind.cloud = { lv: 0, unknown: 0, repos: 0 };
  p.categories.B.byBranch.batch = { lv: 0, unknown: 0, repos: 0 };
  const tech = (await packetFor(p)).evidence.filter(
    (e) => e.kind === "technology",
  );
  expect(tech).toContainEqual(
    expect.objectContaining({
      category: "O",
      label: "Docker",
      value: 0,
      level: 0,
    }),
  );
  for (const label of ["AWS", "클라우드", "배치 처리"])
    expect(tech.map((e) => e.label)).not.toContain(label);
});
test("기술별 LV에 남은 모름이 있으면 관측된 양수만 일부 확인으로 전달한다", async () => {
  const p = current();
  p.categories.O.byTech = {
    Docker: { lv: 1.5, unknown: 1, repos: 2 },
    AWS: { lv: 0, unknown: 1, repos: 1 },
    Kubernetes: { lv: null, unknown: 2, repos: 1 },
    GCP: { lv: 1, unknown: -1, repos: 1 },
  };
  const packet = await packetFor(p);
  expect(packet.availability).toBe("partial");
  const names = packet.evidence.filter(
    (e) => e.category === "O" && e.unit === "LV",
  );
  expect(names).toContainEqual(
    expect.objectContaining({
      label: "Docker (일부 확인)",
      value: 1.5,
      level: 1.5,
    }),
  );
  expect(names.map((e) => e.label).join(" ")).not.toMatch(/AWS|Kubernetes|GCP/);
});
test("회복한 예산·설정 차단은 명시적 재시도에서만 동일 작업을 예약한다", async () => {
  await post();
  const blocked = sql.prepare(
    "UPDATE detail_jobs SET status='blocked', error_code=?",
  );
  for (const code of ["budget_exhausted", "disabled", "no_key", "no_sdk"]) {
    blocked.run(code);
    sql.exec("UPDATE detail_runtime SET updated_at=0");
    expect((await request()).body.evaluation.retryable).not.toBe(true);
    await post(17, true);
    expect(row().status).toBe("blocked");
    sql.prepare("UPDATE detail_runtime SET updated_at=?").run(Date.now());
    for (const response of [await request(), await post()]) {
      expect(response.body.evaluation.status).toBe("blocked");
      expect(response.body.evaluation.retryable).toBe(true);
    }
    expect((await post(17, true)).body.evaluation.status).toBe("queued");
    expect(count()).toBe(1);
  }
  for (const code of ["input_too_large", "invalid_config", marker]) {
    blocked.run(code);
    const got = (await post(17, true)).body.evaluation;
    expect(got.status).toBe("blocked");
    expect(got.retryable).not.toBe(true);
  }
  sql.exec(
    "UPDATE detail_jobs SET status='failed',error_code='input_too_large'",
  );
  expect((await post(17, true)).body.evaluation.status).toBe("blocked");
  complete(result("e0001"));
  expect((await post(17, true)).body.evaluation.status).toBe("complete");
});
test("대표 언어와 다른 카테고리가 온전해도 두 번째 언어의 결측을 partial로 기록한다", async () => {
  const p = current();
  const metric = (value = 0, stage: number | null = 0) => ({
    value,
    stage,
    unknown: false,
  });
  Object.assign(p.categories.L, {
    languages: { Java: 1, Python: 1 },
    lv: 1,
    best: "Python",
    unknown: 0,
  });
  const languages: Record<string, ReturnType<typeof metric>> = {};
  for (const name of ["Java", "Python"])
    for (const key of ["prog.commits", "prog.lines", "prog.period"])
      languages[key + ":" + name] = metric(1, 1);
  p.categories.L.variables = languages;
  p.categories.O.variables = {
    "deploy.repos": metric(),
    "deploy.period": metric(),
  };
  p.categories.B.variables = {
    "backend.gate": metric(1, null),
    "backend.api": metric(0, null),
    "backend.log": metric(0, null),
    "backend.login": metric(0, null),
    "backend.was": metric(0, null),
  };
  p.categories.D.variables = {
    "database.depth": metric(),
    "database.tables": metric(),
    "database.period": metric(),
  };
  p.categories.E.variables = {
    "dataeng.dags": metric(),
    "dataeng.period": metric(),
  };
  p.categories.F.variables = {
    api_calls: metric(),
    data_io: metric(),
    events: metric(),
  };
  p.categories.A.variables = {
    "ai.integrations": metric(),
    "ai.techniques": metric(),
    "ai.features": metric(),
  };
  for (const category of Object.values(p.categories)) {
    category.unknown = 0;
    category.lv = 0;
  }
  p.categories.L.lv = 1;
  delete p.categories.B.byTech.Redis;
  expect((await packetFor(p)).availability).toBe("available");
  delete languages["prog.period:Java"];
  const packet = await packetFor(p);
  expect(packet.availability).toBe("partial");
  const labels = packet.evidence
    .filter((e) => e.kind === "code_metric")
    .map((e) => e.label);
  expect(labels).toContain("Java 커밋 수");
  expect(labels).not.toContain("Java 활동 기간");
  expect(packet.evidence).toContainEqual(
    expect.objectContaining({
      kind: "technology",
      label: "Java (일부 확인)",
      value: 1,
    }),
  );
  expect(packet.evidence).toContainEqual(
    expect.objectContaining({ kind: "technology", label: "Python", value: 1 }),
  );
  // 백엔드 성분으로 인용한 배포 LV도 운영 배포 카테고리의 관측 범위를 유지한다.
  p.categories.O.variables = {
    "deploy.repos": metric(2, 2),
    "deploy.period": { value: null, stage: null, unknown: true },
  };
  p.categories.O.lv = 2;
  p.categories.O.unknown = 1;
  expect((await packetFor(p)).evidence).toContainEqual(
    expect.objectContaining({
      category: "B",
      label: "운영 배포 LV (일부 확인)",
      value: 2,
    }),
  );
});
test("서버 PDF 추출명의 Airflow를 정규 기술 하나로 변환한다", async () => {
  pdf();
  const { workspace, saveWorkspace } = loadContractModule("@/lib/server/store");
  const state = workspace(subject),
    finding = state.runs[0].findings[0];
  state.runs[0].findings = ["Airflow", "Airflow", marker].map((skill) => ({
    ...finding,
    id: randomUUID(),
    skill,
  }));
  saveWorkspace(subject, state);
  const claims = (await packetFor(current())).evidence.filter(
    (e) => e.kind === "document_claim",
  );
  expect(claims).toEqual([
    expect.objectContaining({
      category: "E",
      label: "Apache Airflow",
      value: 1,
    }),
  ]);
  state.runs[0].findings = [{ ...finding, skill: "Apache Airflow" }];
  saveWorkspace(subject, state);
  expect(
    (await packetFor(current())).evidence.filter(
      (e) => e.kind === "document_claim",
    ),
  ).toEqual([]);
});

test("한 구성요소에 섞인 프로젝트 체크와 개인 체크를 점수 귀속 ID로 구분한다", async () => {
  const p = current();
  p.categories.B.variables = {
    "backend.gate": { value: 1, stage: null, unknown: false },
    "backend.login": { value: 3, stage: null, unknown: false },
    "backend.log": { value: 2, stage: null, unknown: false },
  };
  const measured = (ids: string[]) => ({
    aggregation: "score",
    availability: "available",
    repositories: [],
    score: {
      earned: ids.length,
      max: 5,
      cap: null,
      ownPointsZero: false,
      checks: ids.map((id) => ({
        id,
        points: 1,
        repositories: [{ name: "synthetic-one/synthetic-part" }],
      })),
    },
  });
  p.memberEvidence = {
    schema: "lv-stat-member-evidence/1",
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    variables: {
      "backend.login": measured(["SEC1", "SEC2", "SEC6"]),
      "backend.log": measured(["LOG1", "LOG2"]),
    },
  };
  const { evidence } = await packetFor(p);
  const component = evidence.filter(
    (f) => f.kind === "code_metric" && f.category === "B",
  );
  expect(component).toContainEqual(
    expect.objectContaining({ label: "로그인·보안", value: 3 }),
  );
  expect(component).toContainEqual(
    expect.objectContaining({ label: "로그", value: 2 }),
  );
  expect(
    evidence
      .filter((f) => f.kind === "code_check")
      .map((f) => f.label)
      .sort(),
  ).toEqual(["접근 제어", "예외 로그"].sort());
});
