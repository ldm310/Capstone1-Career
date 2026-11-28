import { test, expect } from "@playwright/test";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { registerHooks } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import type * as LvLines from "@/lib/server/lv-lines";
import {
  key,
  line,
  mappingReport,
  name,
  writeLines,
} from "./fixtures/lv-stat-v2";

// 스테이징 LV 서비스 2판(공고 줄 매핑)의 웹 쪽 계약 시험. 줄 글·공고 글 없이 지어낸 키와 합성 값만 쓴다.

// lib/server 모듈은 `import "server-only"`로 시작한다. Next 서버 빌드는 이것을 빈 모듈로 바꾸는데
// (next/dist/build/create-compiler-aliases.js), 이 시험은 Next 밖(Node)에서 돌아 같은 빈 모듈로 잇는다.
// 정적 import는 이 줄보다 먼저 읽히므로 그런 모듈은 시험 안에서 동적 import로 읽는다.
const serverOnly = registerHooks({
  resolve: (specifier, context, nextResolve) =>
    nextResolve(
      specifier === "server-only"
        ? "next/dist/compiled/server-only/empty"
        : specifier,
      context,
    ),
});
test.afterAll(() => serverOnly.deregister());

// 서버 기록(console.error)을 모은다. 실패 경로 시험의 출력이 깨끗하고, 기록에 남는 것을 시험할 수 있다.
function captureErrors() {
  const original = console.error;
  const calls: unknown[][] = [];
  console.error = (...args: unknown[]) => {
    calls.push(args);
  };
  return {
    calls,
    restore: () => {
      console.error = original;
    },
  };
}

