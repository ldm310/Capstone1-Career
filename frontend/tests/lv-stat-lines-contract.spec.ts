import { test, expect } from "@playwright/test";
import { createHash } from "node:crypto";
import {
  mkdir,
  mkdtemp,
  readdir,
  readFile,
  rm,
  writeFile,
} from "node:fs/promises";
import { createServer, type Server } from "node:http";
import { registerHooks } from "node:module";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import type * as MappingLinesRoute from "@/app/api/lv-stat/mapping/lines/route";
import type * as MappingRoute from "@/app/api/lv-stat/mapping/route";
import type * as Lines from "@/lib/lv-stat/lines";
import type * as MappingView from "@/lib/lv-stat/mapping-view";
import type * as DemoAccount from "@/lib/server/demo-account";
import type * as Competitors from "@/lib/server/lv-competitors";
import type * as LvLines from "@/lib/server/lv-lines";
import type * as LvMapping from "@/lib/server/lv-mapping";
import type * as Store from "@/lib/server/store";
import type { LvLineRecord } from "@/types/lv-stat";
import {
  loadContractModule,
  loadContractRoute,
  answer,
  captureErrors,
  closeDb,
  fakeRouteSession,
  registerServerOnlyHook,
} from "./fixtures/contract-hooks";
import {
  key,
  line,
  mappingReport,
  name,
  sub,
  v1Profile,
  v2Profile,
  writeLines,
  writeProfile,
} from "./fixtures/lv-stat-v2";

// 스테이징 LV 서비스 2판(공고 줄 매핑)의 웹 쪽 계약 시험. 공고 글은 쓰지 않고 지어낸 키와 합성 값을 쓴다. 줄 글이 있어야
// 하는 두 describe(line key·mapping lines api)만 지어낸 줄 글을 쓴다.

// lib/server 모듈의 `import "server-only"`를 Node에서 빈 모듈로 잇고, 이 파일의 시험이 끝나면 되돌린다
// (fixtures/contract-hooks.ts). 그런 모듈은 시험 안에서 동적 import로 읽는다.
const deregisterServerOnly = registerServerOnlyHook();
test.afterAll(deregisterServerOnly);

