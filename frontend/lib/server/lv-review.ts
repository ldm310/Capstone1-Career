import "server-only";
import { constants } from "node:fs";
import { createHash, randomUUID } from "node:crypto";
import {
  link,
  lstat,
  mkdir,
  open,
  readdir,
  readFile,
  unlink,
} from "node:fs/promises";
import path from "node:path";
import { z } from "zod";
import { programmingLanguageCategoryName } from "@/lib/skill-categories";
import { sensitiveReviewPart as sensitive } from "../lv-review-sensitive";
import { demoAccount } from "@/lib/server/demo-account";
import {
  refuse,
  reply,
  signIn,
  switchedOff,
  unexpected,
} from "@/lib/server/lv-route";
import {
  isMissing,
  isRemovedAnalysisProfile,
  isRecord,
  lvDataDir,
  lvStatEnabled,
  profileKey,
} from "@/lib/server/lv-stat";
import { memberRole, profileNamespace } from "@/lib/server/notices";
import { isGuest, originCheck, user } from "@/lib/server/store";

import type {
  ReviewCatalog,
  ReviewChoice,
  ReviewHistoryEvent,
  ReviewItem,
  ReviewItemDetail,
  ReviewMember,
  ReviewOption,
  ReviewReason,
  ReviewReceipt,
  ReviewReceiptCode,
  ReviewSemanticField,
  ReviewState,
} from "@/types/lv-review";

type Row = Record<string, unknown>;
const uuid = z
  .string()
  .regex(
    /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/,
  );
const handle = z.string().regex(/^[0-9a-f]{32}$/);
const key = z.string().regex(/^[a-zA-Z0-9][a-zA-Z0-9_.:@-]{0,127}$/);
const revision = z.number().int().nonnegative();
const offset = z
  .string()
  .regex(/^(0|[1-9]\d*)$/)
  .transform(Number)
  .pipe(revision)
  .optional();
const common = { memberId: handle, jobId: uuid };
const baseCommand = { ...common, requestId: uuid };
const commandSchema = z.discriminatedUnion("action", [
  z.strictObject({ ...baseCommand, action: z.literal("reanalyse") }),
  z.strictObject({
    ...baseCommand,
    action: z.literal("revoke"),
    decisionId: key,
    expectedRuleRevision: revision,
  }),
  z.strictObject({
    ...baseCommand,
    action: z.literal("link"),
    itemId: key,
    expectedItemRevision: revision,
    expectedRuleRevision: revision,
    catalogRevision: key,
    variableId: key,
    optionId: key,
    verdict: z.enum(["accept", "fail", "exempt", "needs_evidence"]),
    selectedFactIds: z
      .array(key)
      .max(128)
      .refine((ids) => new Set(ids).size === ids.length),
    semantic: z.record(z.string(), z.unknown()),
  }),
]);
type Command = z.infer<typeof commandSchema>;
type LinkCommand = Extract<Command, { action: "link" }>;
type Operation = "members" | "items" | "variables" | "decisions" | "submit";
const messages = {
  400: "요청 형식을 확인해 주세요.",
  404: "요청한 자료를 찾을 수 없어요.",
  409: "다른 변경이 반영됐어요. 다시 불러와 주세요.",
  422: "선택한 근거와 판정 기준을 확인해 주세요.",
  503: "보정 자료를 사용할 수 없어요. 잠시 뒤 다시 시도해 주세요.",
};
class ReviewError extends Error {
  constructor(readonly status: keyof typeof messages) {
    super(messages[status]);
  }
}
function demand(
  condition: unknown,
  status: keyof typeof messages,
): asserts condition {
  if (!condition) throw new ReviewError(status);
}
function parse<T>(schema: z.ZodType<T>, raw: unknown): T {
  const result = schema.safeParse(raw);
  demand(result.success, 400);
  return result.data;
}
const categories = ["L", "O", "B", "E", "D", "F", "A"] as const;
type Category = (typeof categories)[number];
const isCategory = (x: unknown): x is Category =>
  categories.some((c) => c === x);
const idOk = (x: unknown): x is string => key.safeParse(x).success;
const uuidOk = (x: unknown): x is string => uuid.safeParse(x).success;
const count = (x: unknown): x is number =>
  typeof x === "number" && Number.isSafeInteger(x) && x >= 0;
const timestamp = (x: unknown): x is string =>
  typeof x === "string" &&
  /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(x) &&
  Number.isFinite(Date.parse(x));
const rows = (x: unknown): Row[] =>
  Array.isArray(x) ? x.filter(isRecord) : [];
const hash = (s: string) => createHash("sha256").update(s).digest("hex");
function canonical(value: unknown): string {
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  if (isRecord(value))
    return (
      "{" +
      Object.keys(value)
        .sort()
        .map((k) => JSON.stringify(k) + ":" + canonical(value[k]))
        .join(",") +
      "}"
    );
  return JSON.stringify(value);
}

function query(request: Request) {
  const entries = new URL(request.url).searchParams;
  const params = Object.fromEntries(entries);
  demand(Object.keys(params).length === Array.from(entries).length, 400);
  return params;
}

