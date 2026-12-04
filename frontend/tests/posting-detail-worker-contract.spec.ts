import { expect, test as base } from "@playwright/test";
import { execFile } from "node:child_process";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { registerHooks } from "node:module";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { promisify } from "node:util";
import type { PostingDetailResponse } from "@/types/posting-detail";
import vector from "../../lv-stat/service/tests/fixtures/posting-detail-protocol.json";
import {
  closeDb,
  loadContractModule,
  loadContractRoute,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import { v2Profile, writeProfile } from "./fixtures/lv-stat-v2";

const exec = promisify(execFile);
const subject = "synthetic-member";
const focusRows = globalThis as typeof globalThis & {
  detailWorkerFocus?: typeof vector.focus;
};
const profile = v2Profile(subject, (p) => {
  p.categories.O.variables = {
    "deploy.repos": { value: 1, stage: 1, unknown: false },
  };
  p.memberEvidence = {
    schema: "lv-stat-member-evidence/1",
    jobId: p.jobId,
    analyzedAt: p.analyzedAt,
    variables: {
      "deploy.repos": {
        aggregation: "sum",
        availability: "available",
        repositories: [{ name: "synthetic-owner/synthetic-repo", value: 1 }],
      },
    },
  };
});
const env = [
  "CAREER_DATA_DIR",
  "CAREER_LV_STAT",
  "CAREER_PROFILE_NAMESPACE",
] as const;
const previous = env.map((key) => process.env[key]);
let data: string, doc: string, origin: string;
const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url!, origin);
    if (url.pathname !== "/api/jobs/focus")
      return void res.writeHead(404).end();
    const route = loadContractRoute("@/app/api/jobs/focus/route");
    const response = await route.GET(new Request(url));
    res
      .writeHead(response.status, Object.fromEntries(response.headers))
      .end(await response.text());
  } catch {
    res.writeHead(500).end();
  }
});

// 다른 API 계약 시험에서 캐시한 route·인증 모듈과 별도 프로세스를 쓴다.
const test = base.extend<object, { detailWorkerBoundary: void }>({
  detailWorkerBoundary: [
    async ({}, runTests) => {
      const restoreServerOnly = registerServerOnlyHook();
      const shim = await mkdtemp(path.join(tmpdir(), "detail-worker-pool-"));
      const pool = path.join(shim, "pool.cjs");
      await writeFile(
        pool,
        "exports.profilePool = () => ({query: async (_, [id]) => ({rows: id === 17 ? globalThis.detailWorkerFocus : []})});",
      );
      const member = path.join(shim, "member.cjs");
      await writeFile(
        member,
        "Object.assign(exports, require(" +
          JSON.stringify(path.resolve("lib/server/store.ts")) +
          ")); " +
          "exports.user = async () => ({ id: " +
          JSON.stringify(subject) +
          ", email: 'user@example.invalid' });",
      );
      const boundaryHook = registerHooks({
        resolve(id, ctx, next) {
          if (
            id === "@/lib/server/posting-levels" &&
            ctx.parentURL?.endsWith("/posting-focus.ts")
          )
            return next(pool, ctx);
          if (
            id === "@/lib/server/store" &&
            /\/app\/api\/(documents|lv-stat\/(analysis|posting-detail))\/route\.ts$/.test(
              ctx.parentURL || "",
            )
          )
            return next(member, ctx);
          return next(id, ctx);
        },
      });
      try {
        await new Promise<void>((resolve, reject) => {
          server.once("error", reject);
          server.listen(0, "127.0.0.1", resolve);
        });
        origin = "http://127.0.0.1:" + (server.address() as AddressInfo).port;
        await runTests();
      } finally {
        if (server.listening)
          await new Promise<void>((resolve) => server.close(() => resolve()));
        boundaryHook.deregister();
        restoreServerOnly();
        await rm(shim, { recursive: true, force: true });
      }
    },
    { scope: "worker", auto: true },
  ],
});

async function worker(
  mode: "tick" | "disabled" | "crash" = "tick",
  budget = 1,
) {
  const python =
    process.env.LV_DETAIL_TEST_PYTHON ||
    (process.platform === "darwin"
      ? "/opt/homebrew/bin/python3.12"
      : "python3");
  const { stdout } = await exec(
    python,
    [
      "-I",
      "-B",
      "../lv-stat/service/tests/detail_integration_driver.py",
      path.join(data, "lv-stat"),
      origin,
      mode,
      String(budget),
    ],
    {
      timeout: 15_000,
      encoding: "utf8",
      env: {
        NODE_ENV: "test",
        PATH: process.env.PATH,
        HOME: data,
        PYTHONDONTWRITEBYTECODE: "1",
      },
    },
  );
  return JSON.parse(stdout) as number;
}