test.describe("line store", () => {
  let lines: typeof LvLines;
  let dataDir: string;
  let previousDataDir: string | undefined;
  // 모양 때문에 버린 파일의 서버 기록(시험 출력이 깨끗하게 모은다)
  let errors: ReturnType<typeof captureErrors>;
  const notYet = { status: "not_mapped_yet", lines: 0, records: [] };

  test.beforeAll(async () => {
    lines = loadContractModule("@/lib/server/lv-lines");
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

// 줄 점수와 축 값(약속 C4와 웹 보충 W1~W6). 줄의 뜻은 주석에만 쓰고, 기대값은 fixture 값에서 손으로 셌다.
test.describe("line score", () => {
  let lineCodes: typeof Lines.lineCodes;
  let lineValues: typeof Lines.lineValues;
  let lineRow: typeof Lines.lineRow;
  let postingAxisCodes: typeof Lines.postingAxisCodes;
  let postingAxes: typeof Lines.postingAxes;

  // 순수 모듈이지만 위 describe처럼 beforeAll에서 읽는다(모듈이 없으면 이 describe만 실패한다).
  test.beforeAll(async () => {
    ({ lineCodes, lineValues, lineRow, postingAxisCodes, postingAxes } =
      loadContractModule("@/lib/lv-stat/lines"));
  });

  const P = v2Profile();
  const V1 = v1Profile();
  const R = {
    awsBackend: line(1, {
      categories: ["O", "B"],
      names: [name("AWS", "cloud", "O")],
    }), // 'AWS 기반 백엔드 개발'
    javaSpring: line(2, {
      categories: ["L", "B"],
      names: [
        name("Java", "language", "L"),
        name("Java", "language", "B"),
        name("Spring", "backend_framework", "B", "choose"),
      ],
    }),
    mysqlExample: line(3, {
      categories: ["D"],
      names: [name("MySQL", "rdbms", "D", "example")],
    }), // 'MySQL 등 관계형 DB'
    kafka: line(4, { categories: ["E"], names: [name("Kafka", "mq", "E")] }),
    aurora: line(5, {
      categories: ["D"],
      names: [name("Aurora", "rdbms", "D")],
    }), // 진짜 정의에서도 잴 수 없는 rdbms 이름(Task A4 UNDETECTABLE)
    redis: line(6, {
      categories: ["D", "B"],
      names: [name("Redis", "nosql", "D"), name("Redis", "nosql", "B")],
    }),
    async: line(7, {
      categories: ["B"],
      branches: [{ branch: "async", category: "B" }],
    }),
    batch: line(8, {
      categories: ["B"],
      branches: [{ branch: "batch", category: "B" }],
    }),
    cloud: line(9, {
      categories: ["O"],
      kinds: [{ kind: "cloud", category: "O" }],
    }),
    aiTool: line(10, { categories: ["A"], aiTool: true }),
    frontend: line(11, { categories: ["F"] }),
    react: line(12, {
      categories: ["F"],
      names: [name("React", "frontend_framework", "F")],
    }),
    python: line(13, {
      categories: ["L"],
      names: [name("Python", "language", "L")],
    }),
    go: line(14, { categories: ["L"], names: [name("Go", "language", "L")] }),
    qsh: line(15, { status: "excluded", reason: "qsh" }),
    undecided: line(16, { status: "undecided", categories: ["B"] }),
    llm: line(17, {
      categories: ["A"],
      branches: [{ branch: "llm", category: "A" }],
    }),
    plainLWithQ: line(18, { categories: ["L", "Q"] }),
    fallback: line(19, { categories: ["B"], cause: "no_key" }), // 규칙 대체 답으로 매핑된 줄
    nosqlKind: line(20, {
      categories: ["D"],
      kinds: [{ kind: "nosql", category: "D" }],
    }),
    auroraBackend: line(21, {
      categories: ["D", "B"],
      names: [name("Aurora", "rdbms", "D")],
    }),
    auroraExample: line(22, {
      categories: ["D"],
      names: [name("Aurora", "rdbms", "D", "example")],
    }), // 'Aurora 등 관계형 DB'
  };
  test("rule 2: a written name scores only by that name; other categories use rule 5", () => {
    expect(lineValues(R.awsBackend, P)).toEqual({ O: 1.0, B: 2.4 });
    expect(lineValues(R.javaSpring, P)).toEqual({ L: 2.5, B: 2.4 });
    expect(lineValues(R.python, P)).toEqual({ L: 3.5 });
    expect(lineValues(R.go, P)).toEqual({ L: 0 });
  });
  test("rule 2 under L: a language without a languages cell is 0 only when the L LV is a number; a null L LV makes it unknown", () => {
    // 작업자가 L을 재지 못하면(final-prog 없음·깨짐) L.lv가 null이고 languages는 빈 맵이다(B10). 그때 안 쓴 언어는 0이 아니라 모름이다.
    const noL = v2Profile(undefined, (x) => {
      x.categories.L.lv = null;
      x.categories.L.languages = {};
      x.categories.L.best = null;
    });
    expect(lineValues(R.go, noL)).toEqual({ L: "unknown" });
    expect(lineValues(R.python, noL)).toEqual({ L: "unknown" });
    expect(lineValues(R.javaSpring, noL)).toEqual({ L: "unknown", B: 2.4 }); // B는 제 이름(Spring 2.4)으로
    expect(lineRow(R.go, noL)).toBeNull();
    expect(postingAxes([R.go, R.python, R.plainLWithQ], noL)).toEqual({
      axes: {},
      unknownAxes: { L: 3 },
    });
    // L.lv가 확인된 숫자(0 포함)이면 칸이 없는 언어는 안 쓴 언어라 0이다.
    const zeroL = v2Profile(undefined, (x) => {
      x.categories.L.lv = 0;
      x.categories.L.languages = {};
      x.categories.L.best = null;
    });
    expect(lineValues(R.go, zeroL)).toEqual({ L: 0 });
    expect(lineValues(R.go, P)).toEqual({ L: 0 });
  });
  test("rule 4 example: the same kind also counts", () =>
    expect(lineValues(R.mysqlExample, P)).toEqual({ D: 3.0 }));
  test("rule 4 example: the kind is a candidate only when its byKind lv is a number (W4)", () => {
    expect(lineValues(R.auroraExample, P)).toEqual({ D: 3.0 }); // Aurora는 모름, rdbms 3.0
    const nullKind = v2Profile(
      undefined,
      (x) => (x.categories.D.byKind = { rdbms: sub(null) }),
    );
    const noKind = v2Profile(undefined, (x) => (x.categories.D.byKind = {}));
    expect(lineValues(R.auroraExample, nullKind)).toEqual({ D: "unknown" }); // 0이 되지 않는다
    expect(lineValues(R.auroraExample, noKind)).toEqual({ D: "unknown" });
  });
  test("a measurable name I did not use is 0", () =>
    expect(lineValues(R.kafka, P)).toEqual({ E: 0 }));
  test("a name the worker cannot measure is unknown, not 0 (Review Focus 2)", () =>
    expect(lineValues(R.aurora, P)).toEqual({ D: "unknown" }));
  test("a name I used without a value is unknown", () => {
    expect(lineValues(R.redis, P)).toEqual({ D: "unknown", B: "unknown" });
    expect(lineValues(R.react, P)).toEqual({ F: "unknown" });
  });
  test("rules 3 and 6: kind and branch lines use only that evidence", () => {
    expect(lineValues(R.async, P)).toEqual({ B: 1.2 });
    expect(lineValues(R.batch, P)).toEqual({ B: 0 }); // P의 batch는 lv 0 칸(쓰지 않은 갈래)
    expect(lineValues(R.cloud, P)).toEqual({ O: 1.0 });
    expect(lineValues(R.nosqlKind, P)).toEqual({ D: 0 }); // P의 nosql은 lv 0 칸(쓰지 않은 종류)
    expect(lineValues(R.llm, P)).toEqual({ A: 1.0 });
  });
  test("W2: a missing branch or kind entry is unknown in every phase; only an entry with lv 0 gives 0", () => {
    for (const phase2 of ["done", "running", "cut", "skipped"] as const) {
      const p = v2Profile(undefined, (x) => (x.phase2 = phase2));
      // 옛 정의 판으로 잰 프로필처럼 그 갈래·종류 칸이 없다.
      const missing = v2Profile(undefined, (x) => {
        x.phase2 = phase2;
        delete x.categories.B.byBranch.batch;
        delete x.categories.D.byKind.nosql;
      });
      expect(lineValues(R.batch, p), phase2).toEqual({ B: 0 });
      expect(lineValues(R.nosqlKind, p), phase2).toEqual({ D: 0 });
      expect(lineValues(R.batch, missing), phase2).toEqual({ B: "unknown" });
      expect(lineValues(R.nosqlKind, missing), phase2).toEqual({
        D: "unknown",
      });
      expect(lineValues(R.async, missing), phase2).toEqual({ B: 1.2 });
      expect(lineValues(R.kafka, missing), phase2).toEqual({ E: 0 });
    }
  });
  test("W6: a branch entry with a null lv is unknown in every phase, never 0", () => {
    const both = line(23, {
      categories: ["B"],
      branches: [
        { branch: "batch", category: "B" },
        { branch: "async", category: "B" },
      ],
    });
    for (const phase2 of ["done", "running", "cut", "skipped"] as const) {
      const p = v2Profile(undefined, (x) => {
        x.phase2 = phase2;
        x.categories.B.byBranch = {
          ...x.categories.B.byBranch,
          batch: sub(null),
        };
      });
      expect(lineValues(R.batch, p), phase2).toEqual({ B: "unknown" });
      expect(lineValues(both, p), phase2).toEqual({ B: 1.2 }); // 모름이 아닌 후보(async 1.2)의 최댓값
    }
  });
  test("W6: a kind entry with a null lv is unknown in every phase, never 0", () => {
    for (const phase2 of ["done", "running", "cut", "skipped"] as const) {
      const p = v2Profile(undefined, (x) => {
        x.phase2 = phase2;
        x.categories.D.byKind = { ...x.categories.D.byKind, nosql: sub(null) };
      });
      expect(lineValues(R.nosqlKind, p), phase2).toEqual({ D: "unknown" });
    }
  });
  test("rule 7: AI coding tool lines", () => {
    expect(lineValues(R.aiTool, P)).toEqual({ A: 0.5 });
    expect(
      lineValues(
        R.aiTool,
        v2Profile(undefined, (x) => (x.aiTool = { prStage: 3, trace: true })),
      ),
    ).toEqual({ A: 3 });
    expect(
      lineValues(
        R.aiTool,
        v2Profile(undefined, (x) => (x.aiTool = { prStage: 0, trace: false })),
      ),
    ).toEqual({ A: 0 });
  });
  test("rule 1: an AI coding tool line is unknown when the worker could not confirm the trace (trace null)", () => {
    const noTrace = v2Profile(
      undefined,
      (x) => (x.aiTool = { prStage: 0, trace: null }),
    );
    expect(lineValues(R.aiTool, noTrace)).toEqual({ A: "unknown" }); // 0이 되지 않는다
    // 검증된 AI PR 단계가 1 이상이면 흔적을 확인했는지와 관계없이 그 단계다.
    expect(
      lineValues(
        R.aiTool,
        v2Profile(undefined, (x) => (x.aiTool = { prStage: 2, trace: null })),
      ),
    ).toEqual({ A: 2 });
    // 모름인 A는 행의 unknownCodes와 축의 모름 줄 수로 센다.
    const toolWithB = line(52, { categories: ["A", "B"], aiTool: true });
    expect(lineRow(toolWithB, noTrace)).toMatchObject({
      categoryCodes: ["A", "B"],
      usedCodes: ["B"],
      unknownCodes: ["A"],
      score: 48,
      categoryValues: { A: null, B: 48 },
    });
    expect(lineRow(R.aiTool, noTrace)).toBeNull();
    expect(postingAxes([R.aiTool], noTrace)).toEqual({
      axes: {},
      unknownAxes: { A: 1 },
    });
    expect(postingAxes([R.aiTool, R.llm], noTrace).axes).toEqual({
      A: { score: 20, lines: 1, unknownLines: 1 },
    });
  });
  test("rule 5: no name uses the highest LV of the category; a null category LV is unknown", () => {
    expect(lineValues(R.plainLWithQ, P)).toEqual({ L: 3.5 });
    expect(lineValues(R.frontend, P)).toEqual({ F: "unknown" });
  });
  test("only mapped lines are scored; a mapped line with a cause scores like any mapped line", () => {
    expect(lineValues(R.qsh, P)).toEqual({});
    expect(lineValues(R.undecided, P)).toEqual({});
    expect(lineValues(R.fallback, P)).toEqual({ B: 2.4 });
  });
  test("a v1 profile scores plain lines by the category LV; name, branch, kind and AI-tool lines are unknown (Review Focus 1)", () => {
    expect(lineValues(R.awsBackend, V1)).toEqual({ O: "unknown", B: 2.0 });
    expect(lineValues(R.javaSpring, V1)).toEqual({
      L: "unknown",
      B: "unknown",
    });
    expect(lineValues(R.async, V1)).toEqual({ B: "unknown" });
    expect(lineValues(R.cloud, V1)).toEqual({ O: "unknown" });
    expect(lineValues(R.aiTool, V1)).toEqual({ A: "unknown" });
    expect(lineValues(R.plainLWithQ, V1)).toEqual({ L: 3.5 });
    expect(lineValues(R.frontend, V1)).toEqual({ F: "unknown" });
  });
  test("rows carry the line key, no text, the category values and the unknown codes", () => {
    expect(lineRow(R.awsBackend, P)).toEqual({
      keywordId: key(1),
      text: "",
      categoryCodes: ["O", "B"],
      usedCodes: ["O", "B"],
      score: 34,
      referenceScore: null,
      referenceKind: null,
      evaluationKind: "CONFIRMED",
      evaluatedAt: "2026-11-28T01:00:00.000Z",
      categoryValues: { O: 20, B: 48 },
      unknownCodes: [],
    });
    expect(lineRow(R.auroraBackend, P)).toMatchObject({
      categoryCodes: ["D", "B"],
      usedCodes: ["B"],
      unknownCodes: ["D"],
      score: 48,
      categoryValues: { D: null, B: 48 },
    });
    expect(lineRow(R.redis, P)).toBeNull();
    expect(lineRow(R.aiTool, P)).toMatchObject({
      score: 10,
      categoryValues: { A: 10 },
    });
  });
  test("axis values are the mean of known values × 20; unknown lines are counted; all-unknown categories stand apart", () => {
    const records = [
      R.awsBackend,
      R.javaSpring,
      R.mysqlExample,
      R.kafka,
      R.aurora,
      R.redis,
      R.async,
      R.batch,
      R.cloud,
      R.aiTool,
      R.frontend,
      R.react,
      R.python,
      R.go,
      R.qsh,
      R.undecided,
      R.llm,
    ];
    expect(postingAxisCodes(records)).toEqual([
      "L",
      "O",
      "B",
      "E",
      "D",
      "F",
      "A",
    ]);
    expect(postingAxes(records, P)).toEqual({
      axes: {
        L: { score: 40, lines: 3, unknownLines: 0 },
        O: { score: 20, lines: 2, unknownLines: 0 },
        B: { score: 30, lines: 4, unknownLines: 1 },
        E: { score: 0, lines: 1, unknownLines: 0 },
        D: { score: 60, lines: 1, unknownLines: 2 },
        A: { score: 15, lines: 2, unknownLines: 0 },
      },
      unknownAxes: { F: 2 },
    });
  });
  test("an axis value rounds an exact half up and counts a line key once", () => {
    const L = (n: number, lang: string) =>
      line(n, { categories: ["L"], names: [name(lang, "language", "L")] });
    expect(
      postingAxes(
        [L(31, "Java"), L(32, "Go"), L(33, "Rust"), L(34, "Kotlin")],
        P,
      ).axes.L,
    ).toEqual({ score: 13, lines: 4, unknownLines: 0 }); // 25 × 2 ÷ 4 = 12.5
    expect(postingAxes([R.python, R.python], P).axes.L).toEqual({
      score: 70,
      lines: 1,
      unknownLines: 0,
    });
  });

  // 아래 넷은 위 시험이 정하지 못하는 약속을 본다: 카테고리마다의 규칙 차례(C4 1~5번), 5번이 보는 칸,
  // 이름의 칸(languages·byLanguage·byTech, 자기 키만), lineCodes와 행 점수의 반올림.
  test("per category, the first rule with evidence for it decides: the AI tool flag (A only), then names, then branches, then kinds", () => {
    const nameAndBranch = line(41, {
      categories: ["B"],
      names: [name("Spring", "backend_framework", "B")],
      branches: [{ branch: "async", category: "B" }],
    });
    const branchAndKind = line(42, {
      categories: ["B"],
      branches: [{ branch: "async", category: "B" }],
      kinds: [{ kind: "backend_framework", category: "B" }],
    });
    const toolAndName = line(43, {
      categories: ["A"],
      aiTool: true,
      names: [name("LangChain", "llm_framework", "A")],
    });
    expect(lineValues(nameAndBranch, P)).toEqual({ B: 2.4 }); // Spring 2.4(async 1.2가 아님)
    expect(lineValues(branchAndKind, P)).toEqual({ B: 1.2 }); // async 1.2(backend_framework 2.4가 아님)
    expect(lineValues(toolAndName, P)).toEqual({ A: 0.5 }); // AI 도구 0.5(LangChain 1.0이 아님)
    // 근거는 제 카테고리만 정한다. 줄의 다른 카테고리는 5번이다(B 2.4, D 3.0).
    const toolWithB = line(47, { categories: ["A", "B"], aiTool: true });
    const branchWithD = line(48, {
      categories: ["B", "D"],
      branches: [{ branch: "async", category: "B" }],
    });
    const kindWithB = line(49, {
      categories: ["O", "B"],
      kinds: [{ kind: "cloud", category: "O" }],
    });
    expect(lineValues(toolWithB, P)).toEqual({ A: 0.5, B: 2.4 });
    expect(lineValues(branchWithD, P)).toEqual({ B: 1.2, D: 3.0 });
    expect(lineValues(kindWithB, P)).toEqual({ O: 1.0, B: 2.4 });
  });
  test("rule 5 takes the highest value in every map of the category; L also takes its language values, in v1 too", () => {
    const plain = line(44, { categories: ["L", "O", "B", "D", "A"] });
    // 카테고리마다 한 칸만 가장 높다: L languages · O byKind · B byBranch · D byLanguage · A byTech
    const high = v2Profile(undefined, (x) => {
      x.categories.L.languages = { ...x.categories.L.languages, Kotlin: 4.1 };
      x.categories.O.byKind = { cloud: sub(4.2) };
      x.categories.B.byBranch = { async: sub(4.3) };
      x.categories.D.byLanguage = { SQL: sub(4.4) };
      x.categories.A.byTech = { LangChain: sub(4.5) };
    });
    expect(lineValues(plain, high)).toEqual({
      L: 4.1,
      O: 4.2,
      B: 4.3,
      D: 4.4,
      A: 4.5,
    });
    const v1 = v1Profile();
    v1.categories.L.languages = { Kotlin: 4.1 };
    expect(lineValues(plain, v1)).toEqual({
      L: 4.1,
      O: 1.5,
      B: 2.0,
      D: 3.0,
      A: 1.0,
    });
  });
  test("a name is read from languages (L), byLanguage (a language outside L) or byTech, by its own keys only", () => {
    const javaBackend = line(50, {
      categories: ["B"],
      names: [name("Java", "language", "B")],
    });
    expect(lineValues(javaBackend, P)).toEqual({ B: 2.2 }); // byLanguage Java 2.2
    // constructor·toString·valueOf는 JS 객체에서 읽히는 키지만, 프로필 맵에는 그 칸이 없다.
    const own = line(45, {
      categories: ["L", "O", "B", "D", "A"],
      names: [
        name("toString", "language", "L"),
        name("constructor", "cloud", "O"),
        name("toString", "language", "B"),
      ],
      kinds: [{ kind: "valueOf", category: "D" }],
      branches: [{ branch: "constructor", category: "A" }],
    });
    // 없는 칸이라 L 언어는 0, D 종류·A 갈래는 모름(W2)이고, O·B는 잴 수 있는 이름(detectable)이라 0이다.
    const p = v2Profile(undefined, (x) => {
      x.detectable.O = ["constructor"];
      x.detectable.B = ["toString"];
    });
    expect(lineValues(own, p)).toEqual({
      L: 0,
      O: 0,
      B: 0,
      D: "unknown",
      A: "unknown",
    });
  });
  test("lineCodes keeps a mapped line's scored categories once each, in record order; a row score rounds an exact half up", () => {
    const twice = line(46, { categories: ["B", "Q", "L", "B", "S"] });
    expect(lineCodes(twice)).toEqual(["B", "L"]);
    expect(lineCodes(R.undecided)).toEqual([]);
    expect(lineRow(twice, P)).toMatchObject({
      categoryCodes: ["B", "L"],
      usedCodes: ["B", "L"],
      score: 59,
    }); // (24 + 35) × 2 ÷ 2
    expect(postingAxes([twice], P).axes).toEqual({
      L: { score: 70, lines: 1, unknownLines: 0 },
      B: { score: 48, lines: 1, unknownLines: 0 },
    });
    const half = line(51, { categories: ["L", "B", "D", "E"] });
    expect(lineRow(half, P)).toMatchObject({
      score: 45, // (35 + 24 + 30 + 0) × 2 ÷ 4 = 44.5
      categoryValues: { L: 70, B: 48, D: 60, E: 0 },
    });
  });
});

// 경쟁자 평균(약속 C5의 경쟁자 규칙). 그 공고에 지원한 다른 회원의 2판 프로필로 공고 축마다
// 평균을 낸다. 답에는 인원과 축마다의 정수 평균만 있다. 기대값은 fixture 값에서 손으로 셌다.
test.describe("competitors", () => {
  let competitors: typeof Competitors;
  let realStore: typeof Store;
  let demoAccount: typeof DemoAccount.demoAccount;
  let dataDir: string;
  // 읽지 못한 프로필의 서버 기록(시험 출력이 깨끗하게 모은다)
  let errors: ReturnType<typeof captureErrors>;
  // 이 describe가 바꾸는 환경 변수. 시험마다 처음 값으로 되돌린다.
  const envKeys = [
    "CAREER_DATA_DIR",
    "CAREER_PROFILE_NAMESPACE",
    "CAREER_PROFILE_DATABASE_URL",
    "CAREER_ACCOUNT_STORE",
  ] as const;
  const shared = globalThis as { careerLevelPool?: unknown };
  let previousPool: unknown;
  let afterCandidateRead: (() => Promise<void>) | undefined;
  const savedEnv: Partial<Record<(typeof envKeys)[number], string>> = {};

  test.beforeAll(async () => {
    competitors = loadContractModule("@/lib/server/lv-competitors");
    realStore = loadContractModule("@/lib/server/store");
    ({ demoAccount } = loadContractModule("@/lib/server/demo-account"));
  });

  test.beforeEach(async () => {
    for (const variable of envKeys) savedEnv[variable] = process.env[variable];
    closeDb();
    dataDir = await mkdtemp(path.join(tmpdir(), "lv-stat-competitors-"));
    process.env.CAREER_DATA_DIR = dataDir;
    process.env.CAREER_PROFILE_NAMESPACE = "staging";
    process.env.CAREER_PROFILE_DATABASE_URL = "synthetic-applications";
    process.env.CAREER_ACCOUNT_STORE = "rds";
    const db = realStore.db();
    db.exec(`ATTACH DATABASE ':memory:' AS public;
      CREATE TABLE public.career_job_application(namespace TEXT, subject_id TEXT, job_id TEXT, is_accepted BOOLEAN);
      CREATE TABLE public.career_account(namespace TEXT, subject_id TEXT, email TEXT, PRIMARY KEY(namespace,subject_id));`);
    previousPool = shared.careerLevelPool;
    shared.careerLevelPool = {
      async query(sql: string, args: string[]) {
        // PostgreSQL 전용 지원 INSERT는 합성한다. 후보 SELECT는 매개변수와 SQL을 그대로 실행한다.
        if (sql.startsWith("INSERT INTO public.career_job_application")) {
          apply(args[1], args[2], args[0]);
          return { rows: [], rowCount: 1 };
        }
        const params = Object.fromEntries(
          args.map((value, i) => [i + 1, value]),
        );
        const rows = db
          .prepare(sql)
          .all(params)
          .map((row) => ({
            ...row,
            is_accepted: row.is_accepted === null ? null : row.is_accepted === 1,
          }));
        await afterCandidateRead?.();
        return { rows, rowCount: rows.length };
      },
    };
    errors = captureErrors();
  });

  test.afterEach(async () => {
    afterCandidateRead = undefined;
    if (previousPool === undefined) delete shared.careerLevelPool;
    else shared.careerLevelPool = previousPool;
    errors.restore();
    closeDb();
    for (const variable of envKeys) {
      const value = savedEnv[variable];
      if (value === undefined) delete process.env[variable];
      else process.env[variable] = value;
    }
    await rm(dataDir, { recursive: true, force: true });
  });

  const viewer = { subjectId: "synthetic-subject", login: "synthetic-user" };
  // 공고 축은 B(이름 없는 줄)와 D('MySQL 등 관계형 DB' 줄)다.
  const posting = [
    line(101, { categories: ["B"] }),
    line(102, {
      categories: ["D"],
      names: [name("MySQL", "rdbms", "D", "example")],
    }),
  ];
  // 지원한 회원의 2판 프로필. B 줄 값은 B LV다(다른 B 칸이 비어 5번 규칙이 LV만 본다). D 줄 값은 MySQL 칸이다
  // (rdbms 칸이 없어 '예시' 종류 후보가 없다). mysql이 null이면 칸이 없고, MySQL이 usedTechs에 있어 모름이다.
  const rival = (
    id: string,
    login: string,
    b: number,
    mysql: number | null,
    analyzedAt = "2026-11-28T00:00:00.000Z",
  ) =>
    v2Profile(id, (p) => {
      p.login = login;
      p.analyzedAt = analyzedAt;
      p.categories.B = {
        ...p.categories.B,
        lv: b,
        byTech: {},
        byKind: {},
        byBranch: {},
        byLanguage: {},
      };
      p.categories.D = {
        ...p.categories.D,
        byTech: mysql === null ? {} : { MySQL: sub(mysql) },
        byKind: {},
      };
    });
  function apply(id: string, jobId = "be:9401", namespace = "staging") {
    const db = realStore.db();
    db.prepare("INSERT OR IGNORE INTO public.career_account VALUES(?,?,?)").run(
      namespace,
      id,
      `${id}@example.invalid`,
    );
    db.prepare(
      "INSERT INTO public.career_job_application(namespace,subject_id,job_id) VALUES(?,?,?)",
    ).run(namespace, id, jobId);
  }
  async function submitThirdApplication() {
    const fakeStore = path.join(dataDir, "session.cjs");
    await writeFile(
      fakeStore,
      [
        `Object.assign(exports, require(${JSON.stringify(require.resolve("../lib/server/store"))}));`,
        "exports.user = async () => ({ id: 'c3', email: 'c3@example.invalid' });",
      ].join("\n"),
    );
    const hook = registerHooks({
      resolve(spec, ctx, next) {
        return next(
          spec === "@/lib/server/store" &&
            ctx.parentURL?.endsWith("/app/api/job-applications/route.ts")
            ? fakeStore
            : spec,
          ctx,
        );
      },
    });
    try {
      const { POST } = loadContractRoute("@/app/api/job-applications/route");
      return await answer(
        await POST(
          new Request("http://local/api/job-applications", {
            method: "POST",
            headers: { origin: "http://local", host: "local" },
            body: JSON.stringify({ jobId: "be:9401" }),
          }),
        ),
      );
    } finally {
      hook.deregister();
    }
  }
  function removeThirdApplication() {
    realStore
      .db()
      .prepare(
        "DELETE FROM public.career_job_application WHERE subject_id='c3'",
      )
      .run();
  }
  // c1·c2·c3: B 2.0·3.0·2.5(× 20 = 40·60·50), MySQL 1.5·2.0·2.6(30·40·52)
  async function three() {
    for (const [id, b, m] of [
      ["c1", 2.0, 1.5],
      ["c2", 3.0, 2.0],
      ["c3", 2.5, 2.6],
    ] as const) {
      await writeProfile(dataDir, rival(id, `synthetic-${id}`, b, m));
      apply(id);
    }
  }
  const reference = async (
    ...args: Parameters<typeof Competitors.applicantReferences>
  ) => (await competitors.applicantReferences(...args)).reference;
  const ask = (records = posting, now = 1_000_000) =>
    reference("be:9401", viewer, records, now);

  test("three competitors give the integer average and the count only (Review Focus 5)", async () => {
    await three();
    const result = await ask();
    expect(result).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 50, D: 41 },
    }); // B 40·60·50, D 30·40·52
    expect(Object.keys(result!)).toEqual(["kind", "count", "axes"]);
  });
  test("fewer than three, or a posting without axes, gives null without a count (Review Focus 5)", async () => {
    await three();
    expect(
      await ask([line(103, { status: "excluded", reason: "qsh" })]),
    ).toBeNull(); // 축이 없다
    removeThirdApplication();
    expect(await ask()).toBeNull();
  });
  test("two accepted applicants stay private even when the competitor average is available", async () => {
    await three();
    for (const id of ["p1", "p2"]) {
      await writeProfile(dataDir, rival(id, `synthetic-${id}`, 4.5, 4.5));
      apply(id);
      realStore
        .db()
        .prepare("UPDATE public.career_job_application SET is_accepted=TRUE WHERE subject_id=?")
        .run(id);
    }
    expect(await competitors.applicantReferences("be:9401", viewer, posting))
      .toEqual({
        reference: { kind: "APPLIED_MEMBERS", count: 3, axes: { B: 50, D: 41 } },
        acceptedReference: null,
      });
  });
  test("me, guests, the demo account and my GitHub login are not competitors", async () => {
    await three();
    for (const [id, login] of [
      ["synthetic-subject", "synthetic-user"],
      ["c-guest", "synthetic-guest"],
      ["c-demo", "synthetic-demo"],
      ["c-local-demo", "synthetic-local-demo"],
      ["c-twin", "Synthetic-User"],
    ]) {
      await writeProfile(dataDir, rival(id, login, 5.0, 5.0));
      apply(id);
    }
    realStore.db().prepare("INSERT INTO guests VALUES(?)").run("c-guest");
    realStore
      .db()
      .prepare("INSERT INTO users(id,email,name,password) VALUES(?,?,?,?)")
      .run("c-local-demo", demoAccount.email, "데모", "x");
    realStore
      .db()
      .prepare("UPDATE public.career_account SET email=? WHERE subject_id=?")
      .run(demoAccount.email, "c-demo");
    expect(await ask()).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 50, D: 41 },
    });
  });
  test("only v2 profiles count (Review Focus 1)", async () => {
    await three();
    // 1판 B 2.0 → 40, 들어가면 48. 계정은 나와 달라 '같은 계정' 규칙으로 빠지지 않는다.
    await writeProfile(dataDir, {
      ...v1Profile("c-old"),
      login: "synthetic-old",
    });
    apply("c-old");
    expect(await ask([posting[0]])).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 50 },
    });
  });
  test("one per GitHub login, the latest analysis", async () => {
    await three();
    // c1과 같은 계정(대소문자만 다름)의 더 늦은 분석: B 4.0(80), MySQL 3.5(70)
    await writeProfile(
      dataDir,
      rival("c-later", "SYNTHETIC-C1", 4.0, 3.5, "2026-11-28T05:00:00.000Z"),
    );
    apply("c-later");
    expect(await ask()).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 63, D: 54 },
    }); // B 80·60·50, D 70·40·52
    await writeProfile(
      dataDir,
      rival("c-later", "SYNTHETIC-C1", 4.0, 3.5, "2026-11-27T00:00:00.000Z"),
    );
    expect(await ask(posting, 2_000_000)).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 50, D: 41 },
    });
  });
  test("a competitor without a value on every axis does not count", async () => {
    await three();
    removeThirdApplication();
    await writeProfile(
      dataDir,
      rival("c-partial", "synthetic-partial", 3.0, null),
    );
    apply("c-partial");
    expect(await ask()).toBeNull();
    // c3이 다시 지원하고 60초 뒤에 물으면(목록을 새로 읽음) 셋이 센다. c-partial은 인원에도 평균에도 들지 않는다
    // (넷으로 나누면 B 150 ÷ 4 = 37.5).
    apply("c3");
    expect(await ask(posting, 1_060_000)).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 50, D: 41 },
    });
  });
  test("the average is kept for 60 seconds", async () => {
    await three();
    expect(await ask(posting, 1_000_000)).toMatchObject({ count: 3 });
    await rm(
      await writeProfile(dataDir, rival("c3", "synthetic-c3", 2.5, 2.6)),
    );
    expect(await ask(posting, 1_059_999)).toMatchObject({ count: 3 });
    expect(await ask(posting, 1_060_000)).toBeNull();
  });
  test("a bookmark counts only after the member applies, even when an older read finishes later", async () => {
    await three();
    removeThirdApplication();
    realStore
      .db()
      .prepare("INSERT INTO saved_jobs VALUES(?,?,?,?)")
      .run("c3", "be:9401", "{}", 1);
    expect(await ask()).toBeNull();
    const snapshot = Promise.withResolvers<void>();
    const release = Promise.withResolvers<void>();
    afterCandidateRead = () => {
      afterCandidateRead = undefined;
      snapshot.resolve();
      return release.promise;
    };
    const pending = ask(posting, 1_060_000);
    try {
      expect(
        await Promise.race([
          snapshot.promise.then(() => true),
          pending.then(() => false),
        ]),
      ).toBe(true);
      expect(await submitThirdApplication()).toEqual({
        status: 200,
        cacheControl: "no-store",
        body: { applied: true },
      });
      expect((await ask(posting, 1_060_001))?.count).toBe(3);
    } finally {
      release.resolve();
      await pending;
    }
    expect((await ask(posting, 1_060_002))?.count).toBe(3);
  });
  test("a competitor profile that cannot be read is skipped and logged as a count only", async () => {
    await three();
    const file = await writeProfile(
      dataDir,
      rival("c3", "synthetic-c3", 2.5, 2.6),
    );
    await rm(file);
    await mkdir(file); // 읽으면 던진다
    expect(await ask()).toBeNull();
    expect(errors.calls).toEqual([
      ["LV competitor profiles skipped", { count: 1 }],
    ]);
  });
  test("an average rounds an exact half up", async () => {
    for (const [id, b] of [
      ["h1", 2.0],
      ["h2", 2.0],
      ["h3", 2.0],
      ["h4", 2.1],
    ] as const) {
      await writeProfile(dataDir, rival(id, `synthetic-${id}`, b, 1.0));
      apply(id);
    }
    expect(await ask([posting[0]])).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 4,
      axes: { B: 41 },
    }); // 162 ÷ 4 = 40.5
  });

  // 아래 셋은 위 시험이 닿지 않는 규칙을 본다: 축이 없으면 회원을 읽지 않고 목록도 두지 않음, 그 공고에 지원한 회원만
  // (SQL의 job_id), 공고마다 따로인 60초 목록(목록 키의 jobId), 프로필이 없는 회원(세지도 기록하지도 않음),
  // 데모 계정의 id(demo-user), 계정과 관계없이 빠지는 내 id, 요청마다 빼는 나(보는 사람 계정의
  // 대소문자도 무시).
  test("a posting without axes reads no applicant and keeps no list", async () => {
    await three();
    const file = await writeProfile(
      dataDir,
      rival("c3", "synthetic-c3", 2.5, 2.6),
    );
    await rm(file);
    await mkdir(file); // 읽으면 던진다
    expect(
      await ask([line(103, { status: "excluded", reason: "qsh" })]),
    ).toBeNull();
    expect(errors.calls).toEqual([]); // 회원 프로필을 읽지 않았다
    await rm(file, { recursive: true });
    await writeProfile(dataDir, rival("c3", "synthetic-c3", 2.5, 2.6));
    // 같은 시각이라도 축이 있는 부름은 목록을 새로 읽는다.
    expect(await ask()).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 50, D: 41 },
    });
  });
  test("only applicants for this namespace and posting count, and each posting keeps its own list", async () => {
    await three();
    // d1·d2·d3은 다른 공고에만 지원했다: B 4.0·4.0·5.0(80·80·100), MySQL 1.0(20)
    for (const [id, b] of [
      ["d1", 4.0],
      ["d2", 4.0],
      ["d3", 5.0],
    ] as const) {
      await writeProfile(dataDir, rival(id, `synthetic-${id}`, b, 1.0));
      apply(id, "be:9402");
    }
    const savedOnly = "synthetic-bookmark";
    await writeProfile(dataDir, rival(savedOnly, savedOnly, 5, 5));
    realStore
      .db()
      .prepare("INSERT INTO saved_jobs VALUES(?,?,?,?)")
      .run(savedOnly, "be:9401", "{}", 1);
    const elsewhere = "synthetic-elsewhere";
    await writeProfile(dataDir, rival(elsewhere, elsewhere, 5, 5));
    apply(elsewhere, "be:9401", "elsewhere");
    apply("c-none"); // 이 공고에 지원했지만 분석한 적이 없어 프로필이 없다: 세지 않고 서버 기록도 없다
    expect(await ask()).toEqual({
      kind: "APPLIED_MEMBERS",
      count: 3,
      axes: { B: 50, D: 41 },
    });
    // 같은 60초 안이라도 다른 공고는 그 공고에 지원한 회원으로 센다: B 260 ÷ 3 = 86.7
    expect(
      await reference(
        "be:9402",
        viewer,
        posting,
        1_000_000,
      ),
    ).toEqual({ kind: "APPLIED_MEMBERS", count: 3, axes: { B: 87, D: 20 } });
    process.env.CAREER_PROFILE_NAMESPACE = "elsewhere";
    expect(await ask()).toBeNull(); // 같은 공고라도 다른 네임스페이스의 60초 목록을 공유하지 않는다.
    expect(errors.calls).toEqual([]); // 읽지 못한 프로필이 없으면 서버 기록도 없다
  });
  test("my id is out under any login, the demo account is out by its id, and each viewer filters the shared list", async () => {
    await three();
    // 나와, users 줄이 없는 데모 계정(id demo-user)도 지원했다: 둘 다 B 5.0·MySQL 5.0(100·100)
    for (const [id, login] of [
      ["synthetic-subject", "synthetic-user"],
      ["demo-user", "synthetic-demo-user"],
    ]) {
      await writeProfile(dataDir, rival(id, login, 5.0, 5.0));
      apply(id);
    }
    // 내 GitHub 계정이 저장된 내 프로필의 계정과 달라도(다시 분석해 계정이 바뀌었는데 60초 목록이 옛 프로필을
    // 들고 있을 때) 나는 id로 빠진다.
    expect(
      await reference(
        "be:9401",
        { subjectId: "synthetic-subject", login: "synthetic-renamed" },
        posting,
        1_000_000,
      ),
    ).toEqual({ kind: "APPLIED_MEMBERS", count: 3, axes: { B: 50, D: 41 } });
    // 같은 60초 목록을 c1이 읽으면 c1만 빠지고 나는 c1의 경쟁자다: B (60 + 50 + 100) ÷ 3, D (40 + 52 + 100) ÷ 3
    expect(
      await reference(
        "be:9401",
        { subjectId: "c1", login: "synthetic-c1" },
        posting,
        1_000_001,
      ),
    ).toEqual({ kind: "APPLIED_MEMBERS", count: 3, axes: { B: 70, D: 64 } });
    // 보는 사람의 계정에 대문자가 있어도 같은 계정은 빠진다: SYNTHETIC-C2로 보면 c2가 빠진다.
    // B (40 + 50 + 100) ÷ 3 = 63.3, D (30 + 52 + 100) ÷ 3 = 60.7
    expect(
      await reference(
        "be:9401",
        { subjectId: "synthetic-viewer", login: "SYNTHETIC-C2" },
        posting,
        1_000_002,
      ),
    ).toEqual({ kind: "APPLIED_MEMBERS", count: 3, axes: { B: 63, D: 61 } });
  });
});