async function directory(parts: string[], create = false) {
  let dir = lvDataDir();
  for (const part of ["", ...parts]) {
    dir = path.join(dir, part);
    if (create) {
      try {
        await mkdir(dir, { mode: 0o700 });
      } catch (e) {
        if ((e as NodeJS.ErrnoException).code !== "EEXIST") throw e;
      }
    }
    try {
      if (!(await lstat(dir)).isDirectory()) return null;
    } catch (e) {
      if (isMissing(e)) return null;
      throw e;
    }
  }
  return dir;
}
async function files(parts: string[]) {
  const dir = await directory(parts);
  return dir ? readdir(dir) : [];
}
// 운영 파일의 링크·장치·임시 파일을 따라가지 않는다. 불완전한 원장과 빈 원장은 구별한다.
async function record(
  parts: string[],
  filename: string,
  strict = false,
): Promise<Row | null> {
  const dir = await directory(parts);
  if (!dir) return null;
  const filenamePath = path.join(dir, filename);
  let file;
  try {
    if (!(await lstat(filenamePath)).isFile()) {
      demand(!strict, 503);
      return null;
    }
    file = await open(
      filenamePath,
      constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK,
    );
    if (!(await file.stat()).isFile()) {
      demand(!strict, 503);
      return null;
    }
    const value: unknown = JSON.parse(await file.readFile("utf8"));
    if (isRecord(value)) return value;
    demand(!strict, 503);
    return null;
  } catch (e) {
    if (isMissing(e)) return null;
    if (
      e instanceof SyntaxError ||
      (e as NodeJS.ErrnoException).code === "ELOOP"
    ) {
      demand(!strict, 503);
      return null;
    }
    throw e;
  } finally {
    await file?.close();
  }
}
type Job = {
  id: string;
  subjectId: string;
  login: string;
  status: string;
  createdAt: string;
  profileKey: unknown;
};
type Member = {
  memberId: string;
  jobId: string;
  profileSchema: "lv-stat-profile/1" | "lv-stat-profile/2";
  analyzedAt: string;
  ruleRevision: number | null;
  phase2Done: boolean;
  latest: Job;
  login: string;
  publishedJobs: Set<string>;
  summary: { category: Category; unknown: number }[];
};
async function membersIn(namespace: string): Promise<Member[]> {
  const jobs = new Map<string, Job[]>();
  for (const name of await files(["jobs"])) {
    if (!name.endsWith(".json") || !uuidOk(name.slice(0, -5))) continue;
    const j = await record(["jobs"], name);
    if (
      !j ||
      j.id !== name.slice(0, -5) ||
      j.namespace !== namespace ||
      typeof j.subjectId !== "string" ||
      !j.subjectId ||
      typeof j.login !== "string" ||
      !timestamp(j.createdAt) ||
      typeof j.status !== "string" ||
      !["queued", "running", "done", "failed"].includes(j.status)
    )
      continue;
    const owner = profileKey(namespace, j.subjectId);
    const group = jobs.get(owner) ?? [];
    group.push({
      id: name.slice(0, -5),
      subjectId: j.subjectId,
      login: j.login,
      status: j.status,
      createdAt: j.createdAt,
      profileKey: j.profileKey,
    });
    jobs.set(owner, group);
  }
  const list: Member[] = [];
  for (const [memberId, group] of jobs) {
    const p = await record(["profiles"], memberId + ".json");
    if (
      !p ||
      (p.schema !== "lv-stat-profile/1" && p.schema !== "lv-stat-profile/2") ||
      p.namespace !== namespace ||
      !timestamp(p.analyzedAt) ||
      !isRecord(p.categories) ||
      typeof p.login !== "string" ||
      !uuidOk(p.jobId)
    )
      continue;
    const published = group.find(
      (j) =>
        j.id === p.jobId &&
        j.status === "done" &&
        j.profileKey === memberId &&
        j.subjectId === p.subjectId &&
        j.login.toLowerCase() === (p.login as string).toLowerCase(),
    );
    if (!published || await isRemovedAnalysisProfile(namespace, published.subjectId, published.id))
      continue;
    const summary: Member["summary"] = [];
    for (const category of categories) {
      const value = p.categories[category];
      if (isRecord(value) && count(value.unknown))
        summary.push({ category, unknown: value.unknown });
    }
    if (summary.length !== categories.length) continue;
    group.sort(
      (a, b) =>
        Date.parse(b.createdAt) - Date.parse(a.createdAt) ||
        b.id.localeCompare(a.id),
    );
    list.push({
      memberId,
      jobId: p.jobId,
      profileSchema: p.schema,
      analyzedAt: p.analyzedAt,
      ruleRevision: count(p.ruleRevision) ? p.ruleRevision : null,
      phase2Done: p.phase2 === "done",
      login: p.login,
      latest: group[0],
      publishedJobs: new Set(
        group
          .filter((j) => j.status === "done" && j.profileKey === memberId)
          .map((j) => j.id),
      ),
      summary,
    });
  }
  return list.sort(
    (a, b) =>
      Date.parse(b.analyzedAt) - Date.parse(a.analyzedAt) ||
      a.memberId.localeCompare(b.memberId),
  );
}
const nsParts = (ns: string) => ["review", hash(ns)];
function page<T>(items: T[], start = 0) {
  return {
    offset: start,
    pageSize: 20,
    total: items.length,
    values: items.slice(start, start + 20),
  };
}
function matchesPublishedProfile(ob: Row, member: Member) {
  return (
    member.ruleRevision !== null &&
    ob.ruleRevision === member.ruleRevision &&
    ob.analyzedAt === member.analyzedAt
  );
}
function publishedApplications(ob: Row, member: Member) {
  // 현재 분석은 작업자가 관측 다음에 쓰는 프로필까지 완료해야 실제 적용을 표시한다.
  return ob.phase2 === "done" &&
    (ob.jobId !== member.jobId || member.phase2Done)
    ? rows(ob.applications)
    : [];
}
type Observation = Row & { modelEvents: Map<string, ReviewHistoryEvent> };
const modelApplication = z.strictObject({
  itemId: key,
  decisionId: z.string().regex(/^llm-[a-f0-9]{64}$/),
  revision: z.literal(1),
  source: z.literal("llm"),
  effect: z.enum(["applied", "needsEvidence"]),
  variableId: key,
  optionId: key,
});
// 같은 ID에 서로 다른 근거가 묶이면 어느 쪽도 발행하지 않는다.
function uniqueRows(value: unknown, field: string) {
  const index = new Map<string, Row | null>();
  for (const row of rows(value)) {
    const id = row[field];
    if (idOk(id)) index.set(id, index.has(id) ? null : row);
  }
  return index;
}
async function publishedModelEvents(ns: string, member: Member, ob: Row) {
  const events = new Map<string, ReviewHistoryEvent>();
  if (
    member.profileSchema !== "lv-stat-profile/2" ||
    ob.phase2 !== "done" ||
    !member.phase2Done ||
    !Array.isArray(ob.modelApplications) ||
    !ob.modelApplications.length
  )
    return events;
  const cat = await catalog(ns);
  if (cat.catalogRevision !== ob.catalogRevision) return events;
  const items = uniqueRows(ob.items, "itemId");
  const decisions = uniqueRows(ob.modelApplications, "decisionId");
  for (const raw of uniqueRows(ob.modelApplications, "itemId").values()) {
    const parsed = modelApplication.safeParse(raw);
    if (!parsed.success) continue;
    const app = parsed.data;
    if (decisions.get(app.decisionId) !== raw) continue;
    const item = items.get(app.itemId);
    if (
      !item ||
      !isCategory(item.category) ||
      !count(item.itemRevision) ||
      item.reason !== "s5_pending" ||
      (item.scope !== "common" && item.scope !== "individual") ||
      (item.memberId !== undefined && item.memberId !== member.memberId) ||
      (item.jobId !== undefined && item.jobId !== member.jobId) ||
      (item.hasRemainingCandidates !== undefined &&
        typeof item.hasRemainingCandidates !== "boolean") ||
      item.observedVariable !== app.variableId ||
      item.optionId !== app.optionId ||
      !optionFor(cat, item)
    )
      continue;
    events.set(app.itemId, {
      action: "apply",
      decisionId: app.decisionId,
      revision: app.revision,
      at: member.analyzedAt,
      jobId: member.jobId,
      itemId: app.itemId,
      category: item.category,
      variableId: app.variableId,
      source: app.source,
      state: app.effect,
      canRevoke: false,
    });
  }
  return events;
}
async function observation(
  ns: string,
  member: Member,
): Promise<Observation | null> {
  const obj = await record(
    [...nsParts(ns), "members", member.memberId],
    member.jobId + ".json",
  );
  return obj?.schema === "lv-review-observation/1" &&
    obj.memberId === member.memberId &&
    obj.jobId === member.jobId &&
    idOk(obj.catalogRevision) &&
    matchesPublishedProfile(obj, member) &&
    Array.isArray(obj.items)
    ? {
        ...obj,
        applications: publishedApplications(obj, member),
        modelEvents: await publishedModelEvents(ns, member, obj),
      }
    : null;
}
async function ledger(ns: string) {
  const data = await record(nsParts(ns), "ledger.json", true);
  if (!data)
    return { revision: 0, decisions: [] as Row[], receipts: [] as Row[] };
  demand(
    data.schema === "lv-review-ledger/1" &&
      count(data.revision) &&
      Array.isArray(data.decisions) &&
      isRecord(data.receipts),
    503,
  );
  const receipts = Object.entries(data.receipts).map(([id, r]) => {
    demand(
      uuidOk(id) &&
        isRecord(r) &&
        r.requestId === id &&
        typeof r.commandDigest === "string" &&
        /^[0-9a-f]{64}$/.test(r.commandDigest),
      503,
    );
    return r;
  });
  return { revision: data.revision, decisions: rows(data.decisions), receipts };
}
type Ledger = Awaited<ReturnType<typeof ledger>>;
function received(command: Pick<Command, "requestId" | "jobId" | "memberId">) {
  return {
    memberId: command.memberId,
    jobId: command.jobId,
    requestId: command.requestId,
    state: "received",
    code: null,
    decisionId: null,
    revision: null,
    targetJobId: null,
    observedJobId: null,
  };
}
async function pending(ns: string, requestId: string) {
  const recordData = await record(
    [...nsParts(ns), "requests"],
    requestId + ".json",
    true,
  );
  if (!recordData) return null;
  const cmd = commandSchema.safeParse(recordData.command);
  demand(
    recordData.schema === "lv-review-request/1" &&
      recordData.requestId === requestId &&
      recordData.namespaceKey === hash(ns) &&
      typeof recordData.actor === "string" &&
      cmd.success &&
      cmd.data.requestId === requestId,
    503,
  );
  return { actor: recordData.actor, command: cmd.data };
}
async function writeRequest(ns: string, actor: string, command: Command) {
  let temporary: string | undefined;
  let file;
  try {
    const dir = await directory([...nsParts(ns), "requests"], true);
    demand(dir, 503);
    temporary = path.join(dir, "." + randomUUID() + ".tmp");
    file = await open(temporary, "wx", 0o600);
    await file.writeFile(
      JSON.stringify({
        schema: "lv-review-request/1",
        namespaceKey: hash(ns),
        actor,
        requestId: command.requestId,
        submittedAt: new Date().toISOString(),
        command,
      }),
    );
    await file.sync();
    await file.close();
    file = undefined;
    await link(temporary, path.join(dir, command.requestId + ".json"));
    const folder = await open(dir, constants.O_RDONLY);
    try {
      await folder.sync();
    } finally {
      await folder.close();
    }
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === "EEXIST") return;
    throw new ReviewError(503);
  } finally {
    await file?.close();
    if (temporary)
      await unlink(temporary).catch((e) => {
        if (!isMissing(e)) throw new ReviewError(503);
      });
  }
}