// ASCII 한 줄만 담는 1쪽짜리 PDF와 바이트 오프셋 표를 만든다.
function syntheticPdf() {
  const stream = "BT /F1 12 Tf 10 40 Td (Synthetic Airflow example) Tj ET";
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 100] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
  ];
  let pdf = "%PDF-1.4\n";
  const offsets = ["0000000000 65535 f "];
  objects.forEach((obj, i) => {
    offsets.push(String(pdf.length).padStart(10, "0") + " 00000 n ");
    pdf += `${i + 1} 0 obj\n${obj}\nendobj\n`;
  });
  return (
    pdf +
    `xref\n0 6\n${offsets.join("\n")}\ntrailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${pdf.length}\n%%EOF\n`
  );
}

test.beforeEach(async () => {
  closeDb();
  data = await mkdtemp(path.join(tmpdir(), "detail-worker-contract-"));
  Object.assign(process.env, {
    CAREER_DATA_DIR: data,
    CAREER_LV_STAT: "on",
    CAREER_PROFILE_NAMESPACE: profile.namespace,
  });
  focusRows.detailWorkerFocus = structuredClone(vector.focus);
  await writeProfile(data, profile);
  const form = new FormData();
  form.set(
    "file",
    new File([syntheticPdf()], "synthetic.pdf", { type: "application/pdf" }),
  );
  const url = new URL("/api/documents", origin);
  const uploaded = await loadContractRoute("@/app/api/documents/route").POST(
    new Request(url, {
      method: "POST",
      headers: { origin, host: url.host },
      body: form,
    }),
  );
  const upload = await uploaded.json();
  expect(uploaded.status, JSON.stringify(upload)).toBe(200);
  doc = upload.workspace.documents[0].id;
  expect(await worker()).toBe(0);
});
test.afterEach(async () => {
  closeDb();
  delete focusRows.detailWorkerFocus;
  env.forEach((key, i) => {
    if (previous[i] === undefined) delete process.env[key];
    else process.env[key] = previous[i];
  });
  await rm(data, { recursive: true, force: true });
});

async function evaluate(
  method: "GET" | "POST" = "GET",
  retry = false,
): Promise<PostingDetailResponse["evaluation"]> {
  const handler = loadContractRoute("@/app/api/lv-stat/posting-detail/route");
  const url = new URL("/api/lv-stat/posting-detail", origin);
  if (method === "GET") url.searchParams.set("jobId", vector.jobId);
  const match = method === "POST" ? (await evaluate()).contextKey : undefined;
  const reply = await handler[method](
    new Request(url, {
      method,
      headers: {
        host: url.host,
        origin,
        "content-type": "application/json",
        ...(match && { "if-match": '"' + match + '"' }),
      },
      body:
        method === "POST"
          ? JSON.stringify({ jobId: vector.jobId, retry })
          : undefined,
    }),
  );
  const { evaluation } = (await reply.json()) as PostingDetailResponse;
  expect(reply.status, JSON.stringify(evaluation)).toBe(
    method === "POST" && evaluation?.status === "queued" ? 202 : 200,
  );
  return evaluation;
}

function snapshot() {
  const sql = new DatabaseSync(path.join(data, "lv-stat/detail/queue.sqlite"), {
    readOnly: true,
  });
  try {
    return {
      jobs: sql
        .prepare(
          "SELECT status, error_code FROM detail_jobs ORDER BY created_at",
        )
        .all(),
      spend: sql
        .prepare(
          "SELECT cache_key, attempt, reserved_usd, actual_usd FROM detail_spend ORDER BY attempt",
        )
        .all(),
    };
  } finally {
    sql.close();
  }
}