// app/api/lv-stat/mapping/route.ts의 GET(공고 줄 매핑의 점검 숫자)을 직접 부른다. route의 store·notices만
// 시험용으로 바꾼다(fixtures/contract-hooks.ts fakeRouteSession). 로그인 사용자와 손님 id는 시험이 정하고, route가
// 부른 user·isGuest와 인자는 calls에 차례대로 쌓인다. 점검 숫자 파일(lines/report.json)은 진짜로 읽고, 시험마다 새
// CAREER_DATA_DIR에 쓴다.
test.describe("mapping api", () => {
  let GET: typeof MappingRoute.GET;
  let demoAccount: typeof DemoAccount.demoAccount;
  let dataDir: string;
  // 읽지 못하거나 버린 점검 숫자의 서버 기록(시험 출력이 깨끗하게 모은다)
  let errors: ReturnType<typeof captureErrors>;
  // 이 describe가 바꾸는 환경 변수. 시험마다 처음 값으로 되돌린다.
  const envKeys = ["CAREER_DATA_DIR", "CAREER_LV_STAT"] as const;
  const savedEnv: Partial<Record<(typeof envKeys)[number], string>> = {};

  const login = fakeRouteSession("/app/api/lv-stat/mapping/route.ts", {
    notices: true,
  });
  // calls: route가 부른 store 함수와 인자(시험마다 비운다)
  const { calls, as, member, guest } = login;
  const demo = () =>
    as({ id: "demo-user", email: demoAccount.email, name: demoAccount.name });

  const reportFile = () =>
    path.join(dataDir, "lv-stat", "lines", "report.json");
  // 작업자처럼 lines/ 폴더(빈 공고 색인)를 두고 점검 숫자 파일을 준 그대로 쓴다.
  async function writeReport(value: unknown) {
    await writeLines(dataDir, {}, []);
    await writeFile(reportFile(), JSON.stringify(value));
  }
  const get = async () => answer(await GET());
  const found = (report: unknown) => ({
    status: 200,
    cacheControl: "private, no-store",
    body: { report },
  });

  test.beforeAll(async () => {
    await login.install();
    ({ demoAccount } = loadContractModule("@/lib/server/demo-account"));
    ({ GET } = loadContractModule("@/app/api/lv-stat/mapping/route"));
  });

  test.afterAll(async () => {
    await login.teardown();
  });

  test.beforeEach(async () => {
    for (const variable of envKeys) savedEnv[variable] = process.env[variable];
    dataDir = await mkdtemp(path.join(tmpdir(), "lv-stat-mapping-"));
    process.env.CAREER_DATA_DIR = dataDir;
    // 스테이징 웹처럼 스위치를 켠다. 꺼진 경우(운영)는 따로 시험한다.
    process.env.CAREER_LV_STAT = "on";
    login.reset();
    login.session.admins = ["admin-a"];
    errors = captureErrors();
  });

  test.afterEach(async () => {
    errors.restore();
    for (const variable of envKeys) {
      const value = savedEnv[variable];
      if (value === undefined) delete process.env[variable];
      else process.env[variable] = value;
    }
    await rm(dataDir, { recursive: true, force: true });
  });

  test("with the switch off it is 404 before the session is read", async () => {
    // 읽으면 던지는 점검 숫자 자리(폴더, 켜면 500: 아래 시험)가 있어도 404다. 세션도 파일도 읽지 않는다.
    await mkdir(reportFile(), { recursive: true });
    process.env.CAREER_LV_STAT = "off";
    member("admin-a");
    expect(await get()).toEqual({
      status: 404,
      cacheControl: "private, no-store",
      body: { error: "GitHub 분석을 쓸 수 없어요." },
    });
    expect(calls).toEqual([]);
    expect(errors.calls).toEqual([]);
  });

  test("signed-out visitors and guests get 401", async () => {
    await writeReport(mappingReport()); // 숫자가 있어도 주지 않는다
    const signIn = {
      status: 401,
      cacheControl: "private, no-store",
      body: { error: "로그인이 필요합니다." },
    };
    as(null);
    expect(await get()).toEqual(signIn);
    expect(calls.splice(0)).toEqual([["user"]]);
    guest("synthetic-guest");
    expect(await get()).toEqual(signIn);
    expect(calls.splice(0)).toEqual([["user"], ["isGuest", "synthetic-guest"]]);
  });

  test("an admin gets the counts; without a report it is null", async () => {
    member("admin-a");
    expect(await get()).toEqual(found(null));
    // 약속 C2의 칸만 옮긴다. 작업자만 쓰는 칸(mapVersion·unknownTeamNames)과 약속에 없는 칸(note)은 답에 없다.
    await writeReport({
      ...mappingReport(),
      note: "합성 메모",
      mapVersion: "2026-11-28.1/rules-1",
      unknownTeamNames: 2,
    });
    expect(await get()).toEqual(found(mappingReport()));
    expect(errors.calls).toEqual([]);
    // 칸 하나가 틀린 숫자는 통째로 버린다(readMappingReport): 500이 아니라 null이고 서버 기록이 한 줄 남는다.
    await writeReport({ ...mappingReport(), postingsFailed: -1 });
    expect(await get()).toEqual(found(null));
    expect(errors.calls).toEqual([
      ["LV mapping report ignored", { error: "ShapeMismatch" }],
    ]);
  });

  test("detail failures, remaining postings, the run and counts by cause come through as written (Review Focus 3)", async () => {
    member("admin-a");
    const r = mappingReport();
    const partial = {
      ...r,
      listComplete: false,
      postingsFailed: 5,
      postingsPending: 3,
      byCause: { ...r.byCause, api_error: 4 },
      run: { ...r.run, complete: false },
    };
    await writeReport(partial);
    expect((await get()).body).toEqual({ report: partial });
  });

  test("the LLM cap, the pending lines and their estimate come through as written (Review Focus 4)", async () => {
    member("admin-a");
    const r = mappingReport();
    const capped = {
      ...r,
      byStatus: { ...r.byStatus, undecided: 40 },
      byCause: { ...r.byCause, cap_reached: 33 },
      llm: {
        ...r.llm,
        usd: 10,
        capReached: true,
        pendingLines: 43,
        estimateUsd: 0.2,
      },
    };
    await writeReport(capped);
    expect((await get()).body).toEqual({ report: capped });
  });

  test("members and the shared demo account are refused before reading the report", async () => {
    await mkdir(reportFile(), { recursive: true }); // 권한 검사 전에 읽으면 EISDIR로 500
    const denied = {
      status: 403,
      cacheControl: "private, no-store",
      body: { error: "관리자만 접근할 수 있습니다." },
    };
    member("member-a");
    expect(await get()).toEqual(denied);
    expect(calls.splice(0)).toEqual([
      ["user"],
      ["isGuest", "member-a"],
      ["memberRole", "member-a"],
    ]);
    // 공유 데모 계정은 역할 데이터가 잘못됐더라도 관리자 진단을 받지 않는다.
    login.session.admins.push("demo-user");
    demo();
    expect(await get()).toEqual(denied);
    expect(errors.calls).toEqual([]);
  });

  test("a role lookup failure refuses the report and logs only the error name", async () => {
    await writeReport(mappingReport());
    member("admin-a");
    login.session.roleError = new TypeError("합성 비공개 진단");
    expect(await get()).toEqual({
      status: 500,
      cacheControl: "private, no-store",
      body: { error: "매핑 점검 숫자를 불러오지 못했어요." },
    });
    expect(errors.calls).toEqual([
      ["LV mapping report failed", { error: "TypeError" }],
    ]);
  });

  test("an unreadable report is 500 and the log has the error name only", async () => {
    member("admin-a");
    await mkdir(reportFile(), { recursive: true }); // 읽으면 던진다(EISDIR)
    expect(await get()).toEqual({
      status: 500,
      cacheControl: "private, no-store",
      body: { error: "매핑 점검 숫자를 불러오지 못했어요." },
    });
    // 오류 글(message)의 경로·오류 코드는 남기지 않는다.
    expect(errors.calls).toEqual([
      ["LV mapping report failed", { error: "Error" }],
    ]);
  });
});

