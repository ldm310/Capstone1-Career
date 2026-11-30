import "server-only";
import path from "node:path";
import {
  isCount,
  isOneOf,
  isRecord,
  isStrings,
  isTime,
  lvDataDir,
  readJson,
  type LvReadMode,
} from "@/lib/server/lv-stat";
import type {
  LvCategoryCode,
  LvLineRecord,
  LvLineRelation,
  LvLineSource,
  LvLineStatus,
  LvMappingReport,
  LvPostingIndex,
  LvSpend,
} from "@/types/lv-stat";

// 공고 줄 기록·공고 색인·점검 숫자(약속 C2) 읽기. 작업자(lv-stat/service/lines.py·mapping.py)가
// <CAREER_DATA_DIR>/lv-stat/lines/ 아래에 쓰고 웹은 읽기만 한다. 읽는 파일 이름은 lineKey(소문자 16진수 64자)와
// postings.json·report.json뿐이다. 기본 모드에서는 파일이 없거나 반쯤 쓴 JSON이면 null이다.
// 모양 때문에 버린 것은 서버 기록에 한 줄 남긴다(경로·키·글은 남기지 않는다).

export function linesDir() {
  return path.join(lvDataDir(), "lines");
}

const lineKeyPattern = /^[0-9a-f]{64}$/;
// 백엔드 공고만 매핑한다. 색인의 공고 번호는 jobId "be:<번호>"의 번호다.
const backendJobId = /^be:([1-9]\d*)$/;

const lineStatuses: readonly LvLineStatus[] = [
  "mapped",
  "excluded",
  "undecided",
  "failed",
];
const reasons = ["qsh", "none"] as const;
const relations: readonly LvLineRelation[] = [
  "example",
  "choose",
  "all",
  "none",
];
const sources: readonly LvLineSource[] = ["team", "rule", "llm"];

export async function readLineRecord(
  lineKey: string,
): Promise<LvLineRecord | null> {
  return (await lineRecordFile(lineKey)) || null;
}

// 키 꼴이 틀리면 경로를 만들지 않고 null이다. 파일이 없으면 null, 있는데 모양이 틀리면 false(버린 기록)다.
async function lineRecordFile(
  lineKey: string,
  mode: LvReadMode = "tolerant",
): Promise<LvLineRecord | null | false> {
  if (!lineKeyPattern.test(lineKey)) return null;
  const value = await readJson(path.join(linesDir(), `${lineKey}.json`), mode);
  if (value === null) return null;
  return isLineRecord(value, lineKey) ? value : false;
}

// 약속 C2의 칸을 모두 본다. 안의 lineKey는 파일 키와 같아야 한다. cause는 null이거나 글이고(칸이 없으면 틀림),
// 값이 있어도(규칙 대체 답·못 정함) 버리지 않는다. 웹이 쓰지 않는 칸(attempts 등)은 보지 않고 그대로 둔다.
function isLineRecord(value: unknown, lineKey: string): value is LvLineRecord {
  return (
    isRecord(value) &&
    value.schema === "lv-stat-line/1" &&
    value.lineKey === lineKey &&
    typeof value.mapVersion === "string" &&
    isOneOf(lineStatuses, value.status) &&
    (value.reason === null || isOneOf(reasons, value.reason)) &&
    isStrings(value.categories) &&
    isListOf(
      value.names,
      (item) =>
        typeof item.name === "string" &&
        typeof item.kind === "string" &&
        typeof item.category === "string" &&
        isOneOf(relations, item.relation),
    ) &&
    isListOf(
      value.kinds,
      (item) =>
        typeof item.kind === "string" && typeof item.category === "string",
    ) &&
    isListOf(
      value.branches,
      (item) =>
        typeof item.branch === "string" && typeof item.category === "string",
    ) &&
    typeof value.aiTool === "boolean" &&
    isOneOf(sources, value.source) &&
    isTime(value.mappedAt) &&
    (value.cause === null || typeof value.cause === "string")
  );
}

// 배열이고 원소가 모두 객체이며 check를 지난다.
function isListOf(
  value: unknown,
  check: (item: Record<string, unknown>) => boolean,
) {
  return (
    Array.isArray(value) && value.every((item) => isRecord(item) && check(item))
  );
}

