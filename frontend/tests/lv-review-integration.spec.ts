import { expect, test as base } from "@playwright/test";
import { execFile } from "node:child_process";
import { createHash, randomUUID } from "node:crypto";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { registerHooks } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import type { AddressInfo } from "node:net";
import type {
  ReviewCatalog,
  ReviewCommand,
  ReviewHistoryPage,
  ReviewItemDetail,
  ReviewItemPage,
  ReviewMemberPage,
  ReviewReceipt,
  ReviewSemantic,
} from "@/types/lv-review";
import {
  loadContractRoute,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";

const run = promisify(execFile);
const namespace = "review-integration";
type Owner = { memberId: string; jobId: string };
const session = { subject: "synthetic-admin" };
// 이 시험의 인증/회원 역할만 합성한다. 다른 route 시험의 모듈 캐시와 섞이지 않게 worker fixture를 쓴다.
const test = base.extend<object, { sessionBoundary: void }>({
  sessionBoundary: [
    async ({}, runTests) => {
      const restore = registerServerOnlyHook();
      const dir = await mkdtemp(path.join(tmpdir(), "lv-review-auth-"));
      Object.assign(globalThis, { integrationSession: session });
      for (const [name, boundary] of Object.entries({
        store:
          "exports.user=async()=>({id:s.subject,email:'user@example.invalid'}); exports.isGuest=()=>false;",
        notices:
          "exports.memberRole=async id=>id==='synthetic-admin'?'ADMIN':'MEMBER';",
      })) {
        const real = require.resolve("../lib/server/" + name);
        await writeFile(
          path.join(dir, name + ".cjs"),
          "Object.assign(exports,require(" +
            JSON.stringify(real) +
            ")); const s=globalThis.integrationSession;" +
            boundary,
        );
      }
      const hook = registerHooks({
        resolve(spec, ctx, next) {
          const file = /^@\/lib\/server\/(store|notices)$/.exec(spec);
          const caller = ctx.parentURL || "";
          if (
            file &&
            (caller.endsWith("/lv-review.ts") ||
              caller.endsWith("/lv-public.ts") ||
              caller.endsWith("/lv-stat/analysis/route.ts") ||
              caller.includes("/admin/review/"))
          ) {
            return next(path.join(dir, file[1] + ".cjs"), ctx);
          }
          return next(spec, ctx);
        },
      });
      try {
        await runTests();
      } finally {
        hook.deregister();
        Reflect.deleteProperty(globalThis, "integrationSession");
        restore();
        await rm(dir, { recursive: true, force: true });
      }
    },
    { auto: true, scope: "worker" },
  ],
});

test("실제 관리자 HTTP 연결과 작업자의 두 분석 단계가 같은 판과 공개 응답을 게시한다", async () => {
  test.setTimeout(180_000);
  const dir = await mkdtemp(path.join(tmpdir(), "lv-review-http-worker-"));
  const previous = {
    CAREER_DATA_DIR: process.env.CAREER_DATA_DIR,
    CAREER_LV_STAT: process.env.CAREER_LV_STAT,
    CAREER_PROFILE_NAMESPACE: process.env.CAREER_PROFILE_NAMESPACE,
  };
  Object.assign(process.env, {
    CAREER_DATA_DIR: dir,
    CAREER_LV_STAT: "on",
    CAREER_PROFILE_NAMESPACE: namespace,
  });
  const server = createServer(async (req, res) => {
    try {
      const url = new URL(req.url!, "http://" + req.headers.host);
      const route =
        url.pathname === "/api/lv-stat/analysis"
          ? "analysis"
          : /^\/api\/lv-stat\/admin\/review\/(members|variables|items|decisions)$/.exec(
              url.pathname,
            )?.[1];
      if (!route) throw new Error("unknown test route");
      const file = path.resolve(
        "app/api/lv-stat",
        ...(route === "analysis" ? [route] : ["admin/review", route]),
        "route.ts",
      );
      const handlers = loadContractRoute(file);
      const parts = [];
      for await (const chunk of req) parts.push(chunk);
      const request = new Request(url, {
        method: req.method,
        headers: new Headers({
          host: req.headers.host!,
          origin: req.headers.origin || "",
          "content-type": "application/json",
        }),
        body: parts.length ? Buffer.concat(parts).toString() : undefined,
      });
      const result: Response = await handlers[req.method!](request);
      res.writeHead(result.status, Object.fromEntries(result.headers));
      res.end(await result.text());
    } catch {
      res.writeHead(500).end();
    }
  });
  try {
    await new Promise<void>((resolve, reject) => {
      server.once("error", reject);
      server.listen(0, "127.0.0.1", resolve);
    });
    const origin = "http://127.0.0.1:" + (server.address() as AddressInfo).port;
    async function http<T>(route: string, body?: ReviewCommand): Promise<T> {
      const reply = await fetch(
        origin +
          (route === "analysis"
            ? "/api/lv-stat/"
            : "/api/lv-stat/admin/review/") +
          route,
        {
          method: body ? "POST" : "GET",
          headers: { origin, "content-type": "application/json" },
          body: body ? JSON.stringify(body) : undefined,
        },
      );
      const result = await reply.json();
      expect(reply.status, JSON.stringify(result)).toBe(body ? 202 : 200);
      expect(reply.headers.get("cache-control")).toBe("private, no-store");
      return result;
    }
    function worker(operation: "drain" | "recover"): Promise<void>;
    function worker(
      operation: "seed" | "process",
      ...rest: string[]
    ): Promise<Owner>;
    async function worker(...args: string[]): Promise<Owner | void> {
      const python =
        process.env.LV_REVIEW_TEST_PYTHON ||
        (process.platform === "darwin"
          ? "/opt/homebrew/bin/python3.12"
          : "python3");
      const result = await run(
        python,
        [
          path.resolve("../lv-stat/service/tests/test_review_integration.py"),
          "fixture",
          dir,
          ...args,
        ],
        {
          encoding: "utf8",
          env: {
            PATH: process.env.PATH,
            NODE_ENV: "test",
            PYTHONDONTWRITEBYTECODE: "1",
          },
          timeout: 65_000,
        },
      );
      return result.stdout ? JSON.parse(result.stdout) : undefined;
    }
    const query = (owner: Owner) => new URLSearchParams(owner).toString();
    const members = () => http<ReviewMemberPage>("members");
    const receipt = (id: string) =>
      http<ReviewReceipt>("decisions?requestId=" + id);
    const history = (owner: Owner) =>
      http<ReviewHistoryPage>("decisions?memberId=" + owner.memberId);

    const old = await worker("seed");
    const store = path.join(dir, "lv-stat");
    const profileFile = path.join(store, "profiles", old.memberId + ".json");
    const oldProfile = JSON.parse(await readFile(profileFile, "utf8"));
    delete oldProfile.ruleRevision;
    await writeFile(profileFile, JSON.stringify(oldProfile));
    await rm(
      path.join(
        store,
        "review",
        createHash("sha256").update(namespace).digest("hex"),
        "members",
        old.memberId,
        old.jobId + ".json",
      ),
    );
    const legacy = await http<ReviewItemPage>("items?" + query(old));
    expect(legacy.detailAvailability).toBe("needsReanalysis");
    expect(legacy.items).toEqual([]);
    expect(legacy.summary).toHaveLength(7);
    const refresh = await http<ReviewReceipt>("decisions", {
      ...old,
      action: "reanalyse",
      requestId: randomUUID(),
    });
    await worker("drain");
    const first = await worker("process");
    expect((await receipt(refresh.requestId)).state).toBe("applied");
    expect((await members()).members[0].jobId).toBe(first.jobId);
    const catalog = await http<ReviewCatalog>("variables");
    async function details(owner: Owner) {
      const result: ReviewItemDetail[] = [];
      for (let offset = 0; ;) {
        const page = await http<ReviewItemPage>(
          "items?" + query(owner) + "&offset=" + offset,
        );
        for (const item of page.items) {
          result.push(
            await http<ReviewItemDetail>(
              "items?" + query(owner) + "&itemId=" + item.itemId,
            ),
          );
        }
        offset += page.pageSize;
        if (offset >= page.total) return result;
      }
    }
    const initial = await details(first);
    const material = initial.find(
      (i) =>
        i.scope === "unavailable" && i.facts.some((f) => f.kind === "source"),
    );
    expect(material?.sources.length).toBeGreaterThan(0);
    expect(material?.choices.flatMap((c) => c.factIds)).toEqual([]);
    const requests: ReviewReceipt[] = [];
    for (const [code, optionId, kind] of [
      ["B", "API4.response_shape", "response"],
      ["F", "fe.api_url", "request"],
      ["A", "ai.integration", "ai_call"],
    ]) {
      const option = catalog.categories
        .find((c) => c.code === code)!
        .variables.flatMap((v) => v.options)
        .find((o) => o.id === optionId)!;
      let detail: ReviewItemDetail | undefined;
      for (let offset = 0; !detail;) {
        const page = await http<ReviewItemPage>(
          "items?" + query(first) + "&offset=" + offset,
        );
        for (const item of page.items.filter(
          (i) => i.title === option.label && i.category === code,
        )) {
          const d = await http<ReviewItemDetail>(
            "items?" + query(first) + "&itemId=" + item.itemId,
          );
          if (
            d.scope === "common" &&
            d.choices.some(
              (c) => c.optionId === optionId && c.availability === "available",
            )
          ) {
            detail = d;
            break;
          }
        }
        offset += page.pageSize;
        if (offset >= page.total) break;
      }
      expect(detail, optionId).toBeDefined();
      const d = detail!;
      const fact = d.facts.find((f) => f.kind === kind)!;
      const referenceKinds =
        code === "B"
          ? ["handler", "data_access"]
          : code === "F"
            ? ["definition"]
            : ["sdk_import", "client"];
      for (const kind of referenceKinds) {
        const reference = d.facts.find((f) => f.kind === kind)!;
        expect(reference, kind).toBeDefined();
        expect(
          d.sources.some(
            (s) =>
              reference.sourceRefIds.includes(s.id) && s.url.includes("/blob/"),
          ),
        ).toBe(true);
        expect(d.choices[0].factIds).not.toContain(reference.id);
      }
      const semantic: ReviewSemantic =
        code === "B"
          ? { shape: "fields" }
          : code === "F"
            ? {
                routes: [
                  { anchorFactId: fact.id, method: "GET", path: "/items" },
                ],
              }
            : {
                integrations: [
                  { anchorFactId: fact.id, provider: "OpenAI", kind: "chat" },
                ],
              };
      const accepted = await http<ReviewReceipt>("decisions", {
        action: "link",
        ...first,
        requestId: randomUUID(),
        itemId: d.itemId,
        expectedItemRevision: d.itemRevision,
        expectedRuleRevision: d.ruleRevision,
        catalogRevision: catalog.catalogRevision,
        variableId: d.choices[0].variableId,
        optionId,
        verdict: "accept",
        selectedFactIds: [fact.id],
        semantic,
      });
      requests.push(accepted);
      await worker("drain");
      expect((await receipt(accepted.requestId)).state).toBe("queued");
    }
    const applied = await worker("process");
    for (const r of requests) {
      expect(await receipt(r.requestId)).toMatchObject({
        state: "applied",
        observedJobId: applied.jobId,
      });
    }
    expect(
      (await history(applied)).events.filter(
        (e) => e.action === "apply" && e.source === "admin",
      ),
    ).toHaveLength(3);
    const second = await worker("seed", "second");
    expect(
      (await history(second)).events.filter(
        (e) => e.action === "apply" && e.source === "auto",
      ),
    ).toHaveLength(3);
    const shared = (await details(second)).find(
      (i) =>
        i.choices.some((choice) => choice.optionId === "fe.api_url") &&
        i.history.some((e) => e.source === "auto" && e.canRevoke),
    )!;
    expect(shared.state).toBe("applied");
    const anchor = shared.facts.find((f) => f.kind === "request")!;
    const duplicate = await http<ReviewReceipt>("decisions", {
      action: "link",
      ...second,
      requestId: randomUUID(),
      itemId: shared.itemId,
      expectedItemRevision: shared.itemRevision,
      expectedRuleRevision: shared.ruleRevision,
      catalogRevision: catalog.catalogRevision,
      optionId: shared.choices[0].optionId,
      variableId: shared.choices[0].variableId,
      verdict: "accept",
      selectedFactIds: [anchor.id],
      semantic: {
        routes: [{ anchorFactId: anchor.id, method: "GET", path: "/items" }],
      },
    });
    await worker("drain");
    expect(await receipt(duplicate.requestId)).toMatchObject({
      state: "conflict",
      code: "common_rule_conflict",
      targetJobId: null,
    });
    expect(
      (await history(second)).events.filter(
        (e) => e.category === "F" && e.canRevoke,
      ),
    ).toHaveLength(1);
    // 정상 중단은 재개된다. 상태 파일까지 잃은 옛 2단계의 미완료 판정을 확인한다.
    const interrupted = await worker(
      "seed",
      "interrupted",
      "interrupt-missing-state",
    );
    const interruptedProfile = path.join(
      store,
      "profiles",
      interrupted.memberId + ".json",
    );
    for (const state of ["running", "skipped"]) {
      if (state === "skipped") await worker("recover");
      expect(
        JSON.parse(await readFile(interruptedProfile, "utf8")).phase2,
      ).toBe(state);
      expect(
        (await history(interrupted)).events.filter((e) => e.action === "apply"),
      ).toEqual([]);
      const page = await http<ReviewItemPage>("items?" + query(interrupted));
      expect(page.items.every((i) => i.state !== "applied")).toBe(true);
    }
    const activated = await receipt(requests[1].requestId);
    const cancel = await http<ReviewReceipt>("decisions", {
      action: "revoke",
      ...applied,
      requestId: randomUUID(),
      decisionId: activated.decisionId!,
      expectedRuleRevision: 3,
    });
    await worker("drain");
    const undone = await worker("process");
    expect((await receipt(cancel.requestId)).state).toBe("applied");
    const lastEvents = (await history(undone)).events.filter(
      (e) => e.jobId === undone.jobId && e.action === "apply",
    );
    expect(lastEvents.map((e) => e.category).sort()).toEqual(["A", "B"]);
    let owner = undone;
    let partialOpen = 0;
    for (const n of [1, 2]) {
      const dag = (await details(owner)).find(
        (i) =>
          i.choices.some((c) => c.optionId === "de.dag_count") &&
          i.scope === "common",
      )!;
      const choice = dag.choices[0];
      const ids = dag.facts
        .filter((f) => f.kind === "dag")
        .slice(0, n)
        .map((f) => f.id);
      expect(ids).toHaveLength(n);
      const accepted = await http<ReviewReceipt>("decisions", {
        action: "link",
        ...owner,
        requestId: randomUUID(),
        itemId: dag.itemId,
        expectedItemRevision: dag.itemRevision,
        expectedRuleRevision: dag.ruleRevision,
        catalogRevision: catalog.catalogRevision,
        variableId: choice.variableId,
        optionId: choice.optionId,
        verdict: "accept",
        selectedFactIds: ids,
        semantic: { dags: ids.map((anchorFactId) => ({ anchorFactId })) },
      });
      await worker("drain");
      owner = await worker("process");
      const done = await receipt(accepted.requestId);
      expect(done.state).toBe("applied");
      const current = (await details(owner)).find((i) =>
        i.history.some(
          (e) => e.decisionId === done.decisionId && e.action === "apply",
        ),
      )!;
      expect(current.state).toBe(n === 1 ? "open" : "applied");
      const open = (await members()).members.find(
        (m) => m.memberId === owner.memberId,
      )!.counts.open!;
      if (n === 1) partialOpen = open;
      else expect(open).toBe(partialOpen - 1);
    }
    session.subject = "first";
    const publicData = await http<{
      job: { id: string };
      profile: { jobId: string };
    }>("analysis");
    expect(publicData.profile.jobId).toBe(owner.jobId);
    expect(publicData.job.id).toBe(owner.jobId);
    expect(JSON.stringify(publicData)).not.toMatch(
      /ruleRevision|reviewSnapshot|reviewObservation|selectedFactIds|decisionId|catalogRevision|sourceRefs/,
    );
  } finally {
    session.subject = "synthetic-admin";
    if (server.listening)
      await new Promise<void>((resolve) => server.close(() => resolve()));
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
    await rm(dir, { recursive: true, force: true });
  }
});