// 웹 lineKey(lib/server/lv-mapping.ts)가 작업자 line_key·백엔드 fingerprint와 같은 키를 내는지 본다.
test.describe("line key", () => {
  let lineKey: typeof LvMapping.lineKey;

  test.beforeAll(async () => {
    ({ lineKey } = loadContractModule("@/lib/server/lv-mapping"));
  });

  // Task A2 `VECTORS`(= Task A9가 CONTRACT.md `## 공고 줄 기록 (lines/)`에 적는 표)와 같은 19행, 같은 차례다. 행을 더하거나 빼지 않는다.
  // 특수 글자는 `\u{…}`·`\xHH` 이스케이프로만 쓴다(날 글자 금지). 제어 글자도 `\x85`·`\x1f`·`\x01`로 쓴다.
  const K1 = "50a54246292e40ad9fca77c2d7748134717ce14f6f1003227c15260b2c8abbec"; // "Java 기반 백엔드 개발 경험"
  const K2 = "8e31ace2b569f18190366142dccff1840545faa2429612b6bd7e3ef9ee4684fd"; // "자바 개발 경험"
  const KD = "d8218eaac94dee969a01d960cdc353781257a1b7d5af9d992cf49f43bb6ecc35"; // "Java / Spring 경험"
  const KAB =
    "c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65"; // "a b"
  const KJ = "c1ba60ce13586503a21a05e9ef0bb959f1ba74a1d37bcfcbf5fc6bfb548f684d"; // "Java"
  const VECTORS: [string, string | null][] = [
    ["Java 기반 백엔드 개발 경험", K1],
    ["  Java\t기반 백엔드\n\n개발\u{3000}경험 ", K1],
    ["자바 개발 경험", K2],
    ["자바 개발 경험".normalize("NFD"), K2],
    [" Java\u{3000}/\t Spring\n경험 ", KD],
    ["Java / Spring 경험".normalize("NFD"), KD],
    ["a b", KAB],
    ["a\x85b", KAB],
    ["a\xa0b", KAB],
    ["a\u{2028}b", KAB],
    // U+001F는 White_Space가 아님
    [
      "a\x1fb",
      "f04cdced9736a69da6103f08a4daaf8c485dd481217d218a1b4993c8c3968e13",
    ],
    // 앞뒤 U+0000–U+0020은 지움
    ["\x01Java", KJ],
    ["Java", KJ],
    ["\xa0Java\u{2028}", KJ],
    // U+FEFF는 공백이 아님
    [
      "a\u{feff}b",
      "47a12dcb64e9ad8dc2c0819464d72388679ea0da7811edea2acedaf2f13deda7",
    ],
    // U+200B는 공백이 아님
    [
      "a\u{200b}b",
      "8df62aef5f92e4c30c0c938497f55f60078c361a476e7e0448485194ad79f884",
    ],
    [
      "\u{200b}React 경험",
      "58c557147857973b807b0aac302d55f6eb95fad17dd21d18dcf5317207e595d4",
    ],
    [
      "React 경험",
      "842ad8714f9b2f40e34a9830fe83eca54f6ff7d85fd202e0746f82489b6e0d89",
    ],
    [" \t\n", null],
  ];

  test("matches the worker and the backend fingerprint: NFC, Unicode White_Space runs, U+0000-U+0020 trimmed, sha256 hex", () => {
    for (const [text, want] of VECTORS)
      expect(lineKey(text), JSON.stringify(text)).toBe(want);
  });

  // 위 표 밖의 값(작업자 tests/test_backend_api.py의 KQ와 같은 글): 짝 없는 surrogate는 백엔드 getBytes(UTF_8)·작업자
  // backend_api._key처럼 하나마다 '?'로 바꿔 잰다(Node는 그대로 두면 U+FFFD로 잰다). 짝이 맞는 surrogate(그림 글자)는 그대로다.
  const KQ = "aaa190db434ea29502b543ef30c14bcf2806447008da3f03cc594460de2ce1b7"; // "합성 줄 ? 끝"
  test("a lone surrogate counts as '?' like the backend and the worker; a surrogate pair stays as it is", () => {
    const sha = (text: string) =>
      createHash("sha256").update(text, "utf8").digest("hex");
    expect(sha("합성 줄 ? 끝")).toBe(KQ);
    expect(lineKey("합성 줄 \u{d800} 끝")).toBe(KQ); // 짝 없는 앞쪽
    expect(lineKey("합성 줄 \u{dc00} 끝")).toBe(KQ); // 짝 없는 뒤쪽
    expect(lineKey(" 합성 줄 \u{d800} 끝\u{3000}")).toBe(KQ); // 앞뒤 공백을 지운 뒤에 바꾼다
    // 거꾸로 놓인 반쪽 둘은 '?' 둘이다(작업자 시험과 같은 글).
    expect(lineKey("합성 \u{dc00}\u{d800} 줄")).toBe(sha("합성 ?? 줄"));
    expect(lineKey("합성 \u{dc00}\u{d800} 줄")).toBe(
      "2be8761805016809a6b174a5dba46f18591b25822972aca3db0367cdf449c5ac",
    );
    // 짝이 맞는 surrogate는 한 글자라 바꾸지 않는다. 짝 없는 반쪽과 붙어 있어도 짝 쪽은 그대로다.
    expect(lineKey("합성 줄 \u{1f600}")).toBe(
      "581c2a6bf73294e89d57a709c5e02c4734d4eddebbeb4918f0b30ee57245defe",
    );
    expect(lineKey("합성 줄 \u{d800}\u{1f600}")).toBe(
      sha("합성 줄 ?\u{1f600}"),
    );
    expect(lineKey("\u{d800}")).toBe(sha("?")); // 짝 없는 반쪽만 있는 줄도 키가 있다
  });
});