const reasonTitles: Record<ReviewReason, string> = {
  s5_pending: "판정할 근거",
  source_missing: "출처 자료가 필요해요",
  authorship_unverified: "작성자 확인이 필요해요",
  unsupported_meter: "측정할 수 없는 항목",
  candidate_omitted: "수집에서 빠진 항목",
  extract_failed: "추출이 끝나지 않은 항목",
  finalize_failed: "계산이 끝나지 않은 항목",
  phase2_cut: "기술별 분석 시간이 끝난 항목",
  context_incomplete: "관련 자료가 부족한 항목",
  evidence_changed: "근거가 바뀐 항목",
  legacy_profile: "상세 근거 재수집이 필요한 항목",
  unsupported_template: "지원되지 않는 판정 기준",
  sensitive_source: "공개할 수 없는 출처",
};
const receiptStates: ReviewState[] = [
  "received",
  "saved",
  "queued",
  "applied",
  "needsEvidence",
  "needsReanalysis",
  "conflict",
  "failed",
];
const receiptCodes: ReviewReceiptCode[] = [
  "common_rule_conflict",
  "stale_rule_revision",
  "stale_observation",
  "stale_catalog",
  "account_changed",
  "job_changed",
  "queue_full",
  "job_failed",
  "evidence_changed",
  "decision_inactive",
  "invalid_command",
  "invalid_evidence",
  "invalid_selection",
  "invalid_semantic",
  "incompatible_option",
  "insufficient_evidence",
  "unrelated_evidence",
  "duplicate_unit",
  "unbound_unit",
  "inconsistent_verdict",
  "write_failed",
  "request_conflict",
];
function receipt(row: Row): ReviewReceipt {
  const {
    memberId,
    jobId,
    requestId,
    state,
    code,
    decisionId,
    revision,
    targetJobId,
    observedJobId,
  } = row;
  demand(
    handle.safeParse(memberId).success &&
      uuidOk(jobId) &&
      uuidOk(requestId) &&
      receiptStates.some((s) => s === state) &&
      (code === null || receiptCodes.some((c) => c === code)) &&
      (decisionId === null || idOk(decisionId)) &&
      (revision === null || count(revision)) &&
      (targetJobId === null || uuidOk(targetJobId)) &&
      (observedJobId === null || uuidOk(observedJobId)),
    503,
  );
  return {
    memberId: memberId as string,
    jobId,
    requestId,
    state: state as ReviewState,
    code: code as ReviewReceiptCode | null,
    decisionId,
    revision,
    targetJobId,
    observedJobId,
  };
}

