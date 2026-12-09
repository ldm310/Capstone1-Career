import "server-only";
import supportedLanguages from "@/lib/lv-stat/evidence-languages.json";
import {
  checks,
  groups,
  names,
  rules,
  sourceDescriptions,
  techniqueThresholds,
  type Aggregation,
  type Metric,
} from "@/lib/lv-stat/evidence-rules";
import { isRecord } from "@/lib/server/lv-stat";
import type {
  LvEvidenceCategory,
  LvEvidenceItem,
  LvMemberEvidence,
} from "@/types/lv-evidence";
import type { LvAnyProfile, LvCategoryCode } from "@/types/lv-stat";

const missingSources = "저장소별 내역이 보관되지 않았습니다.";
const missingMetrics = "이 분석에서 상세 측정값이 보관되지 않았습니다.";
const storedSummary = "저장된 LV와 확인할 수 있는 측정값을 표시합니다.";
const modelSourceNote = " LLM 추출 근거가 반영되었습니다.";
const maxRepositories = 40; // 회원 근거 상세에 한 번에 표시하는 저장소 수
const validNumber = (n: unknown): n is number =>
  typeof n === "number" &&
  Number.isFinite(n) &&
  n >= 0 &&
  n <= Number.MAX_SAFE_INTEGER;
const count = (n: unknown): n is number =>
  validNumber(n) && Number.isSafeInteger(n);
const level = (n: unknown): n is number =>
  validNumber(n) && n <= 5 && Number.isInteger(n * 10);
const stage = (n: unknown): n is number => count(n) && n <= 5;
const stageOf = (n: number, thresholds: number[]) =>
  thresholds.filter((x) => n >= x).length;

export function timestamp(s: string) {
  // Date.parse는 2월 31일을 3월 날짜로 바꾸기도 한다. 생산자의 ISO 날짜만 외부로 보낸다.
  if (
    typeof s !== "string" ||
    s.length > 35 ||
    !/^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(
      s,
    ) ||
    !Number.isFinite(Date.parse(s))
  )
    return "";
  const day = s.slice(0, 10);
  const date = new Date(day + "T00:00:00Z");
  return Number.isFinite(date.getTime()) && date.toISOString().startsWith(day)
    ? s
    : "";
}

export function snapshotVariables(p: LvAnyProfile, date: string) {
  const snap = p.schema === "lv-stat-profile/2" && p.memberEvidence;
  if (
    date &&
    typeof p.jobId === "string" &&
    p.jobId.length > 0 &&
    p.jobId.length <= 128 &&
    isRecord(snap) &&
    snap.schema === "lv-stat-member-evidence/1" &&
    snap.jobId === p.jobId &&
    snap.analyzedAt === date &&
    isRecord(snap.variables)
  )
    return snap.variables;
  return {};
}

function repoName(name: unknown): name is string {
  if (typeof name !== "string" || name.length > 140) return false;
  const parts = name.split("/");
  return (
    parts.length === 2 &&
    /^[a-z\d](?:[a-z\d-]{0,37}[a-z\d])?$/i.test(parts[0]) &&
    /^[a-z\d_.-]{1,100}$/i.test(parts[1]) &&
    parts[1] !== "." &&
    parts[1] !== ".."
  );
}

const repoLink = (name: string) => ({
  name,
  href: "https://github.com/" + name,
});
function namedCount(row: unknown): row is { name: string; value: number } {
  return isRecord(row) && repoName(row.name) && count(row.value);
}
function matchesUnion(
  sum: number,
  highest: number,
  total: number,
  complete: boolean,
) {
  return highest <= total && (!complete || total <= sum);
}
// 일부 내역에서는 남은 저장소로 달라질 수 있는 전체 합·최댓값·평균을 단정할 수 없다.
function matchesSourceAggregate(
  aggregation: Aggregation,
  values: number[],
  total: number,
  complete: boolean,
) {
  const sum = values.reduce((a, b) => a + b, 0);
  const highest = values.reduce((max, value) => Math.max(max, value), 0);
  switch (aggregation) {
    case "average":
      if (!complete) return true;
      if (!Number.isSafeInteger(sum)) return false;
      return (values.length ? pythonRound1(sum / values.length) : 0) === total;
    case "maximum":
      return complete ? highest === total : highest <= total;
    case "union":
      return matchesUnion(sum, highest, total, complete);
    case "period":
      // 양의 기간이 한 곳 이하라면 전체 기간은 그 최댓값(없으면 0일)이다.
      if (complete && sum === highest) return highest === total;
      // 저장소 사이 활동일이 이어지면 전체 기간이 개별 기간 합보다도 길 수 있다.
      return highest <= total;
    case "sum":
    case "gate":
      return complete ? sum === total : sum <= total;
    case "score":
      return false;
  }
}