export async function readPostingIndex(
  mode: LvReadMode = "tolerant",
): Promise<LvPostingIndex | null> {
  const value = await readJson(path.join(linesDir(), "postings.json"), mode);
  if (value === null) return null;
  if (isPostingIndex(value)) return value;
  if (mode === "strict") throw new Error("Invalid LV posting index");
  console.error("LV posting index ignored", { error: "ShapeMismatch" });
  return null;
}

// 공고마다 jobId가 "be:" + 공고 번호이고 lineKeys가 줄 키 목록이어야 한다. 한 칸이라도 틀리면 색인 전체를 버린다
// (작업자 read_index와 같다). 시각 칸은 웹이 읽지 않아 글인지만 본다(작업자 write_index도 빈 글이 아닌지만 본다).
function isPostingIndex(value: unknown): value is LvPostingIndex {
  return (
    isRecord(value) &&
    value.schema === "lv-stat-postings/1" &&
    typeof value.updatedAt === "string" &&
    isRecord(value.postings) &&
    Object.entries(value.postings).every(
      ([id, entry]) =>
        isRecord(entry) &&
        entry.jobId === `be:${id}` &&
        Array.isArray(entry.lineKeys) &&
        entry.lineKeys.every(
          (item) => typeof item === "string" && lineKeyPattern.test(item),
        ) &&
        typeof entry.mappedAt === "string",
    )
  );
}

// 그 공고의 줄 기록. 백엔드 공고 id("be:<번호>")가 아니면 파일을 읽지 않는다. 색인에 없으면 not_mapped_yet이다.
// lines는 그 공고의 서로 다른 줄 키 수(뺀 줄·기록이 없는 줄 포함)이고, records는 읽은 기록을 색인 차례로 둔다.
export async function postingLines(
  jobId: string,
  mode: LvReadMode = "tolerant",
): Promise<{
  status: "mapped" | "not_mapped_yet";
  lines: number;
  records: LvLineRecord[];
}> {
  const id = backendJobId.exec(jobId)?.[1];
  // 색인을 읽을 때 칸마다 jobId가 "be:" + 번호이고 lineKeys가 줄 키 목록인지 봤다.
  const entry =
    id === undefined ? undefined : (await readPostingIndex(mode))?.postings[id];
  if (!entry) return { status: "not_mapped_yet", lines: 0, records: [] };
  const keys = [...new Set(entry.lineKeys)];
  const found = await Promise.all(
    keys.map((lineKey) => lineRecordFile(lineKey, mode)),
  );
  // 색인이 가리킨 줄 하나라도 누락·손상되면 일부 줄의 평균을 정상 근거로 표시할 수 없다.
  if (mode === "strict" && found.some((record) => !record))
    throw new Error("Invalid LV posting line");
  const dropped = found.filter((record) => record === false).length;
  // 있는 기록을 모양 때문에 버렸다. 작업자와 약속이 어긋나면 보이게 수만 한 줄 남긴다.
  if (dropped > 0) console.error("LV line records ignored", { count: dropped });
  return {
    status: "mapped",
    lines: keys.length,
    records: found.filter((record): record is LvLineRecord => !!record),
  };
}

export async function readMappingReport(): Promise<LvMappingReport | null> {
  const value = await readJson(path.join(linesDir(), "report.json"));
  if (value === null) return null;
  const report = toReport(value);
  if (!report)
    console.error("LV mapping report ignored", { error: "ShapeMismatch" });
  return report;
}

const reportCounts = [
  "postings",
  "lines",
  "listed",
  "postingsFailed",
  "postingsPending",
] as const;
const statusCounts = [
  "mapped",
  "excluded_qsh",
  "excluded_none",
  "undecided",
  "failed",
] as const;
const sourceCounts = ["team", "rule", "llm"] as const;
const categoryCodes: readonly LvCategoryCode[] = [
  "L",
  "O",
  "B",
  "E",
  "D",
  "F",
  "A",
];
const spendCounts = [
  "calls",
  "timeouts",
  "inputTokens",
  "outputTokens",
  "cacheWriteTokens",
  "cacheReadTokens",
] as const;