// 이 스키마가 허용하는 정적 사전 필드만 관리자에게 발행한다.
const enums = z.record(key, z.array(z.string()));
const fieldBase = { key, required: z.boolean() };
const catalogField = z.union([
  z.object({
    ...fieldBase,
    type: z.enum(["enum", "enumList", "flags"]),
    allowed: z.array(z.string()),
  }),
  z.object({
    ...fieldBase,
    type: z.enum(["routeList", "unitList"]),
    allowed: z.object({
      anchorKind: key,
      min: revision,
      max: revision,
      enums: enums.optional(),
      identifiers: z.array(key).optional(),
      targetIdentifier: key.optional(),
      boundEnums: z.record(key, key).optional(),
    }),
  }),
]);
const publicCatalogSchema: z.ZodType<ReviewCatalog> = z.object({
  catalogRevision: key,
  categories: z.array(
    z.object({
      code: z.enum(categories),
      label: z.string(),
      variables: z.array(
        z.object({
          id: key,
          label: z.string(),
          description: z.string(),
          unit: z.string(),
          dedupe: z.string(),
          usage: z.enum([
            "score",
            "gate",
            "component",
            "cap",
            "derived",
            "supplemental",
            "posting",
          ]),
          parameter: z.literal("language").optional(),
          parentId: key.optional(),
          options: z.array(
            z.object({
              id: key,
              label: z.string(),
              verdicts: z.array(
                z.enum(["accept", "fail", "exempt", "needs_evidence"]),
              ),
              semanticFields: z.array(catalogField),
              requiredFactKinds: z.array(key),
              conditionalFactKinds: enums.optional(),
              sdkOperations: enums.optional(),
              sdkTargetOperations: z.record(key, enums).optional(),
              excludedAuthOperations: z.array(z.string()).optional(),
            }),
          ),
        }),
      ),
    }),
  ),
});
let releaseCatalog: Promise<ReviewCatalog> | undefined;
async function catalog(ns: string): Promise<ReviewCatalog> {
  const published = await record(nsParts(ns), "catalog.json", true);
  demand(published?.schema === "lv-review-catalog/1", 503);
  // 표시 문구와 선택지는 배포판 사전을 따른다. 운영 자료에 섞인 원문은 응답에 들어가지 않는다.
  releaseCatalog ??= readFile(
    path.resolve(process.cwd(), "../lv-stat/service/defs/review-catalog.json"),
    "utf8",
  )
    .then((text) => publicCatalogSchema.parse(JSON.parse(text)))
    .catch((e) => {
      releaseCatalog = undefined;
      throw e;
    });
  const dictionary = await releaseCatalog;
  demand(
    dictionary.catalogRevision === published.catalogRevision &&
      Array.isArray(published.categories),
    503,
  );
  return dictionary;
}
function optionFor(cat: ReviewCatalog, item: Row) {
  return cat.categories
    .find((c) => c.code === item.category)
    ?.variables.find((v) => v.id === item.observedVariable)
    ?.options.find((o) => o.id === item.optionId);
}
function safeSource(ref: Row) {
  if (
    !idOk(ref.id) ||
    ref.public !== true ||
    !count(ref.repoId) ||
    ref.repoId === 0 ||
    typeof ref.commit !== "string" ||
    !/^[0-9a-f]{40}$/.test(ref.commit)
  )
    return false;
  if (ref.path === undefined)
    return (
      (ref.start == null || ref.start === 0) &&
      (ref.end == null || ref.end === 0)
    );
  if (
    typeof ref.path !== "string" ||
    ref.path.length > 480 ||
    !count(ref.start) ||
    !count(ref.end) ||
    ref.start < 1 ||
    ref.end < ref.start
  )
    return false;
  return ref.path
    .split("/")
    .every(
      (part) =>
        part &&
        part !== "." &&
        part !== ".." &&
        !/[\\:\x00-\x1f\x7f?#%]/.test(part) &&
        !/^(?:\.env|\.git$|\.ssh$|\.aws$|\.npmrc$|\.netrc$|\.pypirc$|id_rsa$|id_ed25519$)/i.test(
          part,
        ) &&
        !/\.(?:pem|key|p12|pfx|jks|keystore)$/i.test(part) &&
        !sensitive.test(part),
    );
}
function pinnedLink(ref: Row) {
  if (!safeSource(ref) || typeof ref.repoFullName !== "string") return null;
  const parts = ref.repoFullName.split("/");
  if (
    parts.length !== 2 ||
    !/^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$/.test(parts[0]) ||
    !/^[\w.-]{1,100}$/.test(parts[1]) ||
    ["..", "."].includes(parts[1])
  )
    return null;
  const repo = "https://github.com/" + parts.join("/");
  return typeof ref.path === "string"
    ? repo +
        "/blob/" +
        ref.commit +
        "/" +
        ref.path.split("/").map(encodeURIComponent).join("/") +
        "#L" +
        ref.start +
        "-L" +
        ref.end
    : repo + "/commit/" + ref.commit;
}

function indexed(value: unknown, field: string) {
  return (
    Array.isArray(value) &&
    value.every((row) => isRecord(row) && idOk(row[field])) &&
    new Set(value.map((row) => row[field])).size === value.length
  );
}
function selectedFacts(item: Row) {
  if (!indexed(item.facts, "id") || !indexed(item.sourceRefs, "id")) return [];
  const refs = rows(item.sourceRefs);
  return rows(item.facts).filter(
    (f) =>
      idOk(f.id) &&
      idOk(f.kind) &&
      idOk(f.role) &&
      idOk(f.relation) &&
      Array.isArray(f.sourceRefIds) &&
      f.sourceRefIds.length &&
      f.sourceRefIds.every((id) =>
        refs.some((r) => r.id === id && pinnedLink(r) !== null),
      ),
  );
}
function appFor(ob: Row, item: Row, log: Ledger) {
  return rows(ob.applications).find(
    (app) =>
      app.itemId === item.itemId &&
      count(app.revision) &&
      (app.source === "admin" || app.source === "auto") &&
      (app.effect === "applied" || app.effect === "needsEvidence") &&
      log.decisions.some(
        (d) =>
          d.decisionId === app.decisionId &&
          d.revision === app.revision &&
          d.variableId === item.observedVariable &&
          d.optionId === item.optionId &&
          (d.memberId === ob.memberId ||
            (app.source === "auto" && d.scope === "common")),
      ),
  );
}
function itemView(
  item: Row,
  ob: Observation,
  log: Ledger,
  cat?: ReviewCatalog,
): ReviewItem | null {
  if (
    !idOk(item.itemId) ||
    !count(item.itemRevision) ||
    !isCategory(item.category) ||
    typeof item.reason !== "string" ||
    !Object.hasOwn(reasonTitles, item.reason)
  )
    return null;
  const reason = item.reason as ReviewReason;
  const decision = log.decisions
    .filter(
      (d) =>
        d.active === true &&
        d.memberId === ob.memberId &&
        d.jobId === ob.jobId &&
        d.itemId === item.itemId,
    )
    .at(-1);
  const status =
    decision &&
    log.receipts.find((r) => r.requestId === decision.requestId)?.state;
  const manualState =
    status === "needsEvidence" || status === "needsReanalysis"
      ? status
      : status === "saved" || status === "queued" || status === "received"
        ? "pending"
        : undefined;
  const effect =
    appFor(ob, item, log)?.effect ??
    manualState ??
    ob.modelEvents.get(item.itemId)?.state;
  let state: ReviewItem["state"];
  if (effect === "applied")
    state = item.hasRemainingCandidates === true ? "open" : "applied";
  else if (
    effect === "needsEvidence" ||
    effect === "needsReanalysis" ||
    effect === "pending"
  )
    state = effect;
  else if (
    [
      "phase2_cut",
      "candidate_omitted",
      "extract_failed",
      "finalize_failed",
      "legacy_profile",
    ].includes(reason)
  )
    state = "needsReanalysis";
  else state = item.scope === "unavailable" ? "needsEvidence" : "open";
  return {
    itemId: item.itemId,
    itemRevision: item.itemRevision,
    category: item.category,
    reason,
    state,
    title: (cat && optionFor(cat, item)?.label) ?? reasonTitles[reason],
  };
}
function memberView(m: Member, ob: Observation | null, log: Ledger): ReviewMember {
  const counts: ReviewMember["counts"] = {
    open: null,
    pending: null,
    needsEvidence: null,
    needsReanalysis: null,
  };
  if (ob) {
    Object.assign(counts, {
      open: 0,
      pending: 0,
      needsEvidence: 0,
      needsReanalysis: 0,
    });
    for (const row of rows(ob.items)) {
      const item = itemView(row, ob, log);
      if (item && item.state !== "applied")
        counts[item.state] = (counts[item.state] ?? 0) + 1;
    }
  }
  return {
    memberId: m.memberId,
    label: "회원 " + m.memberId.slice(0, 8),
    jobId: m.jobId,
    analyzedAt: m.analyzedAt,
    newAnalysisPending:
      m.latest.id !== m.jobId &&
      ["queued", "running"].includes(m.latest.status),
    detailAvailability: ob ? "available" : "needsReanalysis",
    counts,
  };
}

const referenceLabels = new Map(
  Object.entries({
    source: "참고 자료",
    definition: "정의",
    sdk_import: "SDK 가져오기",
    sdk_client: "SDK 클라이언트",
    client: "클라이언트 설정",
    handler: "요청 처리기",
    data_access: "데이터 조회",
    stack: "기술 스택",
    db_access: "DB 접근",
    authored_backend: "본인 작성 백엔드",
    model_declaration: "모델 선언",
    auth_library: "인증 라이브러리",
    registration: "등록",
    element: "화면 요소",
    selector: "요소 선택",
    training: "학습",
    implementation: "구현",
    configuration: "설정",
    activation: "활성 설정",
    import: "모듈 가져오기",
    db_write: "DB 쓰기",
  }),
);
function selectableKinds(option?: ReviewOption) {
  return new Set([
    ...(option?.requiredFactKinds ?? []),
    ...Object.values(option?.conditionalFactKinds ?? {}).flat(),
    "counterexample",
    "scope_coverage",
  ]);
}
function evidence(item: Row, option?: ReviewOption) {
  const allowed = selectableKinds(option);
  const observations = selectedFacts(item).filter(
    (f) =>
      allowed.has(String(f.kind)) ||
      (referenceLabels.has(String(f.kind)) &&
        (f.kind !== "source" || f.role === "material")),
  );
  const cited = new Set(
    observations.flatMap((f) => f.sourceRefIds as string[]),
  );
  const sources: ReviewItemDetail["sources"] = [];
  for (const ref of rows(item.sourceRefs)) {
    const url = pinnedLink(ref);
    if (url && idOk(ref.id) && cited.has(ref.id))
      sources.push({
        id: ref.id,
        label: observations.some(
          (f) =>
            f.kind === "request" &&
            (f.sourceRefIds as string[]).includes(ref.id as string),
        )
          ? "고정 커밋의 요청 근거"
          : "고정 커밋의 근거 " + (sources.length + 1),
        url,
      });
  }
  const facts: ReviewItemDetail["facts"] = observations.map((f, i) => ({
    id: f.id as string,
    kind: f.kind as string,
    label:
      f.kind === "request"
        ? "요청 호출"
        : (referenceLabels.get(String(f.kind)) ?? "근거 " + (i + 1)),
    sourceRefIds: (f.sourceRefIds as string[]).filter((id) =>
      sources.some((s) => s.id === id),
    ),
  }));
  const relations: ReviewItemDetail["relations"] = [];
  const groups = new Map<string, string>();
  for (const fact of observations) {
    const group = String(fact.relation),
      id = fact.id as string,
      first = groups.get(group);
    if (first) relations.push({ from: first, to: id, kind: "same_context" });
    else groups.set(group, id);
  }
  return { sources, facts, relations };
}

function choices(
  item: Row,
  option: ReviewOption | undefined,
  details: ReturnType<typeof evidence>,
): ReviewChoice[] {
  if (!option || !idOk(item.observedVariable)) return [];
  const allowed = selectableKinds(option);
  const selectable = details.facts.filter((f) => allowed.has(f.kind));
  const kinds = new Set(selectable.map((f) => f.kind));
  const available =
    item.scope !== "unavailable" &&
    option.requiredFactKinds.every((k) => kinds.has(k)) &&
    rows(item.localUnits).some(
      (u) => selectable.some((f) => f.id === u.factId) && validLocal(u),
    );
  return [
    {
      variableId: item.observedVariable,
      optionId: option.id,
      availability: available ? "available" : "needsEvidence",
      verdicts: option.verdicts.filter(
        (v) =>
          v === "needs_evidence" ||
          (v === "fail" &&
            (kinds.has("scope_coverage") || kinds.has("counterexample"))) ||
          available,
      ),
      semanticFields: option.semanticFields,
      factIds: selectable.map((f) => f.id),
    },
  ];
}
function validLocal(row: Row | undefined) {
  return (
    row &&
    ["repo", "project", "unitId"].every(
      (key) => typeof row[key] === "string" && row[key],
    )
  );
}

async function history(
  ns: string,
  member: Member,
  log: Ledger,
  current: Observation | null,
): Promise<ReviewHistoryEvent[]> {
  const events = Array.from(current?.modelEvents.values() ?? []);
  if (!log.decisions.length) return events;
  const cat = await catalog(ns);
  const active = (row: Row) =>
    row.active === true &&
    !log.decisions.some(
      (d) => d.supersedes === row.decisionId && d.revision !== row.revision,
    );
  const ownedJobs = member.publishedJobs;
  for (const d of log.decisions) {
    if (
      d.memberId !== member.memberId ||
      !idOk(d.decisionId) ||
      !idOk(d.itemId) ||
      !count(d.revision) ||
      !timestamp(d.at) ||
      !uuidOk(d.jobId) ||
      !ownedJobs.has(d.jobId)
    )
      continue;
    const category = cat.categories.find((c) =>
      c.variables.some(
        (v) =>
          v.id === d.variableId && v.options.some((o) => o.id === d.optionId),
      ),
    )?.code;
    if (!category || !idOk(d.variableId)) continue;
    const r = log.receipts.find(
      (r) =>
        r.requestId === d.requestId &&
        r.memberId === member.memberId &&
        r.jobId === d.jobId,
    );
    const state = r ? receipt(r).state : "saved";
    events.push({
      decisionId: d.decisionId,
      revision: d.revision,
      at: d.at,
      jobId: d.jobId,
      itemId: d.itemId,
      category,
      variableId: d.variableId,
      source: "admin",
      action: d.active === false && idOk(d.supersedes) ? "revoke" : "link",
      state,
      canRevoke: active(d),
    });
  }
  // 다른 회원이 만든 공통 규칙은 이 회원의 실제 작업이 남긴 application이 있어야 보인다.
  const parts = [...nsParts(ns), "members", member.memberId];
  for (const name of await files(parts)) {
    const jobId = name.slice(0, -5);
    if (!name.endsWith(".json") || !ownedJobs.has(jobId)) continue;
    const ob = await record(parts, name);
    if (
      ob?.schema !== "lv-review-observation/1" ||
      ob.jobId !== jobId ||
      ob.memberId !== member.memberId ||
      !timestamp(ob.analyzedAt) ||
      (jobId === member.jobId && !matchesPublishedProfile(ob, member))
    )
      continue;
    for (const app of publishedApplications(ob, member)) {
      const d = log.decisions.find(
        (v) => v.decisionId === app.decisionId && v.revision === app.revision,
      );
      const item = rows(ob.items).find((i) => i.itemId === app.itemId);
      if (
        (app.source !== "auto" && app.source !== "admin") ||
        (app.effect !== "applied" && app.effect !== "needsEvidence") ||
        !d ||
        !idOk(d.decisionId) ||
        !count(d.revision) ||
        !idOk(d.variableId) ||
        !item ||
        !idOk(item.itemId) ||
        !isCategory(item.category) ||
        item.observedVariable !== d.variableId ||
        item.optionId !== d.optionId ||
        (d.memberId !== member.memberId &&
          (app.source !== "auto" || d.scope !== "common"))
      )
        continue;
      if (
        app.source === "admin" &&
        events.some(
          (e) =>
            e.jobId === jobId &&
            e.itemId === item.itemId &&
            e.decisionId === d.decisionId,
        )
      )
        continue;
      events.push({
        decisionId: d.decisionId,
        revision: d.revision,
        at: ob.analyzedAt,
        jobId,
        itemId: item.itemId,
        category: item.category,
        variableId: d.variableId,
        source: app.source,
        action: "apply",
        state: app.effect,
        canRevoke: active(d),
      });
    }
  }
  return events.sort(
    (a, b) => Date.parse(b.at) - Date.parse(a.at) || b.revision - a.revision,
  );
}
function sameKeys(value: Row, allowed: string[]) {
  return (
    Object.keys(value).length === allowed.length &&
    allowed.every((k) => Object.hasOwn(value, k))
  );
}
function safeIdentifier(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(value) &&
    !sensitive.test(value)
  );
}
function checkField(
  field: ReviewSemanticField,
  value: unknown,
  selected: Row[],
  bindings: Row[],
) {
  const allowed = field.allowed;
  if (Array.isArray(allowed)) {
    if (field.type === "enum")
      return typeof value === "string" && allowed.includes(value);
    if (field.type === "enumList")
      return (
        Array.isArray(value) &&
        value.length > 0 &&
        value.length === new Set(value).size &&
        value.every((v) => typeof v === "string" && allowed.includes(v))
      );
    return (
      field.type === "flags" &&
      isRecord(value) &&
      sameKeys(value, allowed) &&
      allowed.every((k) => typeof value[k] === "boolean")
    );
  }
  if (
    !Array.isArray(value) ||
    value.length < allowed.min ||
    value.length > allowed.max
  )
    return false;
  const enums = Object.entries(allowed.enums ?? {});
  const names = allowed.identifiers ?? [];
  const keys = ["anchorFactId", ...enums.map(([key]) => key), ...names];
  if (field.type === "routeList") keys.push("path");
  const units = new Set<string>();
  for (const unit of value) {
    if (
      !isRecord(unit) ||
      !sameKeys(unit, keys) ||
      !selected.some(
        (f) => f.id === unit.anchorFactId && f.kind === allowed.anchorKind,
      )
    )
      return false;
    const local = bindings.find((u) => u.factId === unit.anchorFactId);
    if (!local || !validLocal(local)) return false;
    const identity = canonical([local.repo, local.project, local.unitId]);
    if (units.has(identity)) return false;
    units.add(identity);
    if (
      !enums.every(
        ([k, values]) =>
          typeof unit[k] === "string" &&
          (values.includes(unit[k] as string) ||
            (allowed.boundEnums?.[k] &&
              safeIdentifier(unit[k]) &&
              unit[k] === local[allowed.boundEnums[k]])),
      ) ||
      !names.every((k) => {
        const name = unit[k];
        return (
          typeof name === "string" &&
          (k === allowed.targetIdentifier
            ? name.split(":").length <= 2 &&
              name.split(":").every(safeIdentifier)
            : safeIdentifier(name))
        );
      })
    )
      return false;
    if (
      field.type === "routeList" &&
      (typeof unit.path !== "string" ||
        unit.path.length > 240 ||
        !unit.path.startsWith("/") ||
        (unit.path !== "/" &&
          !unit.path
            .slice(1)
            .split("/")
            .every(
              (part) =>
                /^(?:[a-zA-Z][a-zA-Z0-9_-]{0,47}|\{x\})$/.test(part) &&
                !sensitive.test(part),
            )))
    )
      return false;
  }
  return true;
}
function checkBaas(option: ReviewOption, unit: Row, bindings: Row[]) {
  const sdk = String(unit.sdk),
    target = String(unit.collection),
    operation = String(unit.operation);
  const groups = option.sdkTargetOperations?.[sdk];
  demand(groups, 422);
  const local = bindings.find((u) => u.factId === unit.anchorFactId);
  if (local?.baasOperation !== undefined)
    demand(local.baasOperation === operation, 422);
  if (target.includes(":")) {
    demand(groups[target.split(":")[0] + ":"]?.includes(operation), 422);
  } else {
    demand(
      groups.collection.includes(operation) ||
        groups[target]?.includes(operation) ||
        (sdk === "supabase" &&
          target === "auth" &&
          safeIdentifier(operation) &&
          local?.baasOperation === operation &&
          !option.excludedAuthOperations?.includes(operation)),
      422,
    );
  }
}