test.describe("line store", () => {
  let lines: typeof LvLines;
  let dataDir: string;
  let previousDataDir: string | undefined;
  // 모양 때문에 버린 파일의 서버 기록(시험 출력이 깨끗하게 모은다)
  let errors: ReturnType<typeof captureErrors>;
  const notYet = { status: "not_mapped_yet", lines: 0, records: [] };

  test.beforeAll(async () => {
    lines = await import("@/lib/server/lv-lines");
  });

  test.beforeEach(async () => {
    previousDataDir = process.env.CAREER_DATA_DIR;
    dataDir = await mkdtemp(path.join(tmpdir(), "lv-stat-lines-"));
    process.env.CAREER_DATA_DIR = dataDir;
    errors = captureErrors();
  });

  test.afterEach(async () => {
    errors.restore();
    if (previousDataDir === undefined) delete process.env.CAREER_DATA_DIR;
    else process.env.CAREER_DATA_DIR = previousDataDir;
    await rm(dataDir, { recursive: true, force: true });
  });

  test("postingLines reads the mapped posting's records in index order", async () => {
    const kept = [
      line(1, { categories: ["B"] }),
      line(2, { status: "excluded", reason: "qsh" }),
    ];
    await writeLines(dataDir, { "9201": [key(1), key(2), key(3)] }, kept); // key(3) 파일 없음
    expect(await lines.postingLines("be:9201")).toEqual({
      status: "mapped",
      lines: 3,
      records: kept,
    });
    // 색인이 키 차례가 아니어도 색인 차례 그대로다. 같은 키는 한 번만 읽고 한 번만 센다.
    await writeLines(dataDir, { "9202": [key(2), key(1), key(2)] }, kept);
    expect(await lines.postingLines("be:9202")).toEqual({
      status: "mapped",
      lines: 2,
      records: [kept[1], kept[0]],
    });
    expect(errors.calls).toEqual([]);
  });

  test("a record with a cause or an attempts count (rule fallback, LLM not used) is kept like any record", async () => {
    // attempts(약속 C2, Task A2가 씀)는 웹이 보지 않는다. 그 칸이 있어도 기록을 버리지 않는다.
    const fallback = {
      ...line(4, { categories: ["F"], cause: "no_key" }),
      attempts: 1,
    };
    const waiting = {
      ...line(5, { status: "undecided", cause: "llm_off" }),
      attempts: 0,
    };
    await writeLines(dataDir, { "9201": [key(4), key(5)] }, [
      fallback,
      waiting,
    ]);
    expect(await lines.postingLines("be:9201")).toEqual({
      status: "mapped",
      lines: 2,
      records: [fallback, waiting],
    });
    expect(errors.calls).toEqual([]);
  });

  test("a posting missing from the index, a non-backend id, or no index is not mapped yet", async () => {
    expect(await lines.postingLines("be:9201")).toEqual(notYet);
    await writeLines(dataDir, { "9201": [key(1)] }, [line(1)]);
    for (const id of ["be:9202", "study-demo-backend", "be:0", "be:9201 "])
      expect(await lines.postingLines(id), id).toEqual(notYet);
    // 백엔드 공고 id가 아니면 색인을 열지 않는다: 색인 자리가 폴더(열면 던짐)여도 매핑 전이다.
    const index = path.join(dataDir, "lv-stat", "lines", "postings.json");
    await rm(index);
    await mkdir(index);
    for (const id of ["study-demo-backend", "be:0", "be:9201 "])
      expect(await lines.postingLines(id), id).toEqual(notYet);
  });

  test("broken or misnamed records are skipped and logged once as a count", async () => {
    await writeLines(dataDir, { "9201": [1, 2, 3, 4, 5, 6].map(key) }, [
      line(1),
      { ...line(2), status: "done" } as never,
      { ...line(4), cause: 7 } as never,
      { ...line(5), source: "haiku" } as never,
      { ...line(6), cause: undefined } as never, // cause 칸 없음
    ]);
    await writeFile(
      path.join(dataDir, "lv-stat", "lines", `${key(3)}.json`),
      JSON.stringify(line(9)), // 안의 lineKey가 다름
    );
    expect((await lines.postingLines("be:9201")).records).toEqual([line(1)]);
    // 칸마다 하나씩 틀린 기록도 readLineRecord가 버린다. 서버 기록은 postingLines의 위 한 줄뿐이다(아래 확인).
    const file = path.join(dataDir, "lv-stat", "lines", `${key(7)}.json`);
    await writeFile(file, JSON.stringify(line(7)));
    expect(await lines.readLineRecord(key(7))).toEqual(line(7));
    const broken: [string, unknown][] = [
      ["schema", "lv-stat-line/2"],
      ["mapVersion", null],
      ["reason", "maybe"],
      ["categories", "B"],
      ["names", [{ ...name("Java", "language", "L"), relation: "some" }]],
      ["kinds", [{ kind: "rdbms" }]],
      ["kinds", "rdbms"],
      ["branches", [{ category: "B" }]],
      ["branches", [null]],
      ["aiTool", "false"],
      ["mappedAt", "어제"],
    ];
    for (const [field, value] of broken) {
      await writeFile(file, JSON.stringify({ ...line(7), [field]: value }));
      expect(await lines.readLineRecord(key(7)), field).toBeNull();
    }
    expect(errors.calls).toEqual([["LV line records ignored", { count: 5 }]]);
  });

  test("readLineRecord builds no path from a key that is not 64 lowercase hex", async () => {
    await writeLines(dataDir, {}, []);
    await writeFile(
      path.join(dataDir, "lv-stat", "decoy.json"),
      JSON.stringify(line(1)),
    );
    for (const bad of [
      "../decoy",
      key(1).toUpperCase(),
      key(1).slice(1),
      `${key(1)}.json`,
    ])
      expect(await lines.readLineRecord(bad), bad).toBeNull();
    // 위 미끼는 안의 lineKey가 달라 경로를 만들어 읽어도 null이다. 그래서 키로 만들 경로마다 폴더를 둔다(열면 던진다).
    // key(1)은 숫자뿐이라 대문자로 바꿔도 같은 글이므로, 대문자 키는 key(10)으로 본다.
    await rm(path.join(dataDir, "lv-stat", "decoy.json"));
    for (const bad of [
      "../decoy",
      key(10).toUpperCase(),
      key(1).slice(1),
      `${key(1)}.json`,
    ]) {
      await mkdir(path.join(dataDir, "lv-stat", "lines", `${bad}.json`));
      expect(await lines.readLineRecord(bad), bad).toBeNull();
    }
  });

  test("an index that cannot be read throws; a half-written index is not mapped yet", async () => {
    const index = path.join(dataDir, "lv-stat", "lines", "postings.json");
    await mkdir(index, { recursive: true });
    await expect(lines.postingLines("be:9201")).rejects.toThrow();
    await rm(index, { recursive: true });
    await writeFile(index, '{"schema": "lv-stat-postings/1", "postings": {');
    expect(await lines.postingLines("be:9201")).toEqual(notYet);
  });

  test("readMappingReport keeps the C2 fields, drops the others, and rejects broken counts", async () => {
    const file = path.join(dataDir, "lv-stat", "lines", "report.json");
    expect(await lines.readMappingReport()).toBeNull(); // 파일 없음: null이고 서버 기록 없음
    await writeLines(dataDir, {}, []);
    const r = mappingReport(),
      haiku = r.llm.byModel["claude-haiku-5-5"];
    await writeFile(
      file,
      JSON.stringify({
        ...r,
        note: "합성 메모",
        mapVersion: "2026-11-28.1/rules-1",
        unknownTeamNames: 2,
        llm: {
          ...r.llm,
          note: "x",
          byModel: {
            ...r.llm.byModel,
            "claude-haiku-5-5": { ...haiku, note: "x" },
          },
        },
        run: { ...r.run, note: "x" },
      }),
    );
    expect(await lines.readMappingReport()).toEqual(r);
    const broken = [
      { ...r, byStatus: { ...r.byStatus, failed: -1 } },
      { ...r, bySource: { team: 30, rule: 20, haiku: 10 } },
      { ...r, byCause: { ...r.byCause, no_key: 1.5 } },
      { ...r, listComplete: 1 },
      { ...r, postingsPending: undefined },
      { ...r, run: { ...r.run, complete: "yes" } },
      { ...r, llm: { ...r.llm, estimateUsd: -1 } },
      { ...r, llm: { ...r.llm, cacheReadTokens: -1 } },
      {
        ...r,
        llm: {
          ...r.llm,
          byModel: { "claude-haiku-5-5": { ...haiku, usd: "0" } },
        },
      },
      // 위 줄이 닿지 않는 검사마다 한 줄씩 더 본다.
      { ...r, schema: "lv-stat-report/2" },
      { ...r, updatedAt: "어제" },
      { ...r, byCategory: { ...r.byCategory, A: undefined } },
      { ...r, topNames: [["Java", 14, 1]] },
      { ...r, topNames: [[14, 14]] },
      { ...r, topNames: [["Java", 1.5]] },
      { ...r, llm: { ...r.llm, capUsd: 0 } },
      { ...r, llm: { ...r.llm, capReached: "no" } },
      { ...r, llm: { ...r.llm, pendingLines: undefined } },
      {
        ...r,
        llm: {
          ...r.llm,
          byModel: { "claude-haiku-5-5": { ...haiku, timeouts: undefined } },
        },
      },
      { ...r, run: { ...r.run, startedAt: null } },
      { ...r, run: { ...r.run, finishedAt: "끝" } },
    ];
    for (const value of broken) {
      await writeFile(file, JSON.stringify(value));
      expect(await lines.readMappingReport()).toBeNull();
    }
    expect(errors.calls).toEqual(
      broken.map(() => [
        "LV mapping report ignored",
        { error: "ShapeMismatch" },
      ]),
    );
    // 금액은 유한수여야 한다(JSON의 1e999는 Infinity로 읽힌다). 반쯤 쓴 JSON은 null이고 서버 기록이 없다.
    await writeFile(
      file,
      JSON.stringify(r).replace('"usd":0.0426', '"usd":1e999'),
    );
    expect(await lines.readMappingReport()).toBeNull();
    await writeFile(file, '{"schema": "lv-stat-report/1", "llm": {');
    expect(await lines.readMappingReport()).toBeNull();
    expect(errors.calls).toHaveLength(broken.length + 1);
  });

  test("readPostingIndex reads the worker's index and drops one of another shape with a log line per read", async () => {
    const index = path.join(dataDir, "lv-stat", "lines", "postings.json");
    expect(await lines.readPostingIndex()).toBeNull();
    await writeLines(dataDir, { "9201": [key(1)] }, [line(1)]);
    const entry = {
      jobId: "be:9201",
      lineKeys: [key(1)],
      mappedAt: "2026-11-28T00:00:00Z",
    };
    const good = {
      schema: "lv-stat-postings/1",
      updatedAt: "2026-11-28T00:00:00Z",
      postings: { "9201": entry },
    };
    expect(await lines.readPostingIndex()).toEqual(good);
    const broken = [
      { ...good, schema: "lv-stat-postings/2" },
      { ...good, updatedAt: undefined },
      { ...good, postings: [] },
      { ...good, postings: { "9201": null } },
      { ...good, postings: { "9201": { ...entry, jobId: "be:9202" } } },
      { ...good, postings: { "9201": { ...entry, lineKeys: key(1) } } },
      { ...good, postings: { "9201": { ...entry, mappedAt: undefined } } },
      // 다른 공고의 칸 하나가 틀려도 색인 전체를 버린다(작업자 read_index와 같다).
      {
        ...good,
        postings: {
          "9201": entry,
          "9202": { ...entry, jobId: "be:9202", lineKeys: ["../decoy"] },
        },
      },
    ];
    const ignored = ["LV posting index ignored", { error: "ShapeMismatch" }];
    for (const value of broken) {
      await writeFile(index, JSON.stringify(value));
      expect(await lines.readPostingIndex(), JSON.stringify(value)).toBeNull();
      expect(await lines.postingLines("be:9201")).toEqual(notYet);
    }
    expect(errors.calls).toEqual(broken.flatMap(() => [ignored, ignored]));
  });
});