// 약속 C2 칸(Task A9가 더한 칸 포함)만 새 객체로 옮긴다. 작업자만 쓰는 칸(mapVersion·unknownTeamNames 등)은
// 옮기지 않는다. 한 칸이라도 없거나 틀리면 null이다.
function toReport(value: unknown): LvMappingReport | null {
  if (
    !isRecord(value) ||
    value.schema !== "lv-stat-report/1" ||
    !isTime(value.updatedAt) ||
    typeof value.listComplete !== "boolean"
  )
    return null;
  const counts = pickCounts(value, reportCounts);
  const byStatus = pickCounts(value.byStatus, statusCounts);
  const bySource = pickCounts(value.bySource, sourceCounts);
  const byCategory = pickCounts(value.byCategory, categoryCodes);
  const byCause = eachValue(value.byCause, (item) =>
    isCountNumber(item) ? item : null,
  );
  const topNames = toTopNames(value.topNames);
  const llm = toLlm(value.llm);
  const run = toRun(value.run);
  if (
    !counts ||
    !byStatus ||
    !bySource ||
    !byCategory ||
    !byCause ||
    !topNames ||
    !llm ||
    !run
  )
    return null;
  return {
    schema: "lv-stat-report/1",
    updatedAt: value.updatedAt,
    ...counts,
    listComplete: value.listComplete,
    byStatus,
    bySource,
    byCategory,
    byCause,
    topNames,
    llm,
    run,
  };
}

// isCount(0 이상 정수)를 형도 좁히게 감싼다.
const isCountNumber = (value: unknown): value is number => isCount(value);
// 금액: 0 이상 유한수
const isAmount = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

// 객체이고 keys 칸이 모두 0 이상 정수면 그 칸만 옮긴 새 객체, 아니면 null.
function pickCounts<K extends string>(
  value: unknown,
  keys: readonly K[],
): Record<K, number> | null {
  if (!isRecord(value)) return null;
  const out = {} as Record<K, number>;
  for (const key of keys) {
    const field = value[key];
    if (!isCountNumber(field)) return null;
    out[key] = field;
  }
  return out;
}

// 키 이름은 보지 않고 칸을 모두 옮긴다(Object.fromEntries라 어떤 키도 제 칸이 된다). 값 하나라도 convert가
// null이면 null.
function eachValue<T>(
  value: unknown,
  convert: (item: unknown) => T | null,
): Record<string, T> | null {
  if (!isRecord(value)) return null;
  const out: [string, T][] = [];
  for (const [field, item] of Object.entries(value)) {
    const converted = convert(item);
    if (converted === null) return null;
    out.push([field, converted]);
  }
  return Object.fromEntries(out);
}

// LvSpend 일곱 칸만 옮긴다. 수 여섯은 0 이상 정수, usd는 0 이상 유한수다.
function toSpend(value: unknown): LvSpend | null {
  const counts = pickCounts(value, spendCounts);
  return counts && isRecord(value) && isAmount(value.usd)
    ? { ...counts, usd: value.usd }
    : null;
}

function toLlm(value: unknown): LvMappingReport["llm"] | null {
  const spend = toSpend(value);
  if (!spend || !isRecord(value)) return null;
  const { capUsd, capReached, pendingLines, estimateUsd } = value;
  const byModel = eachValue(value.byModel, toSpend);
  if (
    !byModel ||
    !isAmount(capUsd) ||
    capUsd <= 0 ||
    typeof capReached !== "boolean" ||
    !isCountNumber(pendingLines) ||
    !isAmount(estimateUsd)
  )
    return null;
  return { ...spend, capUsd, capReached, byModel, pendingLines, estimateUsd };
}

function toRun(value: unknown): LvMappingReport["run"] | null {
  if (!isRecord(value)) return null;
  const { startedAt, finishedAt, complete } = value;
  return isTime(startedAt) &&
    isTime(finishedAt) &&
    typeof complete === "boolean"
    ? { startedAt, finishedAt, complete }
    : null;
}

// [이름, 줄 수] 쌍의 목록
function toTopNames(value: unknown): [string, number][] | null {
  if (!Array.isArray(value)) return null;
  const out: [string, number][] = [];
  for (const item of value) {
    if (!Array.isArray(item) || item.length !== 2) return null;
    const [techName, count] = item;
    if (typeof techName !== "string" || !isCountNumber(count)) return null;
    out.push([techName, count]);
  }
  return out;
}