function checkRequiredFacts(opt: ReviewOption, semantic: Row, selected: Row[]) {
  const required = new Set(opt.requiredFactKinds);
  const conditions = opt.conditionalFactKinds ?? {};
  if (opt.id === "db.depth.unruled") {
    const tuning = rows(semantic.operations)
      .filter((u) => u.criterion === "tuning")
      .map((u) => selected.find((f) => f.id === u.anchorFactId)?.relation);
    const expected = new Set(tuning);
    demand(expected.size === tuning.length, 422);
    for (const kind of conditions["operations.criterion:tuning"]) {
      if (tuning.length) required.add(kind);
      const found = new Set(
        selected.filter((f) => f.kind === kind).map((f) => f.relation),
      );
      demand(
        found.size === expected.size &&
          [...expected].every((r) => found.has(r)),
        422,
      );
    }
  } else {
    const fields =
      opt.id === "API7.external_call" && semantic.callType === "internal"
        ? { callType: "internal" }
        : semantic;
    for (const [k, v] of Object.entries(fields)) {
      if (typeof v === "string")
        for (const kind of conditions[k + ":" + v] ?? []) required.add(kind);
    }
    if (new Set(selected.map((f) => f.kind)).size > 1)
      demand(new Set(selected.map((f) => f.relation)).size === 1, 422);
  }
  const kinds = new Set(selected.map((f) => String(f.kind)));
  demand(
    required.size === kinds.size && [...required].every((k) => kinds.has(k)),
    422,
  );
}