function readSources(
  item: LvEvidenceItem,
  id: Metric,
  snap: Record<string, unknown>,
  checkModelSource: boolean,
) {
  const { aggregation } = rules[id];
  if (
    item.value === null ||
    aggregation === "score" ||
    snap.availability === "unavailable" ||
    !Array.isArray(snap.repositories)
  )
    return;
  const raw = snap.repositories;
  const sources: LvEvidenceItem["sources"] = [];
  const seen = new Set<string>();
  const values: number[] = [];
  const inspected = checkModelSource ? raw : raw.slice(0, maxRepositories);
  for (const [i, row] of inspected.entries()) {
    if (!namedCount(row) || seen.has(row.name.toLowerCase())) continue;
    if ((id === "backend.gate" || id === "deploy.repos") && row.value > 1)
      continue;
    if (id === "database.depth" && !stage(row.value)) continue;
    seen.add(row.name.toLowerCase());
    values.push(row.value);
    if (i < maxRepositories)
      sources.push({ ...repoLink(row.name), value: row.value, unit: item.unit });
  }
  const complete =
    snap.availability === "available" && sources.length === raw.length;
  if (
    !matchesSourceAggregate(
      aggregation,
      sources.map((row) => row.value),
      item.value,
      complete,
    )
  )
    return;
  item.sources = sources;
  item.sourceNote = complete
    ? sourceDescriptions[aggregation]
    : "전체 분석 대상 중 일부 저장소의 내역을 표시합니다.";
  if (
    checkModelSource &&
    values.length === raw.length &&
    (complete || matchesSourceAggregate(aggregation, values, item.value, true))
  )
    item.sourceNote += modelSourceNote;
}

function techniqueParts(item: LvEvidenceItem, data: unknown) {
  if (
    !isRecord(data) ||
    !count(data.llm) ||
    !count(data.ml) ||
    data.llm + data.ml !== item.value
  )
    return;
  const llm = stageOf(data.llm, techniqueThresholds.llm),
    ml = stageOf(data.ml, techniqueThresholds.ml);
  if (Math.max(llm, ml) !== item.level) return;
  return [
    { label: "LLM 기법", count: data.llm, stage: llm },
    { label: "ML 기법", count: data.ml, stage: ml },
  ];
}

export function verifiedTechniqueParts(
  item: LvEvidenceItem,
  snapshot: unknown,
) {
  if (
    item.value === null ||
    !isRecord(snapshot) ||
    snapshot.aggregation !== rules["ai.techniques"].aggregation ||
    (snapshot.availability !== "available" &&
      snapshot.availability !== "partial") ||
    !Array.isArray(snapshot.repositories) ||
    (!snapshot.repositories.length && snapshot.availability === "partial")
  )
    return;
  // 화면 출처는 최대 40개지만 검산은 모든 원본 저장소로 한다.
  const names = new Set<string>();
  let sum = 0,
    highest = 0;
  for (const row of snapshot.repositories) {
    if (!namedCount(row)) return;
    const key = row.name.toLowerCase();
    if (names.has(key)) return;
    names.add(key);
    sum += row.value;
    highest = Math.max(highest, row.value);
  }
  if (
    !matchesUnion(
      sum,
      highest,
      item.value,
      snapshot.availability === "available",
    )
  )
    return;
  // 생산자는 저장소별 합집합까지 검산하기 전에도 parts를 쓴다. unavailable은 세분화하지 않는다.
  return techniqueParts(item, snapshot.parts);
}