// app/api/lv-stat/mapping/lines/route.ts의 GET(관리자 전용 매핑 줄 목록)을 직접 부른다. route의 store·notices만
// 시험용으로 바꾼다(fixtures/contract-hooks.ts fakeRouteSession, 관리자는 admin-a). 줄 기록·색인은 진짜로 읽고, 줄 글은
// 가짜 백엔드의 공고 상세(GET /api/postings/{id})에서 그때 받는다. 줄 글은 지어낸 글('합성 줄 …')이다.
test.describe("mapping lines api", () => {
  let GET: typeof MappingLinesRoute.GET;
  // 줄 글을 받는 시간 상한(lineTextTimes). 시험이 줄이면 afterEach가 처음 값으로 되돌린다.
  let times: typeof LvMapping.lineTextTimes;
  let defaultTimes: typeof LvMapping.lineTextTimes;
  let server: Server;
  let backend: string;
  let dataDir: string;
  // 가짜 백엔드가 받은 요청 경로(시험마다 비운다)
  let requests: string[] = [];
  let errors: ReturnType<typeof captureErrors>;
  // 이 describe가 바꾸는 환경 변수. 시험마다 처음 값으로 되돌린다.
  const envKeys = ["CAREER_DATA_DIR", "CAREER_LV_STAT", "BACKEND_URL"] as const;
  const savedEnv: Partial<Record<(typeof envKeys)[number], string>> = {};

  const login = fakeRouteSession("/app/api/lv-stat/mapping/lines/route.ts", {
    notices: true,
  });
  // calls: route가 부른 store·notices 함수와 인자(시험마다 비운다)
  const { calls, as, member, guest } = login;

  // 시험 글은 이미 정리된 글이라 sha256이 곧 lineKey다.
  const k = (t: string) => createHash("sha256").update(t).digest("hex");
  // 지어낸 키(fixtures key). sha256 키보다 앞에 온다.
  const k5 = key(5);
  const k6 = key(6);
  const href = (id: number) => `/jobs?job=be%3A${id}&view=posting`;
  const none = { status: "excluded", reason: "none" } as const;
  // 줄 글 text의 줄 기록(글은 기록에 없고 키만 있다)
  const record = (text: string, fields: Partial<LvLineRecord>) =>
    line(0, { lineKey: k(text), ...fields });

  // 공고 상세(Spring PostingDetailResponse 모양, 합성 글). units는 단위마다 [category, text] 목록이다.
  const detail = (postingId: number, units: [string, string][][]) =>
    JSON.stringify({
      postingId,
      analysis: {
        recruitUnits: units.map((items, unit) => ({
          name: `합성 단위 ${unit + 1}`,
          items: items.map(([category, text], seq) => ({
            itemId: postingId * 100 + unit * 10 + seq,
            category,
            seq: seq + 1,
            text,
            quote: "합성 인용",
            requirements: [],
          })),
        })),
      },
    });
  // 경로 → [상태, 본문]. hangs의 공고는 답하지 않고, 없는 경로는 404다.
  const answers: Record<string, [number, string]> = {
    "/api/postings/9301": [
      200,
      detail(9301, [
        [
          ["필수", "합성 줄 하나"],
          ["우대", "합성 줄 둘"],
          ["업무", "합성 업무 줄"],
        ],
      ]),
    ],
    // 두 단위: 셋의 글은 둘째 단위에만 있다.
    "/api/postings/9302": [
      200,
      detail(9302, [[["우대", "합성 줄 하나"]], [["필수", "합성 줄 셋"]]]),
    ],
    "/api/postings/9303": [500, "{}"],
    // 답하지 않는 공고(9304~9307)보다 번호가 뒤인 공고: 그 공고 다음에 받는 공고다.
    "/api/postings/9308": [200, detail(9308, [[["필수", "합성 줄 셋"]]])],
  };
  const hangs = new Set(
    [9304, 9305, 9306, 9307].map((id) => `/api/postings/${id}`),
  );

  const indexFile = () =>
    path.join(dataDir, "lv-stat", "lines", "postings.json");
  // 그 자리를 폴더로 바꾼다. 읽으면 던진다(EISDIR).
  async function breakAt(file: string) {
    await rm(file, { force: true });
    await mkdir(file, { recursive: true });
  }
  async function filesUnder(dir: string): Promise<string[]> {
    const entries = await readdir(dir, {
      recursive: true,
      withFileTypes: true,
    });
    return entries
      .filter((entry) => entry.isFile())
      .map((entry) => path.join(entry.parentPath, entry.name));
  }
  const get = async (query: string) =>
    answer(
      await GET(new Request(`http://local/api/lv-stat/mapping/lines?${query}`)),
    );
  const refused = (status: number, error: string) => ({
    status,
    cacheControl: "private, no-store",
    body: { error },
  });

  test.beforeAll(async () => {
    server = createServer((request, response) => {
      requests.push(request.url!);
      if (hangs.has(request.url!)) return; // 답하지 않음
      const [status, body] = answers[request.url!] ?? [404, "{}"];
      response
        .writeHead(status, { "Content-Type": "application/json" })
        .end(body);
    });
    await new Promise<void>((resolve) =>
      server.listen(0, "127.0.0.1", resolve),
    );
    backend = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    await login.install();
    ({ GET } = loadContractModule("@/app/api/lv-stat/mapping/lines/route"));
    ({ lineTextTimes: times } = loadContractModule("@/lib/server/lv-mapping"));
    defaultTimes = { ...times };
  });

  test.afterAll(async () => {
    await login.teardown();
    server.closeAllConnections();
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
  });

  test.beforeEach(async () => {
    for (const variable of envKeys) savedEnv[variable] = process.env[variable];
    dataDir = await mkdtemp(path.join(tmpdir(), "lv-stat-mapping-lines-"));
    process.env.CAREER_DATA_DIR = dataDir;
    // 스테이징 웹처럼 스위치를 켠다. 꺼진 경우(운영)는 따로 시험한다.
    process.env.CAREER_LV_STAT = "on";
    process.env.BACKEND_URL = backend;
    login.reset();
    login.session.admins = ["admin-a"];
    requests = [];
    errors = captureErrors();
    // 하나는 LLM이 '카테고리 변수에 해당하지 못함'으로, 둘은 못 정함, 셋은 규칙이 '해당하지 못함'으로 둔 줄이다.
    await writeLines(
      dataDir,
      {
        "9301": [k("합성 줄 하나"), k("합성 줄 둘")],
        "9302": [k("합성 줄 하나"), k("합성 줄 셋")],
      },
      [
        record("합성 줄 하나", { ...none, source: "llm" }),
        record("합성 줄 둘", { status: "undecided", cause: "llm_off" }),
        record("합성 줄 셋", none),
      ],
    );
  });

  test.afterEach(async () => {
    errors.restore();
    Object.assign(times, defaultTimes);
    for (const variable of envKeys) {
      const value = savedEnv[variable];
      if (value === undefined) delete process.env[variable];
      else process.env[variable] = value;
    }
    await rm(dataDir, { recursive: true, force: true });
  });

  test("an admin lists 카테고리 변수에 해당하지 못함 lines with posting links and the live text", async () => {
    member("admin-a");
    const listed = await get("status=excluded_none");
    expect([listed.status, listed.cacheControl]).toEqual([
      200,
      "private, no-store",
    ]);
    expect(listed.body).toEqual({
      status: "excluded_none",
      total: 2,
      offset: 0,
      items: [
        {
          lineKey: k("합성 줄 하나"),
          source: "llm",
          postingCount: 2,
          postings: [
            { jobId: "be:9301", href: href(9301) },
            { jobId: "be:9302", href: href(9302) },
          ],
          text: "합성 줄 하나",
        },
        {
          lineKey: k("합성 줄 셋"),
          source: "rule",
          postingCount: 1,
          postings: [{ jobId: "be:9302", href: href(9302) }],
          text: "합성 줄 셋",
        },
      ],
    });
    // 쪽의 줄마다 첫 공고를 공고마다 한 번, 차례로 받는다(첫 공고에서 찾으면 다음 공고는 받지 않는다).
    expect(requests).toEqual(["/api/postings/9301", "/api/postings/9302"]);
    expect(
      (await get("status=undecided")).body.items.map(
        (i: { text: string }) => i.text,
      ),
    ).toEqual(["합성 줄 둘"]);
    expect((await get("status=failed")).body).toEqual({
      status: "failed",
      total: 0,
      offset: 0,
      items: [],
    });
    // 글은 필수·우대 항목에서만 찾는다: 업무 항목과 키가 같아도 글은 null이다.
    await writeLines(dataDir, { "9301": [k("합성 업무 줄")] }, [
      record("합성 업무 줄", none),
    ]);
    expect((await get("status=excluded_none")).body.items).toEqual([
      {
        lineKey: k("합성 업무 줄"),
        source: "rule",
        postingCount: 1,
        postings: [{ jobId: "be:9301", href: href(9301) }],
        text: null,
      },
    ]);
    expect(errors.calls).toEqual([]);
  });

  test("line text is fetched each time and is never written to disk or logs", async () => {
    member("admin-a");
    await get("status=excluded_none");
    await get("status=excluded_none");
    expect(requests).toHaveLength(4);
    for (const file of await filesUnder(dataDir))
      expect(await readFile(file, "utf8"), file).not.toContain("합성 줄");
    expect(JSON.stringify(errors.calls)).not.toContain("합성");
  });

  test("a posting detail that fails or hangs leaves only that line's text null (Review Focus 3, web side)", async () => {
    await writeLines(
      dataDir,
      { "9303": [k5], "9304": [k6], "9301": [k("합성 줄 하나")] },
      [
        line(5, none),
        line(6, none),
        record("합성 줄 하나", { ...none, source: "llm" }),
      ],
    );
    member("admin-a");
    const items = (await get("status=excluded_none")).body.items as {
      lineKey: string;
      text: string | null;
    }[];
    expect(Object.fromEntries(items.map((i) => [i.lineKey, i.text]))).toEqual({
      [k5]: null,
      [k6]: null,
      [k("합성 줄 하나")]: "합성 줄 하나",
    });
    // 공고 번호와 오류만 남는다(차례는 쪽의 차례: k5, k6이 sha256 키보다 앞).
    expect(errors.calls).toEqual([
      [
        "LV posting detail failed",
        { postingId: "9303", error: "Error: 백엔드 응답 500" },
      ],
      [
        "LV posting detail failed",
        { postingId: "9304", error: "TimeoutError" },
      ],
    ]);
  });

  test("when a line's posting fails or lacks the line, the next linked posting is tried; each posting is fetched once and matched against every line of the page", async () => {
    // 9298은 없는 공고(404)다. 하나는 공고 3개(9298·9299·9302), 셋은 2개(9298·9302)라 하나가 먼저다.
    await writeLines(
      dataDir,
      {
        "9298": [k("합성 줄 셋"), k("합성 줄 하나")],
        "9299": [k("합성 줄 하나")],
        "9302": [k("합성 줄 하나"), k("합성 줄 셋")],
      },
      [
        record("합성 줄 하나", { ...none, source: "llm" }),
        record("합성 줄 셋", none),
      ],
    );
    member("admin-a");
    const texts = async () =>
      Object.fromEntries(
        (await get("status=excluded_none")).body.items.map(
          (i: { lineKey: string; text: string | null }) => [i.lineKey, i.text],
        ),
      );
    expect(await texts()).toEqual({
      [k("합성 줄 하나")]: "합성 줄 하나",
      [k("합성 줄 셋")]: "합성 줄 셋",
    });
    // 9298(하나의 첫 공고)이 404라 셋의 다음 공고 9302를 받고, 그 상세에서 하나도 찾는다. 9298은 셋의 첫 공고이기도 하지만
    // 다시 받지 않고, 하나의 둘째 공고 9299는 받을 필요가 없다.
    expect(requests).toEqual(["/api/postings/9298", "/api/postings/9302"]);
    expect(errors.calls).toEqual([
      [
        "LV posting detail failed",
        { postingId: "9298", error: "Error: 백엔드 응답 404" },
      ],
    ]);
    // 첫 공고의 상세를 받았는데 그 줄이 없으면(공고가 바뀜) 다음 공고를 받는다.
    requests = [];
    await writeLines(
      dataDir,
      { "9301": [k("합성 줄 셋")], "9302": [k("합성 줄 셋")] },
      [],
    );
    expect(await texts()).toEqual({ [k("합성 줄 셋")]: "합성 줄 셋" });
    expect(requests).toEqual(["/api/postings/9301", "/api/postings/9302"]);
    expect(errors.calls).toHaveLength(1);
  });

  test("a next posting is fetched within the per-fetch limit and the total budget; lines left with postings not yet fetched are counted as skipped", async () => {
    // 상세 한 번 200 ms에 9304(답하지 않음)가 끊긴 뒤 같은 줄의 다음 공고 9308을 받는다(공고 번호 순).
    Object.assign(times, { budgetMs: 3000, detailMs: 200 });
    await writeLines(
      dataDir,
      { "9304": [k("합성 줄 셋")], "9308": [k("합성 줄 셋")] },
      [record("합성 줄 셋", none)],
    );
    member("admin-a");
    expect(
      (await get("status=excluded_none")).body.items.map(
        (i: { text: string | null }) => i.text,
      ),
    ).toEqual(["합성 줄 셋"]);
    expect(requests).toEqual(["/api/postings/9304", "/api/postings/9308"]);
    expect(errors.calls).toEqual([
      [
        "LV posting detail failed",
        { postingId: "9304", error: "TimeoutError" },
      ],
    ]);
    // 줄의 공고를 다 받아도 글이 없으면 null이다(받지 못한 공고마다 기록, 남은 공고가 없으니 skipped는 없다).
    requests = [];
    errors.calls.splice(0);
    await writeLines(
      dataDir,
      {
        "9305": [k("합성 줄 셋")],
        "9306": [k("합성 줄 셋")],
        "9307": [k("합성 줄 셋")],
      },
      [],
    );
    expect(
      (await get("status=excluded_none")).body.items.map(
        (i: { text: string | null }) => i.text,
      ),
    ).toEqual([null]);
    expect(requests).toEqual([
      "/api/postings/9305",
      "/api/postings/9306",
      "/api/postings/9307",
    ]);
    expect(errors.calls.map((call) => call[0])).toEqual([
      "LV posting detail failed",
      "LV posting detail failed",
      "LV posting detail failed",
    ]);
    // 전체가 다 되면 더 받지 않는다: 받지 않은 공고가 남은 줄만 수로 센다(공고를 다 받은 줄은 세지 않는다).
    requests = [];
    errors.calls.splice(0);
    Object.assign(times, { budgetMs: 300, detailMs: 1000 });
    await writeLines(
      dataDir,
      {
        "9305": [k("합성 줄 셋")],
        "9306": [k("합성 줄 셋"), key(11)],
        "9307": [key(12)],
      },
      [line(11, none), line(12, none)],
    );
    const listed = await get("status=excluded_none");
    expect(
      listed.body.items.map((i: { lineKey: string; text: string | null }) => [
        i.lineKey,
        i.text,
      ]),
    ).toEqual([
      [k("합성 줄 셋"), null],
      [key(11), null],
      [key(12), null],
    ]);
    expect(requests).toEqual(["/api/postings/9305"]);
    expect(errors.calls).toEqual([
      [
        "LV posting detail failed",
        { postingId: "9305", error: "TimeoutError" },
      ],
      ["LV line text skipped", { count: 3 }],
    ]);
  });

  test("a backend that hangs past the total budget leaves the later lines' text null and logs only their count (Review Focus 3, web side)", async () => {
    // 「Claude 임시값」 한 요청 전체 25초·상세 한 번 5초를 600 ms·1000 ms로 줄인다(상세 한 번이 전체보다 길다).
    // 처음 값은 그대로인지 먼저 본다.
    expect(defaultTimes).toEqual({ detailMs: 5000, budgetMs: 25000 });
    Object.assign(times, { budgetMs: 600, detailMs: 1000 });
    // 공고 2개에 있는 하나가 맨 앞이고(첫 공고 9301은 바로 답함), 그 뒤가 답하지 않는 공고 9305·9306·9307의 줄이다.
    await writeLines(
      dataDir,
      {
        "9301": [k("합성 줄 하나")],
        "9302": [k("합성 줄 하나")],
        "9305": [key(11)],
        "9306": [key(12)],
        "9307": [key(13)],
      },
      [
        record("합성 줄 하나", none),
        line(11, none),
        line(12, none),
        line(13, none),
      ],
    );
    member("admin-a");
    const started = performance.now();
    const listed = await get("status=excluded_none");
    const elapsed = performance.now() - started;
    expect(listed.status).toBe(200);
    expect(
      listed.body.items.map((i: { lineKey: string; text: string | null }) => [
        i.lineKey,
        i.text,
      ]),
    ).toEqual([
      [k("합성 줄 하나"), "합성 줄 하나"],
      [key(11), null],
      [key(12), null],
      [key(13), null],
    ]);
    // 9305는 전체에서 남은 시간(1000 ms보다 짧음)에 끊기고, 전체를 다 쓴 뒤의 9306·9307은 받지 않는다.
    expect(requests).toEqual(["/api/postings/9301", "/api/postings/9305"]);
    expect(elapsed).toBeLessThan(950);
    // 받지 않은 줄은 수만 남는다(공고 번호·글 없음).
    expect(errors.calls).toEqual([
      [
        "LV posting detail failed",
        { postingId: "9305", error: "TimeoutError" },
      ],
      ["LV line text skipped", { count: 2 }],
    ]);
  });

  test("20 lines a page, most postings first then line key; no backend address means no text", async () => {
    delete process.env.BACKEND_URL;
    const keys = Array.from({ length: 21 }, (_, i) => key(100 + i));
    await writeLines(
      dataDir,
      { "9310": keys },
      keys.map((_, i) => line(100 + i, none)),
    );
    member("admin-a");
    const first = (await get("status=excluded_none")).body;
    expect([
      first.total,
      first.items.length,
      first.items[0].lineKey,
      first.items[0].text,
    ]).toEqual([21, 20, key(100), null]);
    expect(
      (await get("status=excluded_none&offset=20")).body.items.map(
        (i: { lineKey: string }) => i.lineKey,
      ),
    ).toEqual([key(120)]);
    expect((await get("status=excluded_none&offset=40")).body).toMatchObject({
      total: 21,
      offset: 40,
      items: [],
    });
    // key(120)이 공고 5개에 있으면 키가 가장 뒤여도 맨 앞이고, 링크는 3개까지다(공고 수는 다 센다).
    // 백엔드 공고 번호가 아닌 색인 칸(작업자는 쓰지 않는다)은 세지 않는다.
    await writeLines(
      dataDir,
      {
        "9310": keys,
        "9311": [key(120)],
        "9312": [key(120)],
        "9313": [key(120)],
        "9314": [key(120)],
        "0931": [key(120)],
        x931: [key(120)],
      },
      [],
    );
    expect((await get("status=excluded_none")).body.items[0]).toEqual({
      lineKey: key(120),
      source: "rule",
      postingCount: 5,
      postings: [9310, 9311, 9312].map((id) => ({
        jobId: `be:${id}`,
        href: href(id),
      })),
      text: null,
    });
    expect(requests).toEqual([]);
  });

  test("only an ADMIN gets the list; the switch off is 404 before the session", async () => {
    // 읽으면 던지는 색인 자리(관리자면 500: 아래 시험). 꺼짐·401·403은 그 자리를 읽지 않는다.
    await breakAt(indexFile());
    process.env.CAREER_LV_STAT = "off";
    member("admin-a");
    expect(await get("status=excluded_none")).toEqual(
      refused(404, "GitHub 분석을 쓸 수 없어요."),
    );
    expect(calls).toEqual([]);
    process.env.CAREER_LV_STAT = "on";
    as(null);
    expect(await get("status=excluded_none")).toEqual(
      refused(401, "로그인이 필요합니다."),
    );
    expect(calls.splice(0)).toEqual([["user"]]);
    guest("synthetic-guest");
    expect(await get("status=excluded_none")).toEqual(
      refused(401, "로그인이 필요합니다."),
    );
    expect(calls.splice(0)).toEqual([["user"], ["isGuest", "synthetic-guest"]]);
    member("member-a");
    expect(await get("status=excluded_none")).toEqual(
      refused(403, "관리자만 접근할 수 있습니다."),
    );
    expect(calls.splice(0)).toEqual([
      ["user"],
      ["isGuest", "member-a"],
      ["memberRole", "member-a"],
    ]);
    // 역할을 조회 조건보다 먼저 본다.
    expect((await get("status=mapped")).status).toBe(403);
    expect(requests).toEqual([]);
    expect(errors.calls).toEqual([]);
  });

  test("a bad status or offset is 400", async () => {
    member("admin-a");
    for (const q of [
      "",
      "status=mapped",
      "status=excluded_qsh",
      "status=failed&offset=-1",
      "status=failed&offset=1.5",
      "status=failed&offset=x",
      "status=failed&offset=100001",
    ])
      expect(await get(q), q).toEqual(
        refused(400, "조회 조건을 확인해 주세요."),
      );
    // 끝값은 받는다.
    expect((await get("status=failed&offset=100000")).body).toEqual({
      status: "failed",
      total: 0,
      offset: 100000,
      items: [],
    });
  });

  test("an unreadable line store is 500 and the log has the error name only", async () => {
    member("admin-a");
    const failed = refused(500, "매핑 줄 목록을 불러오지 못했어요.");
    // 줄 기록 자리가 폴더
    await breakAt(
      path.join(dataDir, "lv-stat", "lines", `${k("합성 줄 셋")}.json`),
    );
    expect(await get("status=excluded_none")).toEqual(failed);
    // 색인 자리가 폴더
    await breakAt(indexFile());
    expect(await get("status=excluded_none")).toEqual(failed);
    // 오류 글(message)의 경로·오류 코드는 남기지 않는다.
    expect(errors.calls).toEqual([
      ["LV mapping lines failed", { error: "Error" }],
      ["LV mapping lines failed", { error: "Error" }],
    ]);
    expect(requests).toEqual([]);
  });
});