function checkLink(item: Row, cmd: LinkCommand, cat: ReviewCatalog) {
  const opt = optionFor(cat, item);
  demand(
    opt &&
      cmd.variableId === item.observedVariable &&
      opt.id === cmd.optionId &&
      opt.verdicts.includes(cmd.verdict),
    422,
  );
  demand(indexed(item.facts, "id") && indexed(item.sourceRefs, "id"), 422);
  const allowed = selectableKinds(opt);
  const all = selectedFacts(item).filter((f) => allowed.has(String(f.kind)));
  const selected = cmd.selectedFactIds.map((id) => {
    const f = all.find((f) => f.id === id);
    demand(f, 422);
    return f;
  });
  const semantic = cmd.semantic;
  if (cmd.verdict === "needs_evidence") {
    demand(!Object.keys(semantic).length, 422);
    return;
  }
  demand(item.scope === "individual" || item.scope === "common", 422);
  const bindings = rows(item.localUnits);
  demand(indexed(item.localUnits, "factId"), 422);
  const local = bindings.filter((u) => selected.some((f) => f.id === u.factId));
  demand(
    local.length &&
      local.every(validLocal) &&
      new Set(local.map((u) => canonical([u.repo, u.project]))).size === 1,
    422,
  );
  const kinds = new Set(selected.map((f) => String(f.kind)));
  const typed = [
    "API4.response_shape",
    "API7.external_call",
    "sec4_api",
  ].includes(opt.id);
  if (cmd.verdict === "fail" && !typed) {
    demand(
      !Object.keys(semantic).length &&
        new Set(selected.map((f) => f.relation)).size === 1 &&
        (kinds.has("counterexample") || kinds.has("scope_coverage")) &&
        [...kinds].every((k) =>
          [
            "counterexample",
            "scope_coverage",
            ...opt.requiredFactKinds,
            ...Object.values(opt.conditionalFactKinds ?? {}).flat(),
          ].includes(k),
        ),
      422,
    );
    return;
  }
  demand(
    Object.keys(semantic).every((k) =>
      opt.semanticFields.some((f) => f.key === k),
    ),
    422,
  );
  for (const field of opt.semanticFields)
    demand(
      Object.hasOwn(semantic, field.key)
        ? checkField(field, semantic[field.key], selected, bindings)
        : !field.required,
      422,
    );
  checkRequiredFacts(opt, semantic, selected);
  if (opt.id === "fe.api_url" || opt.id === "fe.api_file") {
    demand(Object.keys(semantic).length === 1, 422);
    for (const unit of rows(semantic.baas)) checkBaas(opt, unit, bindings);
  }
  if (typed) {
    let verdict: string;
    if (opt.id === "API4.response_shape")
      verdict =
        semantic.shape === "fields"
          ? "accept"
          : semantic.shape === "model"
            ? "fail"
            : "exempt";
    else if (opt.id === "API7.external_call")
      verdict =
        semantic.callType === "internal"
          ? "exempt"
          : semantic.timeout === "yes" && semantic.failureHandling === "yes"
            ? "accept"
            : semantic.timeout === "no" || semantic.failureHandling === "no"
              ? "fail"
              : "needs_evidence";
    else if (
      semantic.kind === "admin" ||
      semantic.kind === "none" ||
      (semantic.kind === "self" && semantic.target_in === "none")
    )
      verdict = "exempt";
    else {
      const checked = [
        "compare",
        "owner_query",
        "guard",
        "preauthorize",
      ].includes(String(semantic.shape));
      demand(checked === (semantic.owner_check === "yes"), 422);
      verdict = checked ? "accept" : "fail";
    }
    const primary = selected.filter((f) => f.kind === opt.requiredFactKinds[0]);
    demand(
      primary.length === 1 &&
        bindings.some((u) => u.factId === primary[0].id) &&
        verdict === cmd.verdict,
      422,
    );
  }
}