// Python round(x,1)은 정확한 중간값(.25·.75)에서 짝수 쪽을 쓴다. 나머지는 실제 이진 부동소수 값의 최근접 십분위다.
function pythonRound1(raw: number) {
  if (Number.isInteger(raw * 4) && (raw * 4) % 2 === 1)
    return Math.round(raw * 5) / 5;
  return Number(raw.toFixed(1));
}

function backendDetails(
  item: LvEvidenceItem,
  id: keyof typeof checks,
  raw: unknown,
  availability: unknown,
  checkModelSource: boolean,
) {
  if (!isRecord(raw)) return;
  const { earned, max, cap, ownPointsZero } = raw;
  const definitions: Record<string, { label: string; max: number }> =
    checks[id];
  const maximum = Object.values(definitions).reduce(
    (n, check) => n + check.max,
    0,
  );
  if (
    !count(earned) ||
    !count(max) ||
    max === 0 ||
    max > maximum ||
    earned > max ||
    !(cap === null || cap === 2 || (id === "backend.login" && cap === 1)) ||
    !(ownPointsZero === null || typeof ownPointsZero === "boolean") ||
    !Array.isArray(raw.checks)
  )
    return;
  if (
    pythonRound1(Math.min(ownPointsZero ? 0 : (earned / max) * 5, cap ?? 5)) !==
      item.value &&
    !(ownPointsZero === null && item.value === 0)
  )
    return;
  item.details.push({
    label: "득점 / 만점",
    value: earned + "점 / " + max + "점",
  });
  if (cap !== null)
    item.details.push({ label: "적용 상한", value: cap + "점" });
  if (ownPointsZero === true)
    item.details.push({
      label: "본인 득점",
      value: "본인 항목의 득점이 없어 0점으로 반영했습니다.",
    });
  const limit = Object.keys(definitions).length;
  const seen = new Set<string>();
  const selected: NonNullable<LvEvidenceItem["checks"]> = [];
  let partial = availability === "partial" || raw.checks.length > limit;
  let verifiedModelSources = checkModelSource;
  for (const check of raw.checks.slice(0, limit)) {
    if (
      !isRecord(check) ||
      typeof check.id !== "string" ||
      !Object.hasOwn(definitions, check.id) ||
      seen.has(check.id) ||
      !count(check.points) ||
      check.points === 0 ||
      check.points > definitions[check.id].max ||
      !Array.isArray(check.repositories)
    ) {
      partial = true;
      continue;
    }
    seen.add(check.id);
    const repositories = new Map<string, ReturnType<typeof repoLink>>();
    if (availability !== "unavailable" && check.points > 0) {
      for (const r of check.repositories.slice(0, maxRepositories)) {
        if (isRecord(r) && repoName(r.name))
          repositories.set(r.name.toLowerCase(), repoLink(r.name));
      }
      if (repositories.size !== check.repositories.length) partial = true;
      if (verifiedModelSources) {
        const names = new Set(repositories.keys());
        for (const r of check.repositories.slice(maxRepositories)) {
          if (isRecord(r) && repoName(r.name)) names.add(r.name.toLowerCase());
        }
        verifiedModelSources =
          names.size > 0 && names.size === check.repositories.length;
      }
    }
    selected.push({
      label: definitions[check.id].label,
      points: check.points,
      repositories: [...repositories.values()],
    });
  }
  const total = selected.reduce((sum, c) => sum + c.points, 0);
  item.checks = total <= earned ? selected : [];
  if (item.checks.some((c) => c.repositories.length))
    item.sourceNote =
      (partial ? "일부 저장소 내역입니다. " : "") + sourceDescriptions.score;
  if (
    verifiedModelSources &&
    selected.length === raw.checks.length &&
    total === earned
  )
    item.sourceNote += modelSourceNote;
}