// 관리자 매핑 화면(/admin?tab=lv-mapping)의 숫자 줄과 이름표. 화면 분기는 RDS 관리자 확인 뒤라 여기서는 순수 함수만 본다.
test.describe("mapping view", () => {
  let mappingSummaryLines: typeof MappingView.mappingSummaryLines;
  let lineStatusLabels: typeof MappingView.lineStatusLabels;

  // 순수 모듈이지만 위 describe처럼 beforeAll에서 읽는다(모듈이 없으면 이 describe만 실패한다).
  test.beforeAll(async () => {
    ({ mappingSummaryLines, lineStatusLabels } = loadContractModule(
      "@/lib/lv-stat/mapping-view",
    ));
  });

  test("summary lines leave excluded lines out of the mapping rate", () => {
    expect(mappingSummaryLines(mappingReport())).toEqual([
      "공고 12개 · 줄 100개",
      "매핑 60줄 (85.7%) · 뺀 줄 30줄은 매핑률 분모에서 뺌",
      "뺀 줄: 코드 품질·보안·임베디드 10 · 카테고리 변수에 해당하지 못함 20",
      "못 정한 줄 7 · 실패한 줄 3",
      "이유별 줄: LLM 꺼짐 7 · 호출 실패 2 · 답 모양이 틀림 1",
      "출처: 팀 자료 30 · 규칙 20 · LLM 10",
      "카테고리별 줄: 프로그래밍 언어 활용 12 · 운영 배포 9 · 백엔드 개발 30 · 데이터 엔지니어 4 · 데이터베이스 15 · 프론트엔드 앱 3 · AI 기술 6",
      "자주 나온 이름: Java 14 · Spring 11",
      "마지막 실행: 목록 13개(다 받음) · 상세 실패 0개 · 남은 공고 0개 · 다 끝남",
      "LLM 4번(Sonnet 3 · Haiku 1) · $0.0426 / $10",
      "LLM을 기다리는 줄 10 · 예상 $0.0310",
    ]);
  });

  test("the LLM cap shows, and no countable lines gives a dash (Review Focus 4, web side)", () => {
    const r = mappingReport();
    expect(
      mappingSummaryLines({
        ...r,
        llm: { ...r.llm, usd: 10, capReached: true },
      })[9],
    ).toBe("LLM 4번(Sonnet 3 · Haiku 1) · $10.0000 / $10 · 상한에 닿아 멈춤");
    expect(
      mappingSummaryLines({
        ...r,
        lines: 30,
        byStatus: {
          mapped: 0,
          excluded_qsh: 10,
          excluded_none: 20,
          undecided: 0,
          failed: 0,
        },
      })[1],
    ).toBe("매핑 0줄 (—) · 뺀 줄 30줄은 매핑률 분모에서 뺌");
  });

  test("an incomplete run, zero causes and an unknown cause key show as written (Review Focus 3, web side)", () => {
    const r = mappingReport(),
      zero = Object.fromEntries(Object.keys(r.byCause).map((c) => [c, 0]));
    const partial = mappingSummaryLines({
      ...r,
      listComplete: false,
      postingsFailed: 5,
      postingsPending: 3,
      run: { ...r.run, complete: false },
      byCause: { ...zero, new_cause: 2 },
    });
    expect(partial[8]).toBe(
      "마지막 실행: 목록 13개(일부만 받음) · 상세 실패 5개 · 남은 공고 3개 · 다 끝나지 않음",
    );
    // 끝까지 돌았지만 상세 실패가 있으면 run.complete가 거짓이다(Task A9). 끝 글은 run.complete만 본다.
    expect(
      mappingSummaryLines({
        ...r,
        postingsFailed: 2,
        run: { ...r.run, complete: false },
      })[8],
    ).toBe(
      "마지막 실행: 목록 13개(다 받음) · 상세 실패 2개 · 남은 공고 0개 · 다 끝나지 않음",
    );
    expect(partial[4]).toBe("이유별 줄: new_cause 2");
    expect(mappingSummaryLines({ ...r, byCause: zero })[4]).toBe(
      "이유별 줄: 없음",
    );
  });

  test("status labels", () =>
    expect(lineStatusLabels).toEqual({
      excluded_none: "카테고리 변수에 해당하지 못함",
      undecided: "못 정한 줄",
      failed: "실패한 줄",
    }));
});