async function findMember(ns: string, memberId: string, jobId?: string) {
  const member = (await membersIn(ns)).find((m) => m.memberId === memberId);
  demand(member, 404);
  if (jobId && member.jobId !== jobId) {
    const old = await record(["jobs"], jobId + ".json");
    const owned =
      old?.id === jobId &&
      old.namespace === ns &&
      typeof old.subjectId === "string" &&
      profileKey(ns, old.subjectId) === memberId;
    throw new ReviewError(owned ? 409 : 404);
  }
  return member;
}
async function lookup(
  ns: string,
  id: string,
  retry?: { actor: string; command: Command },
) {
  // 원장 원자 교체 뒤 작업자가 요청 파일을 지울 수 있어 두 파일 사이 경합도 확인한다.
  const checkReceipt = (log: Ledger) => {
    const r = log.receipts.find((r) => r.requestId === id);
    if (!r) return null;
    const publicReceipt = receipt(r);
    if (retry) {
      demand(
        r.commandDigest ===
          hash(
            canonical({
              actor: retry.actor,
              namespaceKey: hash(ns),
              command: retry.command,
            }),
          ),
        409,
      );
      demand(
        publicReceipt.memberId === retry.command.memberId &&
          publicReceipt.jobId === retry.command.jobId,
        409,
      );
    }
    return publicReceipt;
  };
  const first = checkReceipt(await ledger(ns));
  if (first) return first;
  const stored = await pending(ns, id);
  if (!stored) return checkReceipt(await ledger(ns));
  if (retry)
    demand(
      stored.actor === retry.actor &&
        canonical(stored.command) === canonical(retry.command),
      409,
    );
  return received(stored.command);
}
async function submit(ns: string, actor: string, cmd: Command) {
  const existing = await lookup(ns, cmd.requestId, { actor, command: cmd });
  if (existing) return existing;
  const member = await findMember(ns, cmd.memberId, cmd.jobId);
  demand(member.login.toLowerCase() === member.latest.login.toLowerCase(), 409);
  const log = await ledger(ns);
  if (cmd.action !== "reanalyse")
    demand(log.revision === cmd.expectedRuleRevision, 409);
  if (cmd.action === "link") {
    const ob = await observation(ns, member);
    demand(ob, 404);
    const item = rows(ob.items).find((i) => i.itemId === cmd.itemId);
    demand(item, 404);
    demand(
      item.itemRevision === cmd.expectedItemRevision &&
        ob.catalogRevision === cmd.catalogRevision,
      409,
    );
    const cat = await catalog(ns);
    demand(cat.catalogRevision === cmd.catalogRevision, 409);
    checkLink(item, cmd, cat);
  } else if (cmd.action === "revoke") {
    const event = (
      await history(ns, member, log, await observation(ns, member))
    ).find((e) => e.decisionId === cmd.decisionId);
    demand(event, 404);
    demand(event.canRevoke, 409);
  }
  await writeRequest(ns, actor, cmd);
  const raced = await lookup(ns, cmd.requestId, { actor, command: cmd });
  demand(raced, 503);
  return raced;
}