function addSnapshot(item: LvEvidenceItem, id: Metric, raw: unknown) {
  if (
    !isRecord(raw) ||
    raw.aggregation !== rules[id].aggregation ||
    (raw.availability !== "available" &&
      raw.availability !== "partial" &&
      raw.availability !== "unavailable") ||
    !Array.isArray(raw.repositories)
  )
    return;
  const hasTechniqueParts = id === "ai.techniques" && Object.hasOwn(raw, "parts");
  const parts = hasTechniqueParts ? techniqueParts(item, raw.parts) : undefined;
  const checkModelSource =
    (!hasTechniqueParts || parts !== undefined) &&
    raw.availability === "available" &&
    Array.isArray(raw.sources) &&
    raw.sources.length === 1 &&
    raw.sources[0] === "llm";
  readSources(item, id, raw, checkModelSource);
  for (const part of parts ?? [])
    item.details.push({
      label: part.label,
      value: part.count + "개 · " + part.stage + "단계",
    });
  if (
    id === "backend.login" ||
    id === "backend.was" ||
    id === "backend.api" ||
    id === "backend.log"
  )
    backendDetails(item, id, raw.score, raw.availability, checkModelSource);
}

type Measurement = { item: LvEvidenceItem; valid: boolean; partial: boolean };
function measurement(
  id: Metric,
  key: string,
  cell: unknown,
  snapshot: unknown,
): Measurement {
  const rule = rules[id];
  const item: LvEvidenceItem = {
    id: key,
    label: rule.label,
    value: null,
    unit: rule.unit,
    level: null,
    included: false,
    explanation: rule.explanation,
    ...(rule.thresholds ? { thresholds: rule.thresholds } : {}),
    sources: [],
    details: [],
    sourceNote: missingSources,
  };
  const invalid = { item, valid: false, partial: true };
  if (!isRecord(cell) || typeof cell.unknown !== "boolean") return invalid;
  const { value, stage: storedStage, unknown } = cell;
  if (value === null && storedStage === null && unknown)
    return { item, valid: true, partial: true };
  if (!validNumber(value) || (unknown && value === 0)) return invalid;
  if (rule.aggregation === "score" || rule.aggregation === "gate") {
    if (
      storedStage !== null ||
      !(rule.aggregation === "score" ? level(value) : count(value))
    )
      return invalid;
  } else {
    if (!stage(storedStage) || (id !== "deploy.period" && !count(value)))
      return invalid;
    if (rule.thresholds && stageOf(value, rule.thresholds) !== storedStage)
      return invalid;
    if (id === "database.depth" && value !== storedStage) return invalid;
    if (id === "ai.techniques") {
      // 각 기법의 개수 미보관 시에도 총개수와 두 사다리로 불가능한 저장 단계를 가린다.
      const { llm, ml } = techniqueThresholds;
      if (
        storedStage > 0 &&
        value < Math.min(llm[storedStage - 1], ml[storedStage - 1])
      )
        return invalid;
      if (storedStage < 5 && value > llm[storedStage] + ml[storedStage] - 2)
        return invalid;
    }
    item.level = storedStage;
  }
  item.value = value;
  item.included = id !== "backend.gate";
  addSnapshot(item, id, snapshot);
  return { item, valid: true, partial: unknown };
}

function summary(rows: Measurement[], lv: number | null, backend = false) {
  const items = rows.map((r) => r.item);
  const values = items
    .filter((x) => x.included)
    .map((x) => (backend ? x.value : x.level)!);
  if (!values.length) return missingMetrics;
  // 모두 소수 한 자리 이하이므로 정수 십분위로 더하면 x.x5에서 정확하게 ROUND_HALF_UP 된다.
  const mean =
    Math.round(
      values.reduce((sum, n) => sum + Math.round(n * 10), 0) / values.length,
    ) / 10;
  if (lv === null || mean !== lv || rows.some((r) => !r.valid))
    return storedSummary;
  return (
    (backend ? "성분 점수" : "단계") +
    " " +
    values.join(" · ") +
    "의 평균을 소수 첫째 자리로 반올림한 LV는 " +
    lv.toFixed(1) +
    "입니다."
  );
}