test("공고별 설명은 이름·예시 종류·분야 우선순위와 동점, 다중 축 점수, 중복과 반올림을 실제 레이더와 공유한다", async () => {
  const { postingEvidenceCategories } = loadContractModule(
    "@/lib/server/lv-posting-evidence",
  );
  const { lineRow, postingAxes } = loadContractModule("@/lib/lv-stat/lines");
  const p = v2Profile();
  const same = line(1, {
    categories: ["B", "L", "F"],
    names: [
      name("Spring", "backend_framework", "B", "example"),
      name("Java", "language", "B"),
      name("Python", "language", "L"),
    ],
    branches: [{ category: "B", branch: "batch" }],
  });
  const records = [
    same,
    same,
    ...["async", "batch", "external", "realtime"].map((branch, i) =>
      line(i + 2, {
        categories: ["B"],
        branches: [{ category: "B", branch }],
        kinds: [{ category: "B", kind: "backend_framework" }],
      }),
    ),
  ];
  p.categories.B.byBranch.external = sub(1.3);
  p.categories.B.byBranch.realtime = sub(null);
  // 2.4, 1.2, 0, 1.3 → (48+24+0+26)/4 = 24.5 → 25.
  const categories = postingEvidenceCategories(records, p, []);
  const axes = postingAxes(records, p).axes;
  expect(categories.map((c) => [c.code, c.score, c.lines])).toEqual([
    ["L", 70, 1],
    ["B", 25, 4],
  ]);
  for (const c of categories) {
    expect(axes[c.code]).toMatchObject({ score: c.score, lines: c.lines });
    for (const item of c.items) {
      const row = lineRow(
        records.find((r) => r.lineKey === item.id)!,
        p,
      )!;
      expect([item.score, item.lineScore]).toEqual([
        row.categoryValues![c.code],
        row.score,
      ]);
    }
  }
  const [names, branch] = categories[1].items;
  expect(names).toMatchObject({
    rule: "name",
    level: 2.4,
    score: 48,
    lineScore: 59,
  });
  expect(names.ruleLabel).toContain("예시");
  expect(names.inputs.map((x) => [x.lv, x.selected]).sort()).toEqual([
    [2.2, false],
    [2.4, true],
    [2.4, true],
  ]);
  expect(names.inputs.map((x) => x.label).join(" ")).toMatch(
    /Spring.*백엔드 프레임워크|백엔드 프레임워크.*Spring/,
  );
  expect(branch).toMatchObject({ rule: "branch", level: 1.2 });
  expect(branch.inputs).toHaveLength(1);
});