test("중복 예약과 중지 중 조회를 거쳐 Python이 인용한 코드·PDF 출처와 공고 기준을 회원에게 돌려준다", async () => {
  const requests = await Promise.all([evaluate("POST"), evaluate("POST")]);
  expect(requests.map((r) => r.status)).toEqual(["queued", "queued"]);
  expect(await worker("disabled")).toBe(0);
  expect((await evaluate()).status).toBe("unavailable");
  expect(snapshot()).toEqual({
    jobs: [{ status: "queued", error_code: null }],
    spend: [],
  });
  const calls = await worker();
  expect(calls, JSON.stringify(snapshot().jobs)).toBe(1);
  const done = await evaluate();
  expect(done.status).toBe("complete");
  expect(done.items).toMatchObject([
    {
      seq: 1,
      focus: "합성 가",
      criterion: '합성 기준 "①"',
      score: 72,
      coverage: "partial",
      gaps: ["운영 환경에서 사용한 근거"],
      evidence: [
        {
          kind: "code_metric",
          label: "배포 저장소 수",
          value: 1,
          sources: [
            {
              name: "synthetic-owner/synthetic-repo",
              href: "https://github.com/synthetic-owner/synthetic-repo",
            },
          ],
        },
      ],
    },
    {
      seq: 2,
      focus: "합성 나",
      criterion: "합성 기준 ②",
      score: 24,
      coverage: "partial",
      gaps: ["직접 구현한 근거"],
      evidence: [
        {
          kind: "document_claim",
          category: "E",
          label: "Apache Airflow",
          sources: [{ name: "본인 PDF", href: "/documents/" + doc }],
        },
      ],
    },
  ]);
  const ledger = snapshot().spend;
  expect(ledger).toMatchObject([{ attempt: 1, actual_usd: 0.00002 }]);
  for (const cached of [
    await evaluate(),
    await evaluate("POST"),
    await evaluate("POST", true),
  ])
    expect(cached).toEqual(done);
  expect(await worker()).toBe(0);
  expect(snapshot().spend).toEqual(ledger);
  const url = new URL("/api/lv-stat/analysis", origin);
  const deletion = await loadContractRoute(
    "@/app/api/lv-stat/analysis/route",
  ).DELETE(
    new Request(url, {
      method: "DELETE",
      headers: { host: url.host, origin, "content-type": "application/json" },
      body: JSON.stringify({ analysisId: profile.jobId }),
    }),
  );
  expect(deletion.status).toBe(200);
  expect((await evaluate()).status).toBe("no_analysis");
  expect(await worker()).toBe(0);
  expect(snapshot()).toEqual({ jobs: [], spend: ledger });
});

test("실행 중단의 예약액을 재시작 후 유지하고 예산을 늘려도 명시 재시도에서만 다시 집행한다", async () => {
  expect((await evaluate("POST")).status).toBe("queued");
  await expect(worker("crash")).rejects.toMatchObject({ code: 86 });
  expect((await evaluate()).status).toBe("running");
  const initial = snapshot().spend;
  expect(initial).toMatchObject([{ attempt: 1, actual_usd: null }]);
  const reserved = Number(initial[0].reserved_usd);
  expect(reserved).toBeGreaterThan(0);
  expect(await worker()).toBe(0);
  expect(snapshot().jobs).toEqual([
    { status: "failed", error_code: "interrupted" },
  ]);
  expect((await evaluate("POST")).status).toBe("failed");
  expect((await evaluate("POST", true)).status).toBe("queued");
  expect(await worker("tick", reserved)).toBe(0);
  expect(snapshot().jobs).toEqual([
    { status: "blocked", error_code: "budget_exhausted" },
  ]);
  expect((await evaluate()).status).toBe("unavailable");
  expect(await worker()).toBe(0);
  for (const read of [await evaluate(), await evaluate("POST")])
    expect(read).toMatchObject({ status: "blocked", retryable: true });
  expect(await worker()).toBe(0);
  expect(snapshot().spend).toEqual(initial);
  expect((await evaluate("POST", true)).status).toBe("queued");
  expect(await worker()).toBe(1);
  expect((await evaluate()).status).toBe("complete");
  expect(snapshot().spend).toMatchObject([
    initial[0],
    { cache_key: initial[0].cache_key, attempt: 2, actual_usd: 0.00002 },
  ]);
});

test("예약 후 같은 공고의 기준이나 본인 PDF가 사라지면 작업자는 호출 전에 오래된 입력을 거른다", async () => {
  expect((await evaluate("POST")).status).toBe("queued");
  focusRows.detailWorkerFocus![0].criterion = "합성 교체 기준";
  expect((await evaluate()).status).toBe("absent");
  expect(await worker()).toBe(0);
  expect(snapshot().jobs).toEqual([{ status: "failed", error_code: "stale" }]);
  expect((await evaluate("POST")).status).toBe("queued");
  loadContractModule("@/lib/server/store")
    .db()
    .prepare("DELETE FROM documents WHERE id=?")
    .run(doc);
  expect((await evaluate()).status).toBe("absent");
  expect(await worker()).toBe(0);
  expect(snapshot()).toEqual({
    jobs: [
      { status: "failed", error_code: "stale" },
      { status: "failed", error_code: "stale" },
    ],
    spend: [],
  });
});