async function getItems(ns: string, params: Record<string, string>) {
  const q = parse(
    z.union([
      z.strictObject({ ...common, itemId: key }),
      z.strictObject({ ...common, offset }),
    ]),
    params,
  );
  const member = await findMember(ns, q.memberId, q.jobId);
  const [ob, log] = await Promise.all([observation(ns, member), ledger(ns)]);
  const cat = ob ? await catalog(ns) : undefined;
  const info = {
    memberId: q.memberId,
    jobId: q.jobId,
    catalogRevision: ob?.catalogRevision ?? null,
    ruleRevision: log.revision,
  };
  if ("itemId" in q) {
    demand(ob, 404);
    const row = rows(ob.items).find((i) => i.itemId === q.itemId);
    const view = row && itemView(row, ob, log, cat);
    demand(row && view, 404);
    const opt =
      cat && cat.catalogRevision === ob.catalogRevision
        ? optionFor(cat, row)
        : undefined;
    const sources = evidence(row, opt);
    return {
      ...info,
      ...view,
      scope:
        row.scope === "common" || row.scope === "individual"
          ? row.scope
          : "unavailable",
      ...sources,
      choices: choices(row, opt, sources),
      history: (await history(ns, member, log, ob)).filter(
        (e) => e.jobId === q.jobId && e.itemId === q.itemId,
      ),
    };
  }
  const items = ob
    ? rows(ob.items)
        .map((i) => itemView(i, ob, log, cat))
        .filter((i): i is ReviewItem => i !== null)
    : [];
  const { values, ...paging } = page(items, q.offset);
  const summary = ob
    ? rows(ob.summary)
        .filter((r) => isCategory(r.category) && count(r.unknown))
        .map((r) => ({ category: r.category, unknown: r.unknown }))
    : member.summary;
  return {
    ...info,
    ...paging,
    detailAvailability: ob ? "available" : "needsReanalysis",
    summary,
    items: values,
  };
}
async function getDecisions(ns: string, params: Record<string, string>) {
  const q = parse(
    z.union([
      z.strictObject({ requestId: uuid }),
      z.strictObject({ memberId: handle, offset }),
    ]),
    params,
  );
  if ("requestId" in q) {
    const found = await lookup(ns, q.requestId);
    demand(found, 404);
    // 과거 명령의 jobId는 유지한다. 해당 실행의 실제 소유자는 별도로 검증한다.
    const job = await record(["jobs"], found.jobId + ".json");
    demand(
      job?.id === found.jobId &&
        job.namespace === ns &&
        typeof job.subjectId === "string" &&
        profileKey(ns, job.subjectId) === found.memberId,
      404,
    );
    return found;
  }
  const m = await findMember(ns, q.memberId);
  const { values, ...paging } = page(
    await history(ns, m, await ledger(ns), await observation(ns, m)),
    q.offset,
  );
  return { memberId: m.memberId, jobId: m.jobId, ...paging, events: values };
}
export async function reviewRoute(operation: Operation, request: Request) {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    if (
      current.email === demoAccount.email ||
      (await memberRole(current.id)) !== "ADMIN"
    )
      return refuse(403, "관리자만 접근할 수 있습니다.");
    if (operation === "submit") {
      try {
        originCheck(request);
      } catch {
        return refuse(403, "요청 출처를 확인할 수 없습니다.");
      }
    }
    const ns = profileNamespace();
    const params = query(request);
    if (operation === "items") return reply(200, await getItems(ns, params));
    if (operation === "decisions")
      return reply(200, await getDecisions(ns, params));
    if (operation === "members") {
      const q = parse(z.strictObject({ offset }), params);
      const { values, ...paging } = page(await membersIn(ns), q.offset);
      const log = await ledger(ns);
      const members = await Promise.all(
        values.map(async (m) => memberView(m, await observation(ns, m), log)),
      );
      return reply(200, { ...paging, members });
    }
    parse(z.strictObject({}), params);
    if (operation === "variables") {
      const dictionary = await catalog(ns);
      return reply(200, {
        ...dictionary,
        categories: dictionary.categories.map((category) =>
          category.code === "L"
            ? { ...category, label: programmingLanguageCategoryName }
            : category,
        ),
      });
    }
    const body: unknown = await request.json().catch(() => null);
    return reply(202, await submit(ns, current.id, parse(commandSchema, body)));
  } catch (e) {
    if (e instanceof ReviewError) return refuse(e.status, e.message);
    return unexpected("LV review failed", e, "보정 자료를 처리하지 못했어요.");
  }
}