test("설명은 모름·없는 항목·1판·AI 규칙의 0과 하위 최고를 점수 그대로 보존하고 비공개 이름은 가린다", async () => {
  const { postingEvidenceCategories } = loadContractModule(
    "@/lib/server/lv-posting-evidence",
  );
  const p = v2Profile();
  const marker = "synthetic-private-path";
  p.categories.B.byTech[marker] = sub(3.76);
  p.categories.F.byTech.React = sub(4);
  const records = [
    line(1, { categories: ["B", "F"] }), // F.lv=null → 하위 값이 있어도 제외한다.
    line(2, {
      categories: ["F"],
      names: [name("React", "frontend_framework", "F")],
    }),
    line(3, {
      categories: ["B"],
      names: [
        name("Redis", "nosql", "B"),
        name("Express", "backend_framework", "B"),
      ],
    }),
    line(4, {
      categories: ["B"],
      names: [name(marker, "backend_framework", "B")],
    }),
    line(5, { categories: ["B"], kinds: [{ kind: "missing", category: "B" }] }),
    line(6, { categories: ["D"], kinds: [{ kind: "nosql", category: "D" }] }),
    line(7, { categories: ["L"], names: [name("Go", "language", "L")] }),
    line(8, {
      categories: ["A"],
      aiTool: true,
      names: [name("Cursor", "ai_tool", "A")],
      branches: [{ branch: "llm", category: "A" }],
    }),
    line(9, {
      categories: ["A"],
      names: [name("LangChain", "llm_framework", "A", "example")],
    }),
    line(10, {
      categories: ["F"],
      names: [name("Vue", "frontend_framework", "F")],
    }),
    line(11, {
      categories: ["F"],
      names: [name("Angular", "frontend_framework", "F")],
    }),
  ];
  const cats = postingEvidenceCategories(records, p, []);
  const items = cats.flatMap((c) => c.items);
  const by = (n: number) => items.find((i) => i.id === key(n))!;
  expect(items.map((i) => i.id)).not.toContain(key(5));
  expect(items.map((i) => i.id)).not.toContain(key(11));
  expect(by(1)).toMatchObject({ rule: "highest", level: 3.76, score: 76 });
  expect(by(1).inputs.filter((i) => i.selected)).toEqual([
    { label: expect.any(String), lv: 3.76, selected: true },
  ]);
  expect(by(3).inputs).toEqual([
    { label: expect.stringContaining("Express"), lv: 0, selected: true },
  ]);
  expect(by(4)).toMatchObject({ rule: "name", level: 3.76 });
  expect(by(6)).toMatchObject({ rule: "kind", level: 0 });
  expect(by(7)).toMatchObject({ rule: "name", level: 0 });
  expect(by(8)).toMatchObject({
    rule: "ai_tool",
    level: 0.5,
    ruleLabel: expect.stringContaining("흔적"),
  });
  expect(by(9).inputs).toHaveLength(1); // 예시 종류 칸 없음(W4).
  expect(by(10)).toMatchObject({ level: 0 });
  expect(cats.find((c) => c.code === "F")!.items.map((i) => i.id)).toEqual([
    key(2),
    key(10),
  ]);
  expect(JSON.stringify(cats)).not.toContain(marker);
  delete p.categories.F.byTech.React;
  p.categories.D.byKind.nosql = sub(null);
  p.categories.L.lv = null;
  expect(
    postingEvidenceCategories([records[1], records[5], records[6]], p, []),
  ).toEqual([]);
  for (const [trace, prStage, expected] of [
    [true, 3, 3],
    [null, 2, 2],
    [false, 0, 0],
    [null, 0, null],
  ] as const) {
    p.aiTool = { trace, prStage };
    const a = postingEvidenceCategories([records[7]], p, []);
    if (expected === null) expect(a).toEqual([]);
    else
      expect(a[0].items[0]).toMatchObject({
        rule: "ai_tool",
        level: expected,
        inputs: expect.arrayContaining([
          { lv: expected, selected: true, label: expect.any(String) },
        ]),
      });
  }
  const old = v1Profile();
  old.categories.L.lv = 1;
  expect(
    postingEvidenceCategories(
      [...records, line(12, { categories: ["L"] })],
      old,
      [],
    ).map((c) => [c.code, c.items.map((i) => [i.id, i.rule, i.level])]),
  ).toEqual([
    ["L", [[key(12), "highest", 3.5]]],
    ["B", [[key(1), "highest", 2]]],
  ]);
});