function categoryStatus(rows: Measurement[]): LvEvidenceCategory["status"] {
  if (rows.every((x) => x.item.value === null)) return "unavailable";
  return rows.some((x) => x.partial) ? "partial" : "available";
}
function savedVariables(p: LvAnyProfile, code: LvCategoryCode) {
  const variables =
    p.schema === "lv-stat-profile/2" && p.categories[code].variables;
  return isRecord(variables) ? variables : {};
}
function rowsFor(
  p: LvAnyProfile,
  code: LvCategoryCode,
  snap: Record<string, unknown>,
  lang?: string,
): Measurement[] {
  const variables = savedVariables(p, code);
  if (
    !groups[code].some((id) =>
      Object.hasOwn(variables, lang ? id + ":" + lang : id),
    )
  )
    return [];
  return groups[code].map((id) => {
    const key = lang ? id + ":" + lang : id;
    let raw = variables[key];
    if (code === "B" && id === "database.depth")
      raw = savedVariables(p, "D")[id];
    if (code === "B" && id === "deploy.lv") {
      const lv = p.categories.O.lv;
      raw = { value: lv, stage: null, unknown: lv === null };
    }
    return measurement(
      id,
      key,
      raw,
      id === "deploy.lv" ? undefined : snap[key],
    );
  });
}

function programming(
  p: LvAnyProfile,
  snap: Record<string, unknown>,
): LvEvidenceCategory {
  const category = p.categories.L;
  // 고정 파일은 s2lib.linguist + cat_prog_deploy.lab(C)의 언어들이다. 임의의 프로필 키는 순회하거나 복사하지 않는다.
  const languages = [];
  let best: { name: string; lv: number; rows: Measurement[] } | undefined;
  for (const name of supportedLanguages) {
    if (!Object.hasOwn(category.languages, name)) continue;
    const lv = category.languages[name];
    if (!level(lv)) continue;
    const rows = rowsFor(p, "L", snap, name);
    languages.push({
      name,
      lv,
      items: rows.map((r) => r.item),
      summary: summary(rows, lv),
    });
    if (!best || lv > best.lv || (lv === best.lv && category.best === name))
      best = { name, lv, rows };
  }
  const lv = level(category.lv) ? category.lv : null,
    rows = best?.rows ?? [];
  return {
    code: "L",
    name: names.L,
    lv,
    languages,
    bestLanguage: best?.name ?? null,
    items: rows.map((x) => x.item),
    status: categoryStatus(rows),
    summary: best && lv !== best.lv ? storedSummary : summary(rows, lv),
  };
}

function otherCategory(
  p: LvAnyProfile,
  code: Exclude<LvCategoryCode, "L">,
  snap: Record<string, unknown>,
): LvEvidenceCategory {
  const rows = rowsFor(p, code, snap);
  const stored = p.categories[code].lv;
  const lv = level(stored) ? stored : null;
  let description: string;
  if (code === "B" && rows.length && (rows[0].item.value ?? 0) === 0) {
    for (const row of rows) row.item.included = false;
    description =
      rows[0].item.value === 0 && lv === 0
        ? "게이트를 통과한 저장소가 없어 백엔드 LV는 0.0입니다."
        : lv === null
          ? "게이트 통과 여부를 확인할 수 없어 백엔드 LV를 표시할 수 없습니다."
          : storedSummary;
  } else description = summary(rows, lv, code === "B");
  return {
    code,
    name: names[code],
    lv,
    status: categoryStatus(rows),
    summary: description,
    items: rows.map((r) => r.item),
  };
}

export function memberEvidence(profile: LvAnyProfile): LvMemberEvidence {
  const analyzedAt = timestamp(profile.analyzedAt);
  const snapshot = snapshotVariables(profile, analyzedAt);
  if (!count(profile.repos.analyzed))
    throw new Error("Invalid repository count");
  return {
    analyzedAt,
    repositoriesAnalyzed: profile.repos.analyzed,
    categories: [
      programming(profile, snapshot),
      ...(["O", "B", "E", "D", "F", "A"] as const).map((code) =>
        otherCategory(profile, code, snapshot),
      ),
    ],
  };
}
